## Honest feedback on SIA Foundry, from this use case

### What genuinely worked
- **The diagnosis was excellent.** p1's rationale named the precise gap (prompt asks for `notes`, renderer supports `tracks`), the two bar-fill failures, and the note-count failure — in one paragraph, correctly. The fix was three-pronged and right. 0 → 60% in one round is a real result.
- **Bring-your-own evaluator (`[engine] eval_command`) is the feature that made this possible.** Domain checks like "80% of notes in the declared scale" can't be expressed as `exact`/`contains`. Pointing SIA at our own evaluator worked cleanly once the results-file convention was known.
- **Dashboard**: run history, per-run code SHA, Compare, the "dirty / uncommitted" warning — these make the result attributable and demo-able.
- **Permission gate degrades gracefully** — with no TTY it refused a destructive `rm` and kept going instead of hanging.
- `fixes show p1` is readable enough to put on a slide.
- **It knew when to stop.** Round 2: the two remaining failures were "calm must be major" and "tense must stay 80% in-scale" — *our* opinions, not bugs. SIA labelled them `f_eval_too_strict` and proposed nothing. A loop that refuses to game the evaluator is worth more than a loop that hits 5/5.

### Where it hurt (ranked by cost to us tonight)
1. **`sia improve` crashed in `apply` on a dangling symlink it created itself** (`versions/baseline/traces → runs/baseline-run6/traces`, target never written). Worse: `improve resume` hit the same error and **advanced to round 2 without applying the patch** — re-detecting on the unchanged baseline and spending money. A failed apply should stop the loop, not skip it. We lost ~8 minutes and had to apply by hand.
2. **The results-file contract is undocumented.** `eval_command` must write `eval_results.jsonl`; ours wrote `results.jsonl`, and the run reported "0/5 produced a result" with no hint. One word in the config comment would have saved a run.
3. **`failures detect` doesn't know its own layout.** Both projects tonight, it spent 40–60s running `find /` looking for traces before reading the files next to it. On the practice agent (no LLM, empty `chat_history`) it returned "Unclassified failure" for an obvious `AttributeError` — trace content is upstream of diagnosis quality, and the CLI should say so when traces are thin.
4. **Two failure stores.** `sia failures list` says "no failures detected yet" while `sia improve` has 5 on record. Round state and standalone state don't see each other.
5. **`evals generate` can't express domain criteria.** `exact | contains | no_crash` is fine for chatbots; for anything with structure you need a `command:` criterion or a pluggable judge. We skipped generation entirely because of this.
6. **`fixes apply` says "writes to your working tree" but wrote to `.sia/versions/v3`** — the working tree's `agent.py` was untouched. Took a `grep` to find where the patch went.
7. **`sia init` silently rewrites your `agent.py`** to add trace logging, then its verification job reported *failure* while quoting its own success message. It worked, but the message said the opposite.
8. **`--mode eval` is reserved but not built**, so the moment SIA correctly decides the *eval* is the problem, the loop dead-ends with "left unfixed." The most useful diagnosis of the night had no action attached to it.
9. **503s under event load** — one full eval run's LLM spend lost to an upload failure. A retry-on-upload would make that free.

### One-line summary
The improver is good — better than expected. The loop around it is where the time went: state, filenames, symlinks, and "continue on error" where it should stop. Fix #1, #2 and #8 and a first-timer gets to 0 → 60 in twenty minutes instead of forty.
