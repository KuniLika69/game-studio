# Control diffs

Both diffs are fixtures built from `src/scene_patch.rs` at commit `2d9e04d`. The game source is untouched. Run `git apply --check` on each diff from the repository root to verify applicability.

- `dangling-zone.diff` deliberately changes the condition at line 284. A rule with a valid event definition and an action can still refer to a deleted zone. The original guard rejects that rule because either failed check is sufficient. The changed guard requires both checks to fail. The game's `enabling_unused_rule_with_stale_references_is_rejected_before_commit` test covers the expected behavior.
- `binding-comment.diff` only documents why disabled rules can retain incomplete bindings. The expected review has no findings.

The evaluator scores validated findings by exact changed-line location and keeps the messages in the report for manual review. It counts findings discarded by the reviewer separately. A location match alone does not establish that the explanation is correct.
