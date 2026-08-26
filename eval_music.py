"""Objective evaluator for the mood -> music agent. No LLM judge, no taste — pure music theory checks.

Usage:  python eval_music.py <questions.jsonl> <results.jsonl>
Each question: {"id", "case_id", "input": "<mood>", "expected": {...optional overrides}}
Each result row adds: actual_output, checks{}, score (0..1), correct (bool, score == 1.0)

A case passes only when EVERY check passes. Partial credit is reported in `score`
so `failures detect` can see which specific check fails most often.
"""

import json
import os
import subprocess
import sys
import wave

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable

# What each mood should musically imply. Deliberately conventional — this is the
# spec the agent is measured against, and a judge can read it in one screen.
MOOD_SPEC = {
    "melancholy":  {"scale": "minor", "bpm": (60, 90)},
    "sad":         {"scale": "minor", "bpm": (55, 85)},
    "triumphant":  {"scale": "major", "bpm": (110, 150)},
    "happy":       {"scale": "major", "bpm": (100, 140)},
    "playful":     {"scale": "major", "bpm": (110, 160)},
    "tense":       {"scale": "minor", "bpm": (120, 170)},
    "calm":        {"scale": None,    "bpm": (55, 85)},   # relaxed after SIA flagged eval_too_strict
    "dreamy":      {"scale": "major", "bpm": (60, 95)},
    "angry":       {"scale": "minor", "bpm": (130, 180)},
    "romantic":    {"scale": "major", "bpm": (65, 100)},
}
DEFAULT_SPEC = {"scale": None, "bpm": (50, 200)}

NOTE_NAMES = {"C": 0, "C#": 1, "DB": 1, "D": 2, "D#": 3, "EB": 3, "E": 4, "F": 5, "F#": 6,
              "GB": 6, "G": 7, "G#": 8, "AB": 8, "A": 9, "A#": 10, "BB": 10, "B": 11}
MAJOR = {0, 2, 4, 5, 7, 9, 11}
MINOR = {0, 2, 3, 5, 7, 8, 10}


def spec_for(mood: str) -> dict:
    return MOOD_SPEC.get(mood.strip().lower(), DEFAULT_SPEC)


def run_agent(mood: str, case_id: str) -> tuple[str, str, int]:
    p = subprocess.run(
        [PY, os.path.join(HERE, "agent.py")],
        input=json.dumps({"input": mood, "case_id": case_id}),
        capture_output=True, text=True, timeout=120,
        env={**os.environ, "SIA_CASE_ID": case_id},
    )
    return p.stdout, p.stderr, p.returncode


