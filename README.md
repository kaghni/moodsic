# moodmusic — mood → music agent

Give it a mood, it composes a short loop and renders it to a playable WAV.

    echo '{"input":"melancholy","case_id":"demo"}' | python agent.py
    afplay out/demo.wav

One LLM call returns the composition as JSON (key, scale, bpm, bars, note list);
`agent.py` synthesizes it with the Python standard library — no soundfont, no numpy.

## Evaluation

`eval_music.py` is fully objective (no LLM judge): does the output parse, is the key
valid, does the scale match the mood, is the tempo in the mood's range, are ≥80% of
notes in the declared scale, is the melody non-degenerate, does it fill the bars, is
the WAV playable. A case passes only when every check passes.

    python eval_music.py seed_questions.jsonl results.jsonl

Configure via `.env`: `LITELLM_PROXY_URL`, `LITELLM_PROXY_KEY`, `AGENT_MODEL`.
