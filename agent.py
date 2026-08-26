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


INSTRUMENTS = ("lead", "bass", "pad", "drums")


def _voice(instrument: str, freq: float, t: float, i: int, length: int, sr: int) -> float:
    """One sample of one instrument. Deliberately simple synthesis, but each voice is
    distinct enough that an arrangement is audibly richer than a single line."""
    if instrument == "drums":
        # pitch 36 = kick (sine sweep), 38 = snare (noise burst), else hat (short noise)
        import random
        p = int(round(freq_to_pitch(freq)))
        if p == 36:
            f = 120.0 * math.exp(-8.0 * i / sr) + 40.0
            return math.sin(2 * math.pi * f * t) * math.exp(-12.0 * i / sr)
        if p == 38:
            return (random.random() * 2 - 1) * math.exp(-18.0 * i / sr) * 0.8
        return (random.random() * 2 - 1) * math.exp(-60.0 * i / sr) * 0.4
    env = min(1.0, i / (0.01 * sr))
    if instrument == "bass":
        env *= math.exp(-2.0 * i / max(length, 1))
        sq = 1.0 if math.sin(2 * math.pi * freq * t) > 0 else -1.0
        return env * (0.7 * math.sin(2 * math.pi * freq * t) + 0.3 * sq)
    if instrument == "pad":
        env *= min(1.0, i / (0.15 * sr)) * (1.0 - 0.6 * i / max(length, 1))
        return env * 0.5 * (math.sin(2 * math.pi * freq * t)
                            + 0.5 * math.sin(2 * math.pi * freq * 1.005 * t)
                            + 0.25 * math.sin(4 * math.pi * freq * t))
    env *= math.exp(-3.0 * i / max(length, 1))
    return env * (math.sin(2 * math.pi * freq * t) + 0.3 * math.sin(4 * math.pi * freq * t))


def freq_to_pitch(freq: float) -> float:
    return 69 + 12 * math.log2(max(freq, 1e-6) / 440.0)


def tracks_of(comp: dict) -> list[dict]:
    """Normalize a composition to a list of {instrument, notes}. A bare `notes`
    list (the naive format) is a single lead track."""
    tracks = comp.get("tracks")
    if isinstance(tracks, list) and tracks:
        out = []
        for tr in tracks:
            inst = str(tr.get("instrument", "lead")).lower()
            out.append({"instrument": inst if inst in INSTRUMENTS else "lead", "notes": tr.get("notes", [])})
        return out
    return [{"instrument": "lead", "notes": comp.get("notes", [])}]


def render_wav(comp: dict, path: str, sample_rate: int = 22050) -> float:
    """Mix every track to a 16-bit mono WAV. Returns duration in seconds."""
    bpm = float(comp.get("bpm", 100))
    sec_per_beat = 60.0 / bpm
    tracks = tracks_of(comp)
    all_notes = [n for tr in tracks for n in tr["notes"]]
    total_beats = max((float(n["start_beat"]) + float(n["dur_beats"]) for n in all_notes), default=4.0)
    total_sec = total_beats * sec_per_beat + 0.5
    n_samples = int(total_sec * sample_rate)
    buf = [0.0] * n_samples
    gain = {"lead": 0.55, "bass": 0.5, "pad": 0.3, "drums": 0.6}

    for tr in tracks:
        inst = tr["instrument"]
        for n in tr["notes"]:
            freq = 440.0 * 2 ** ((float(n["pitch"]) - 69) / 12)
            amp = gain[inst] * float(n.get("velocity", 90)) / 127.0
            start = int(float(n["start_beat"]) * sec_per_beat * sample_rate)
            length = int(float(n["dur_beats"]) * sec_per_beat * sample_rate)
            if inst == "drums":
                length = min(length, int(0.25 * sample_rate))
            for i in range(length):
                idx = start + i
                if idx >= n_samples:
                    break
                buf[idx] += amp * _voice(inst, freq, i / sample_rate, i, length, sample_rate)

    peak = max(1e-9, max(abs(x) for x in buf))
    scale = 0.9 / peak  # always normalize to -1 dBFS so quiet arrangements are audible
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
        "note_count": sum(len(t["notes"]) for t in tracks_of(comp)),
        "instruments": [t["instrument"] for t in tracks_of(comp)],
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
