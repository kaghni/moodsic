"""Build the self-contained demo page: the full technical trail, what SIA found and
changed per round, and playable before/after audio embedded as base64 (no server —
open the file and click play).

    python make_report.py > report.html

Everything is read from .sia/ so the page reflects exactly what ran:
  .sia/runs/*/eval_results.jsonl      -> score per run, per case, per check
  .sia/versions/*/agent.py            -> the diff SIA wrote, version by version
  .sia/versions/*/out/<case>.wav      -> audio per version
  baseline_audio/                     -> baseline WAVs (snapshotted before any fix)
"""
import base64, difflib, glob, html, json, os

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT_ID = 55
# v3-run2 was scored by an evaluator revision that mis-read multi-track output. Fixed,
# verified offline that baseline is unaffected, re-run as v3-run3. v2 is a dead partial dir.
EXCLUDE_RUNS = {"v3-run2"}

CHECK_DOCS = {
    "parses_json": "agent output is valid JSON",
    "has_valid_key": "key is a real note name (C, F#, Bb…)",
    "scale_matches_mood": "major/minor matches what the mood implies",
    "bpm_in_mood_range": "tempo inside the mood's range (melancholy 60–90, triumphant 110–150…)",
    "bars_is_4_or_8": "4 or 8 bars",
    "has_enough_notes": "≥ 8 notes total",
    "notes_in_scale_80pct": "≥ 80% of pitched notes in the declared scale (drums excluded)",
    "not_degenerate": "≥ 4 distinct pitches and ≥ 2 distinct durations",
    "fills_the_bars": "last note ends within 2 beats of the bar count",
    "wav_playable": "WAV exists and is not silent",
    "has_3_plus_instruments": "≥ 3 of lead / bass / pad / drums",
    "has_drums": "a drums track with notes",
    "has_bass": "a bass track with notes",
    "note_density_4_per_bar": "≥ 4 notes per bar across all tracks",
}


def read(p, default=""):
    try:
        return open(os.path.join(HERE, p), encoding="utf-8").read()
    except OSError:
        return default


def rows(p):
    out = []
    for line in read(p).splitlines():
        line = line.strip()
        if line:
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return out


def runs():
    """Every SIA run that produced results, oldest first."""
    found = []
    for p in glob.glob(os.path.join(HERE, ".sia/runs/*/eval_results.jsonl")):
        rs = rows(os.path.relpath(p, HERE))
        name = os.path.basename(os.path.dirname(p))
        if not rs or "has_drums" not in rs[0].get("checks", {}) or name in EXCLUDE_RUNS:
            continue
        found.append({
            "name": name,
            "mtime": os.path.getmtime(p),
            "rows": rs,
            "correct": sum(1 for r in rs if r.get("correct")),
            "n": len(rs),
            "mean": sum(r.get("score", 0) for r in rs) / len(rs),
            "version_dir": os.path.join(HERE, ".sia/versions", name.split("-run")[0]),
        })
    return sorted(found, key=lambda r: r["mtime"])


def versions():
    vs = []
    for p in glob.glob(os.path.join(HERE, ".sia/versions/*/agent.py")):
        vs.append((os.path.getmtime(p), os.path.basename(os.path.dirname(p)), p))
    return [(n, p) for _, n, p in sorted(vs)]


def audio_tag(path):
    if not path or not os.path.exists(path):
        return "<em class='muted'>no audio</em>"
    b64 = base64.b64encode(open(path, "rb").read()).decode()
    return f'<audio controls preload="none" src="data:audio/wav;base64,{b64}"></audio>'


def checks_html(r):
    return " ".join(
        f'<span class="chk {"ok" if v else "bad"}" title="{html.escape(CHECK_DOCS.get(k, ""))}">{html.escape(k)}</span>'
        for k, v in r.get("checks", {}).items()
    )


def prompt_diff(a_path, b_path):
    a = read(os.path.relpath(a_path, HERE)).splitlines()
    b = read(os.path.relpath(b_path, HERE)).splitlines()
    d = list(difflib.unified_diff(a, b, "baseline/agent.py", os.path.basename(os.path.dirname(b_path)) + "/agent.py", lineterm="", n=2))
    return "\n".join(d) if d else "(no change)"


R = runs()
V = versions()
first = R[0] if R else None
last = R[-1] if R else None
f_ok, f_n, f_mean = (first['correct'], first['n'], first['mean']) if first else ('—', '—', 0.0)
l_ok, l_n, l_mean = (last['correct'], last['n'], last['mean']) if last else ('—', '—', 0.0)
base_dir = os.path.join(HERE, ".sia/versions/baseline")
cases = [r["case_id"] for r in first["rows"]] if first else []

