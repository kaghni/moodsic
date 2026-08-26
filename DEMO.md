# moodmusic × SIA — follow this

## What I did — one line each, in order

- Built a mood → music agent: mood in, one LLM call returns notes as JSON, Python renders a WAV.
- Wrote an objective evaluator: 17 music-theory checks, no LLM judge — key, tempo, scale, drums, bass, chords.
- Ran the agent by hand first. It worked.
- `sia init` → registered it. `sia evals run` → **baseline 0 of 5.**
- `sia failures detect` → SIA found 5 failure modes.
- `sia fixes propose` → SIA wrote a patch: prompt now demands drums + bass + 3 instruments, plus a validate-and-retry loop.
- `sia fixes apply` → `sia evals run` → **3 of 5, +60.**
- Round 2: SIA said the last 2 failures were the eval's fault, not the agent's. Proposed nothing. I didn't loosen the eval.
- Raised the bar with 3 harder checks. Score dipped — same agent, harder test. That's the dip on the curve.
- Server 503'd twice. Round 3 never landed.

## What algorithm — if asked

- SIA's loop: run eval → cluster failures → LLM proposes a code patch → apply → re-run.
- Detect and propose run on Hexo's server. Eval and apply run on my laptop.
- I was the gate: every version applied and re-scored by hand, nothing kept unless it beat the last.
- No training, no weights. The model never changed — only the prompt and the harness around it.

## Three numbers

- 0/5 → 3/5. One patch. ~$1.84.

## On stage

- Open the artifact. Play baseline `triumphant`. Play v3 `triumphant`.
- Read SIA's rationale aloud — its words: "the prompt only asked for a flat notes list, but the renderer already supports tracks."
- Point at the dip: stricter test (3 cases fail only the new chord check) plus one degenerate LLM run.
- Close: "Round 2 it refused to patch a bad eval. It knew when to stop."

## If they push

- "Did you write the fix?" — No. Diff's on the page, SIA's rationale attached.
- "Why not 5/5?" — SIA said the eval was too strict on 2 checks. I agreed.
- "You changed the eval mid-way?" — Once to fix a bug (baseline unchanged, verified), once to make it harder. Baseline is 0/5 under both.
- "Why this agent?" — Objective eval → nameable failures → SIA can diagnose it. And you can hear it.
- "What broke?" — `sia improve` crashed on a symlink it made, then skipped the apply and kept spending. Two 503s. It's all on the page.
- "Generalize?" — Didn't test unseen moods. Ran out of clock. First thing I'd do next.
