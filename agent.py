"""Mood -> music agent.

Give it a mood ("melancholy", "triumphant", "playful"...) and it composes a short
loop: one LLM call returns a note list as JSON, which is synthesized straight to a
WAV file with the Python standard library (no numpy, no soundfont).

SIA contract (kind = "command"): reads {"input": "<mood>", "case_id": "..."} as JSON
on stdin, writes {"output": "<json summary>"} to stdout. Bare text on stdin also works.

Env (from .env): LITELLM_PROXY_URL, LITELLM_PROXY_KEY, AGENT_MODEL.
"""

import json
import math
import os
import struct
import sys
import urllib.request
import wave

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(HERE, "out")

SYSTEM_PROMPT = "You are a composer. Reply with JSON only."

USER_PROMPT = """Compose a short melody for the mood: {mood}

Return a JSON object with these fields:
  key    - e.g. "C", "F#"
  scale  - "major" or "minor"
  bpm    - integer tempo
  bars   - number of bars (4/4)
  notes  - list of {{"pitch": <midi 0-127>, "start_beat": <float>, "dur_beats": <float>, "velocity": <0-127>}}
"""


def _load_env() -> None:
    """Load KEY=value lines from the nearest .env; the shell always wins."""
    for d in (HERE, os.path.dirname(HERE)):
        p = os.path.join(d, ".env")
        if not os.path.exists(p):
            continue
        for line in open(p, encoding="utf-8"):
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k, v = k.strip(), v.strip().strip('"').strip("'")
            if k and k not in os.environ:
                os.environ[k] = v
        return


def call_llm(mood: str) -> str:
    base = os.environ["LITELLM_PROXY_URL"].rstrip("/")
    body = {
        "model": os.environ.get("AGENT_MODEL", "azure_ai/claude-haiku-4-5"),
        "max_tokens": 1200,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": USER_PROMPT.format(mood=mood)},
        ],
    }
    req = urllib.request.Request(
        f"{base}/v1/chat/completions",
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {os.environ['LITELLM_PROXY_KEY']}",
            "Content-Type": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        data = json.load(r)
    return data["choices"][0]["message"]["content"]


def parse_composition(text: str) -> dict:
    s = text.strip()
    if s.startswith("```"):
        s = s.split("```", 2)[1]
        if s.startswith("json"):
            s = s[4:]
    a, b = s.find("{"), s.rfind("}")
    return json.loads(s[a : b + 1])


def render_wav(comp: dict, path: str, sample_rate: int = 22050) -> float:
    """Additive-synth the note list to a 16-bit mono WAV. Returns duration in seconds."""
    bpm = float(comp.get("bpm", 100))
    sec_per_beat = 60.0 / bpm
    notes = comp.get("notes", [])
    total_beats = max((n["start_beat"] + n["dur_beats"] for n in notes), default=4.0)
    total_sec = total_beats * sec_per_beat + 0.5
    n_samples = int(total_sec * sample_rate)
    buf = [0.0] * n_samples

    for n in notes:
        freq = 440.0 * 2 ** ((float(n["pitch"]) - 69) / 12)
        amp = 0.6 * float(n.get("velocity", 90)) / 127.0
        start = int(n["start_beat"] * sec_per_beat * sample_rate)
        length = int(n["dur_beats"] * sec_per_beat * sample_rate)
        for i in range(length):
            idx = start + i
            if idx >= n_samples:
                break
            t = i / sample_rate
            env = min(1.0, i / (0.01 * sample_rate)) * math.exp(-3.0 * i / max(length, 1))
            # fundamental + a little 2nd harmonic so it isn't a pure sine
            buf[idx] += amp * env * (math.sin(2 * math.pi * freq * t) + 0.3 * math.sin(4 * math.pi * freq * t))

    peak = max(1e-9, max(abs(x) for x in buf))
    scale = 0.9 / peak if peak > 0.9 else 1.0
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sample_rate)
        w.writeframes(b"".join(struct.pack("<h", int(max(-1.0, min(1.0, x * scale)) * 32767)) for x in buf))
    return total_sec


def run(mood: str, case_id: str) -> dict:
    raw = call_llm(mood)
    comp = parse_composition(raw)
    wav_path = os.path.join(OUT_DIR, f"{case_id}.wav")
    duration = render_wav(comp, wav_path)
    json.dump(comp, open(os.path.join(OUT_DIR, f"{case_id}.json"), "w"), indent=1)
    return {
        "mood": mood,
        "key": comp.get("key"),
        "scale": comp.get("scale"),
        "bpm": comp.get("bpm"),
        "bars": comp.get("bars"),
        "note_count": len(comp.get("notes", [])),
        "duration_sec": round(duration, 2),
        "wav": wav_path,
        "composition": comp,
    }


def main() -> None:
    _load_env()
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw)
        mood = str(payload.get("input", "")).strip()
        case_id = str(payload.get("case_id") or os.environ.get("SIA_CASE_ID") or "adhoc")
    except json.JSONDecodeError:
        mood, case_id = raw.strip(), os.environ.get("SIA_CASE_ID", "adhoc")
    result = run(mood, case_id)
    print(json.dumps({"output": json.dumps(result)}))


if __name__ == "__main__":
    main()