# --- curve ---------------------------------------------------------------
curve = "".join(
    f"<tr><td><code>{html.escape(r['name'])}</code></td><td><b>{r['correct']}/{r['n']}</b></td>"
    f"<td>{r['mean']:.2f}</td><td>{', '.join(sorted({c for row in r['rows'] for c in row.get('failed_checks', [])})) or '—'}</td></tr>"
    for r in R
)

# --- per-case before/after ----------------------------------------------
case_rows = ""
for cid in cases:
    b = next((x for x in first["rows"] if x["case_id"] == cid), {})
    i = next((x for x in last["rows"] if x["case_id"] == cid), {}) if last is not first else {}
    b_wav = os.path.join(HERE, "baseline_audio", f"{cid}.wav")
    i_wav = os.path.join(last["version_dir"], "out", f"{cid}.wav") if last else None
    case_rows += f"""
<tr><td><b>{html.escape(cid)}</b></td>
<td>{audio_tag(b_wav)}<div class="score">{b.get('score', 0):.2f}</div><div>{checks_html(b)}</div></td>
<td>{audio_tag(i_wav)}<div class="score">{i.get('score', 0):.2f}</div><div>{checks_html(i)}</div></td></tr>"""

# --- what SIA changed, version by version -------------------------------
diffs = ""
prev = os.path.join(base_dir, "agent.py")
for name, p in V:
    if name == "baseline":
        continue
    diffs += f"<h3><code>{html.escape(name)}</code></h3><pre>{html.escape(prompt_diff(prev, p))}</pre>"
    prev = p
if not diffs:
    diffs = "<p class='muted'>No improved version yet.</p>"

check_list = "".join(f"<li><code>{k}</code> — {html.escape(v)}</li>" for k, v in CHECK_DOCS.items())
eval_set = "".join(f"<li><code>{html.escape(q['case_id'])}</code>: “{html.escape(q['input'])}”</li>" for q in rows("seed_questions.jsonl"))

