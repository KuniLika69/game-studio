"""Evaluate the reviewer on one gameplay regression and one clean diff."""

import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import mean
import subprocess
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "verification" / "pr-review" / "fixtures"


def location(finding):
    return finding["file"], finding["line"]


def evaluate(model, endpoint):
    cases = json.loads((FIXTURES / "cases.json").read_text(encoding="utf-8"))
    results = []
    with TemporaryDirectory(prefix="studio-review-") as temp:
        for case in cases:
            result = {"id": case["id"], "expected": case["expected"], "reason": case["reason"]}
            response_path = Path(temp) / f"{case['id']}.json"
            response = subprocess.run(
                [
                    sys.executable, str(ROOT / "tools" / "pr_review.py"),
                    "--diff", str(FIXTURES / case["diff"]),
                    "--model", model, "--endpoint", endpoint, "--output", str(response_path),
                ],
                cwd=ROOT,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            if response.returncode:
                result["error"] = response.stderr.strip()[-600:] or f"Reviewer exited {response.returncode}."
            else:
                review = json.loads(response_path.read_text(encoding="utf-8"))
                expected = Counter(map(location, case["expected"]))
                actual = Counter(map(location, review["findings"]))
                result.update(
                    findings=review["findings"],
                    elapsed_seconds=review["elapsed_seconds"],
                    usage=review.get("usage"),
                    discarded_findings=review.get("discarded_findings", 0),
                    true_positives=sum((actual & expected).values()),
                    false_positives=sum((actual - expected).values()),
                    false_negatives=sum((expected - actual).values()),
                )
            results.append(result)

    scored = [case for case in results if "error" not in case]
    return {
        "model": model,
        "method": "exact changed-line match on validated findings; messages require manual review",
        "cases": len(results),
        "scored_cases": len(scored),
        "errors": len(results) - len(scored),
        "correct_cases": sum(not (case["false_positives"] or case["false_negatives"]) for case in scored),
        "true_positives": sum(case["true_positives"] for case in scored),
        "false_positives": sum(case["false_positives"] for case in scored),
        "false_negatives": sum(case["false_negatives"] for case in scored),
        "discarded_findings": sum(case["discarded_findings"] for case in scored),
        "mean_seconds": round(mean(case["elapsed_seconds"] for case in scored), 3) if scored else None,
        "results": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    parser.add_argument("--endpoint", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    report = evaluate(args.model, args.endpoint)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(report, ensure_ascii=False, indent=2)
    args.output.write_text(payload + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return int(report["errors"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