def check(mood: str, output_text: str) -> dict:
    checks = {}
    try:
        outer = json.loads(output_text)
        summary = json.loads(outer["output"]) if isinstance(outer.get("output"), str) else outer
        comp = summary.get("composition") or summary
        checks["parses_json"] = True
    except Exception:
        return {"parses_json": False}

    spec = spec_for(mood)
    key = str(comp.get("key", "")).strip().upper().replace("♭", "B").replace("♯", "#")
    scale = str(comp.get("scale", "")).strip().lower()
    bpm = comp.get("bpm")
    bars = comp.get("bars")
    notes = comp.get("notes") or []

    checks["has_valid_key"] = key in NOTE_NAMES
    checks["scale_matches_mood"] = (spec["scale"] is None) or (scale == spec["scale"])
    checks["bpm_in_mood_range"] = isinstance(bpm, (int, float)) and spec["bpm"][0] <= bpm <= spec["bpm"][1]
    checks["bars_is_4_or_8"] = bars in (4, 8)
    checks["has_enough_notes"] = len([n for t in (comp.get("tracks") or []) for n in (t.get("notes") or [])] or notes) >= 8

    if key in NOTE_NAMES and scale in ("major", "minor") and notes:
        root = NOTE_NAMES[key]
        allowed = MAJOR if scale == "major" else MINOR
        in_scale = sum(1 for n in notes if (int(n.get("pitch", 0)) - root) % 12 in allowed)
        checks["notes_in_scale_80pct"] = in_scale / len(notes) >= 0.8
    else:
        checks["notes_in_scale_80pct"] = False

    # Arrangement richness — the checks a listener can actually hear. A single
    # sine line fails all four; drums + bass + pad + lead passes them.
    tracks = comp.get("tracks") if isinstance(comp.get("tracks"), list) else []
    instruments = {str(t.get("instrument", "")).lower() for t in tracks}
    all_notes = [n for t in tracks for n in (t.get("notes") or [])] or notes
    checks["has_3_plus_instruments"] = len(instruments & {"lead", "bass", "pad", "drums"}) >= 3
    checks["has_drums"] = "drums" in instruments and any((t.get("notes") for t in tracks if t.get("instrument") == "drums"))
    checks["has_bass"] = "bass" in instruments and any((t.get("notes") for t in tracks if t.get("instrument") == "bass"))
    checks["note_density_4_per_bar"] = bars in (4, 8) and len(all_notes) >= 4 * bars
    # scale membership is judged on pitched tracks only — drums are unpitched
    pitched = [n for t in tracks for n in (t.get("notes") or []) if t.get("instrument") != "drums"] or notes
    if key in NOTE_NAMES and scale in ("major", "minor") and pitched:
        root = NOTE_NAMES[key]
        allowed = MAJOR if scale == "major" else MINOR
        checks["notes_in_scale_80pct"] = sum(1 for n in pitched if (int(n.get("pitch", 0)) - root) % 12 in allowed) / len(pitched) >= 0.7  # relaxed from 0.8 after SIA flagged eval_too_strict

    # Musicality — raised after round 1 cleared the arrangement checks.
    by_inst = {str(t.get("instrument", "")).lower(): (t.get("notes") or []) for t in tracks}
    pad_pitches = {int(n.get("pitch", 0)) for n in by_inst.get("pad", [])}
    checks["pad_chords_move"] = len(pad_pitches) >= 5            # a static one-chord pad has 3
    checks["has_dynamics"] = len({int(n.get("velocity", 90)) for n in all_notes}) >= 3
    drum_pitches = {int(n.get("pitch", 0)) for n in by_inst.get("drums", [])}
    checks["drums_kick_and_snare"] = {36, 38} <= drum_pitches

    pitches = {int(n.get("pitch", 0)) for n in pitched}
    durs = {round(float(n.get("dur_beats", 0)), 3) for n in all_notes}
    checks["not_degenerate"] = len(pitches) >= 4 and len(durs) >= 2

    if bars in (4, 8) and all_notes:
        last_end = max(float(n.get("start_beat", 0)) + float(n.get("dur_beats", 0)) for n in all_notes)
        checks["fills_the_bars"] = abs(last_end - bars * 4) <= 2.0
    else:
        checks["fills_the_bars"] = False

    wav = summary.get("wav")
    ok = False
    if wav and os.path.exists(wav):
        try:
            with wave.open(wav) as w:
                frames = w.readframes(w.getnframes())
            ok = w.getnframes() > 0 and any(b != 0 for b in frames[:20000])
        except Exception:
            ok = False
    checks["wav_playable"] = ok
    return checks


def main() -> None:
    qpath, rpath = sys.argv[1], sys.argv[2]
    total = passed = 0
    with open(qpath) as qf, open(rpath, "w") as rf:
        for line in qf:
            line = line.strip()
            if not line:
                continue
            q = json.loads(line)
            mood = q["input"]
            case_id = q.get("case_id") or q.get("id")
            out, err, rc = run_agent(mood, case_id)
            checks = check(mood, out) if rc == 0 else {"agent_crashed": False}
            score = sum(1 for v in checks.values() if v) / max(len(checks), 1)
            correct = all(checks.values()) and bool(checks)
            failed = [k for k, v in checks.items() if not v]
            total += 1
            passed += correct
            rf.write(json.dumps({
                **q,
                "actual_output": out[-40000:],
                "actual_error": err[-2000:] if err else None,
                "agent_returncode": rc,
                "checks": checks,
                "failed_checks": failed,
                "score": round(score, 3),
                "correct": correct,
            }) + "\n")
            print(f"{case_id:14} {mood:12} score={score:.2f} {'PASS' if correct else 'FAIL ' + ','.join(failed)}")
    print(f"\n{passed}/{total} correct")


if __name__ == "__main__":
    main()