print(f"""<!doctype html><meta charset="utf-8"><title>moodmusic × SIA Foundry</title>
<style>
body{{font:16px/1.55 -apple-system,system-ui,sans-serif;max-width:1040px;margin:40px auto;padding:0 20px;color:#1a1a1a}}
h1{{font-size:2.1rem;margin-bottom:0}} .sub{{color:#666;margin-top:4px}} .muted{{color:#888}}
.big{{display:flex;gap:20px;margin:28px 0}} .big div{{flex:1;padding:18px 22px;border-radius:12px;background:#f4f4f5}}
.big .n{{font-size:2.6rem;font-weight:700;line-height:1}} .big .l{{color:#666;font-size:.9rem;margin-top:6px}}
table{{width:100%;border-collapse:collapse;margin:12px 0}} td,th{{padding:10px 8px;border-top:1px solid #e5e5e5;vertical-align:top;text-align:left}}
audio{{width:100%;max-width:300px}} .score{{font-weight:700;margin-top:4px}}
.chk{{display:inline-block;font-size:.7rem;padding:2px 7px;border-radius:999px;margin:2px 2px 0 0;background:#eee;cursor:help}}
.chk.ok{{background:#dcfce7;color:#166534}} .chk.bad{{background:#fee2e2;color:#991b1b}}
pre{{background:#0f172a;color:#e2e8f0;padding:14px 16px;border-radius:10px;overflow:auto;font-size:.8rem;line-height:1.45}}
h2{{margin-top:44px;border-bottom:2px solid #eee;padding-bottom:6px}} h3{{margin-bottom:4px}}
li{{margin:3px 0}} .step{{margin:6px 0}} code{{background:#f1f1f1;padding:1px 5px;border-radius:4px;font-size:.9em}}
pre code{{background:none;padding:0}}
</style>

<h1>moodmusic — a mood → music agent, improved by SIA Foundry</h1>
<p class="sub">Give it a mood, it composes a loop and renders a WAV. SIA found what was wrong and fixed it — across several rounds. Listen.</p>

<div class="big">
 <div><div class="n">{f_ok}/{f_n}</div><div class="l">baseline · mean check score {f_mean:.2f}</div></div>
 <div><div class="n">{l_ok}/{l_n}</div><div class="l">after SIA · mean check score {l_mean:.2f}</div></div>
 <div><div class="n">{len(R)}</div><div class="l">eval runs on the dashboard · project #{PROJECT_ID}</div></div>
</div>

<h2>Hear it</h2>
<table><tr><th style="width:110px">mood</th><th>baseline</th><th>after SIA</th></tr>{case_rows}</table>

<h2>The improvement curve</h2>
<table><tr><th>run</th><th>passing</th><th>mean score</th><th>checks still failing</th></tr>{curve}</table>

<h2>What SIA changed — round by round</h2>
<p>These diffs were written by <code>sia fixes propose</code> and landed by <code>sia fixes apply</code>. We wrote none of them.</p>
{diffs}

<h2>The agent</h2>
<div class="step">One LLM call (<code>azure_ai/claude-haiku-4-5</code> via the event's LiteLLM proxy) returns the composition as JSON — key, scale, bpm, bars, note list — and <code>agent.py</code> synthesizes it with the Python standard library: <code>wave</code> + <code>math</code>. No soundfont, no numpy.</div>
<div class="step">The renderer supports four instruments (lead, bass, pad, drums). <b>The baseline prompt does not know that</b> — it asks for "a short melody" and gets one sine line. Teaching the agent to arrange is SIA's job, not ours.</div>
<div class="step">SIA contract: <code>{{"input": "melancholy", "case_id": "…"}}</code> on stdin → <code>{{"output": …}}</code> on stdout.</div>

<h2>The evaluator — objective, no LLM judge</h2>
<p>A case passes only if <b>every</b> check passes; partial credit is reported as <code>score</code> so <code>sia failures detect</code> sees which check fails most. All deterministic, all free, milliseconds each.</p>
<ul>{check_list}</ul>
<p>Eval set (<code>seed_questions.jsonl</code>):</p><ul>{eval_set}</ul>

<h2>The technical trail — what actually happened</h2>
<div class="step"><b>18:43</b> — agent runs clean by hand (getting-started step 5): A minor, 60 bpm, 4 bars, 11 notes, playable WAV.</div>
<div class="step"><b>18:44</b> — <code>sia init</code> registers project #{PROJECT_ID}, picks <code>.venv/bin/python</code> (3.12), snapshots <code>.sia/versions/baseline</code>.</div>
<div class="step"><b>18:48</b> — skipped <code>sia evals generate</code>: its <code>exact/contains</code> criteria can't express "notes in scale". Pointed <code>[engine] questions_file / eval_command</code> at our own evaluator instead.</div>
<div class="step"><b>18:48</b> — first <code>sia evals run</code>: <b>0/5 produced a result</b>. Contract bug: SIA reads <code>eval_results.jsonl</code>, our command wrote <code>results.jsonl</code>. That is the "dirty" 0-case run on the dashboard. One-word fix.</div>
<div class="step"><b>18:49</b> — second run: all 5 LLM calls completed locally, then <code>sia.hexo.ai</code> returned 503 on upload (~100 people on one backend). Retried.</div>
<div class="step"><b>18:53</b> — <code>baseline-run6</code>: <b>{f_ok}/{f_n}</b>, mean {f_mean:.2f}. Every case fails the four arrangement checks — the naive prompt produces one voice.</div>
<div class="step"><b>18:55</b> — <code>sia improve --max-rounds 3 --max-cost 3.00</code>. Round 1 detected 5 failure modes ($0.43) and proposed p1 — then <b>crashed in apply</b>: <code>shutil.Error</code> copying <code>versions/baseline/traces</code>, a dangling symlink SIA itself created. <code>improve resume</code> hit it again and advanced to round 2 <i>without applying</i>. Cancelled it, applied p1 by hand.</div>
<div class="step"><b>19:01</b> — <code>sia fixes apply p1</code> → v3. First eval showed every case failing <code>not_degenerate</code> + <code>fills_the_bars</code> uniformly — <b>our evaluator bug</b> (two sites read the flat <code>notes</code> list, which is empty for multi-track output). Fixed, re-scored the baseline offline (unchanged: 0/5, 0.67), re-ran.</div>
<div class="step"><b>19:04</b> — <code>v3-run3</code>: <b>3/5, +60 on the dashboard</b>. Every case now has lead + bass + drums + pad; ~62 notes where the baseline had 10. Committed so the run is attributable to a code version.</div>
<div class="step"><b>19:06</b> — Round 2 by hand: <code>sia failures detect</code> ($0.22) → <b>1 mode: <code>f_eval_too_strict</code> — "Eval rejects correct answers"</b> (tense drifts out of scale; calm chose minor). <code>sia fixes propose</code> → <b>0 patches</b>: "2 failures look like eval content issues — <code>--mode eval</code> isn't built yet." SIA declined to overfit the agent to a debatable evaluator. We agree with it, and did not loosen the eval to chase the number.</div>
<div class="step"><b>Final:</b> baseline 0/5 → v3 3/5 (+60). One SIA-authored patch. Total SIA spend ≈ $0.90.</div>

<p class="sub" style="margin-top:40px">Every scored gain came from <code>sia fixes propose</code>. The hand-written code is the agent, the evaluator, and this page.</p>
""")
