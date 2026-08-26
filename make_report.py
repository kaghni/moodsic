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


def img_tag(path, alt):
    full = os.path.join(HERE, path)
    if not os.path.exists(full):
        return ""
    b64 = base64.b64encode(open(full, "rb").read()).decode()
    return f'<img src="data:image/jpeg;base64,{b64}" alt="{html.escape(alt)}" style="width:100%;border:1px solid #e5e5e5;border-radius:10px;margin:8px 0 4px">'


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
# "after" = the BEST scored run, not the latest — a later run under a stricter evaluator
# or a regressed patch must not displace the version we'd actually ship.
last = max(R, key=lambda r: (r["correct"], r["mean"])) if R else None
f_ok, f_n, f_mean = (first['correct'], first['n'], first['mean']) if first else ('—', '—', 0.0)
l_ok, l_n, l_mean = (last['correct'], last['n'], last['mean']) if last else ('—', '—', 0.0)
base_dir = os.path.join(HERE, ".sia/versions/baseline")
cases = [r["case_id"] for r in first["rows"]] if first else []

# --- curve ---------------------------------------------------------------
curve = "".join(
    f"<tr><td><code>{html.escape(r['name'])}</code></td><td><b>{r['correct']}/{r['n']}</b></td>"
    f"<td>{r['mean']:.2f}</td><td>{len(r['rows'][0].get('checks', {}))}</td><td>{', '.join(sorted({c for row in r['rows'] for c in row.get('failed_checks', [])})) or '—'}</td></tr>"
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
    if name == "baseline" or read(os.path.relpath(p, HERE)) == read(".sia/versions/baseline/agent.py"):
        continue  # baseline itself, or a dead partial dir with no patch applied
    diffs += f"<h3><code>{html.escape(name)}</code></h3><pre>{html.escape(prompt_diff(prev, p))}</pre>"
    prev = p
if not diffs:
    diffs = "<p class='muted'>No improved version yet.</p>"

def md_to_html(md):
    """Tiny markdown → HTML for DEMO.md's feedback section: headers, bullets, numbered, bold, code."""
    import re
    out, in_ul, in_ol = [], False, False
    def inline(t):
        t = html.escape(t)
        t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
        t = re.sub(r"\*(.+?)\*", r"<i>\1</i>", t)
        return re.sub(r"`([^`]+)`", r"<code>\1</code>", t)
    in_pre = False
    for line in md.splitlines():
        if line.startswith("```"):
            if in_ul: out.append("</ul>"); in_ul = False
            if in_ol: out.append("</ol>"); in_ol = False
            out.append("</pre>" if in_pre else "<pre>"); in_pre = not in_pre; continue
        if in_pre:
            out.append(html.escape(line)); continue
        if line.strip() == "---":
            out.append("<hr>"); continue
        if line.startswith("## "):
            if in_ul: out.append("</ul>"); in_ul = False
            if in_ol: out.append("</ol>"); in_ol = False
            out.append(f"<h2>{inline(line[3:])}</h2>"); continue
        if line.startswith("### "):
            if in_ul: out.append("</ul>"); in_ul = False
            if in_ol: out.append("</ol>"); in_ol = False
            out.append(f"<h3>{inline(line[4:])}</h3>")
        elif line.startswith("- "):
            if in_ol: out.append("</ol>"); in_ol = False
            if not in_ul: out.append("<ul>"); in_ul = True
            out.append(f"<li>{inline(line[2:])}</li>")
        elif re.match(r"^\d+\. ", line):
            if in_ul: out.append("</ul>"); in_ul = False
            if not in_ol: out.append("<ol>"); in_ol = True
            out.append(f"<li>{inline(line.split('. ', 1)[1])}</li>")
        elif line.strip():
            if in_ul: out.append("</ul>"); in_ul = False
            if in_ol: out.append("</ol>"); in_ol = False
            out.append(f"<p>{inline(line)}</p>")
    if in_ul: out.append("</ul>")
    if in_ol: out.append("</ol>")
    return "\n".join(out)

_fb = read("FEEDBACK.md")
feedback_html = md_to_html("\n".join(l for l in _fb.splitlines() if not l.startswith("## "))) if _fb else ""

check_list = "".join(f"<li><code>{k}</code> — {html.escape(v)}</li>" for k, v in CHECK_DOCS.items())
eval_set = "".join(f"<li><code>{html.escape(q['case_id'])}</code>: “{html.escape(q['input'])}”</li>" for q in rows("seed_questions.jsonl"))

print(f"""<!doctype html><meta charset="utf-8"><title>moodsic × SIA Foundry</title>
<style>
body{{font:16px/1.55 -apple-system,system-ui,sans-serif;max-width:1040px;margin:40px auto;padding:0 20px;color:#1a1a1a;background:#ffffff}}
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
.say{{background:#fffbeb;border-left:4px solid #f59e0b;padding:8px 14px;margin:6px 0 16px;color:#57534e;font-size:.95rem;border-radius:0 8px 8px 0}}
.cheat{{background:#fffbeb;border:1px solid #fde68a;border-radius:12px;padding:14px 20px;margin:18px 0}}
.cheat summary{{cursor:pointer;font-size:1.05rem}} .cheat h2{{margin-top:28px;border:none;font-size:1.25rem}} .cheat h3{{margin-top:18px}}
.cheat p{{margin:8px 0}} .cheat pre{{background:#1e293b}}
</style>

<h1>moodsic — a mood → music agent, improved by SIA Foundry</h1>
<p class="sub">Give it a mood, it composes a loop and renders a WAV. SIA found what was wrong and fixed it — across several rounds. Listen.</p>

<div class="big">
 <div><div class="n">{f_ok}/{f_n}</div><div class="l">baseline · mean check score {f_mean:.2f}</div></div>
 <div><div class="n">{l_ok}/{l_n}</div><div class="l">best SIA version ({html.escape(last['name']) if last else '—'}) · mean check score {l_mean:.2f}</div></div>
 <div><div class="n">{len(R)}</div><div class="l">eval runs on the dashboard · project #{PROJECT_ID}</div></div>
</div>

<h2>Hear it</h2>
<p class="say">Baseline vs. best version — same mood, same model, same renderer. Baseline: one sine voice, ~10 notes. v3: drums, bass, pad and lead, ~62 notes. Score per case with every check shown.</p>
<table><tr><th style="width:110px">mood</th><th>baseline</th><th>best SIA version — {html.escape(last['name']) if last else '—'}</th></tr>{case_rows}</table>

<h2>The improvement curve</h2>
<p class="say">The dip has two causes. Same agent code re-scored under 17 checks instead of 14: three cases fail only the new <code>pad_chords_move</code> check. And one case (<code>tense</code>) got a degenerate LLM response on that run — the agent is stochastic and has no retry on that path. Baseline is 0/5 under every revision.</p>
<table><tr><th>run</th><th>passing</th><th>mean score</th><th># checks</th><th>checks still failing</th></tr>{curve}</table>
<p class="muted">The evaluator got stricter over time: 14 checks through v3, then 17 — two relaxed after SIA flagged them <code>eval_too_strict</code>, three harder musicality checks added (chord movement, dynamics, kick+snare). Baseline is 0/5 under every revision.</p>

<h2>On the SIA Foundry dashboard</h2>
<p class="say">Project #55 as the dashboard recorded it. Every run is tied to a code SHA; <code>v3-run3</code> is the +60. The failures tab is SIA's own round-3 diagnosis — including where its own retry loop fell short.</p>
{img_tag("dashboard_runs.jpg", "SIA Foundry run history: baseline 0, v3-run3 60 (+60), v3-run4 20 under the stricter evaluator")}
<p class="muted">Run history — baseline-run6 0 → v3-run3 60 (+60) → v3-run4 20 under 17 checks.</p>
{img_tag("dashboard_failures.jpg", "SIA Foundry failure modes after v3-run4, with evidence quotes")}
<p class="muted">Failures &amp; fixes after v3-run4. SIA's evidence: "tracks stop at beat 12 while bars=4 requires reaching beat 16 … the agent's own validate_composition() would have re-prompted for, yet the final composition still violates it after the retry" and "compose() only returns {{}} when parse_composition() raised on both LLM attempts."</p>

<h2>What SIA changed — round by round</h2>
<p class="say">SIA's own rationale and diff. It identified that the prompt asked for a flat notes list while the renderer already supported multi-instrument tracks, rewrote the prompt, raised max_tokens, and added a validate-and-retry loop. None of this diff was hand-written.</p>
<p>These diffs were written by <code>sia fixes propose</code> and landed by <code>sia fixes apply</code>. We wrote none of them.</p>
{diffs}

<h2>The agent</h2>
<p class="say">One LLM call → composition JSON → WAV via the Python standard library. The renderer supported four instruments from the first commit; the naive prompt never used them — that gap is what SIA had to discover.</p>
<div class="step">One LLM call (<code>azure_ai/claude-haiku-4-5</code> via the event's LiteLLM proxy) returns the composition as JSON — key, scale, bpm, bars, note list — and <code>agent.py</code> synthesizes it with the Python standard library: <code>wave</code> + <code>math</code>. No soundfont, no numpy.</div>
<div class="step">The renderer supports four instruments (lead, bass, pad, drums). <b>The baseline prompt does not know that</b> — it asks for "a short melody" and gets one sine line. Teaching the agent to arrange is SIA's job, not ours.</div>
<div class="step">SIA contract: <code>{{"input": "melancholy", "case_id": "…"}}</code> on stdin → <code>{{"output": …}}</code> on stdout.</div>

<h2>The evaluator — objective, no LLM judge</h2>
<p class="say">17 deterministic music-theory checks, no LLM judge. A named check like <code>has_drums</code> failing on every case is a diagnosis; "sounds thin" is not. This is what makes SIA's failure detection work on this agent.</p>
<p>A case passes only if <b>every</b> check passes; partial credit is reported as <code>score</code> so <code>sia failures detect</code> sees which check fails most. All deterministic, all free, milliseconds each.</p>
<ul>{check_list}</ul>
<p>Eval set (<code>seed_questions.jsonl</code>):</p><ul>{eval_set}</ul>

<h2>The technical trail — what actually happened</h2>
<p class="say">The timeline as it happened: two bugs (one SIA's, one ours), one server outage, and one round where SIA judged the evaluator — not the agent — to be wrong and declined to patch.</p>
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
<div class="step"><b>19:11</b> — Acted on SIA's diagnosis: relaxed the two checks it flagged. Then <b>raised the bar</b> with three musicality checks (pad chords move, ≥3 velocities, kick+snare). Re-scored the <i>same</i> v3 under 17 checks: <code>v3-run4</code> <b>1/5</b>. <b>That is the dip on the dashboard curve.</b> Three of five cases fail only <code>pad_chords_move</code> (every pad is one static chord); <code>triumphant</code> passes all 17; <code>tense</code> got a degenerate LLM response that run and failed nearly everything — run-to-run variance, not the evaluator.</div>
<div class="step"><b>19:13</b> — Round 3: <code>sia failures detect</code> ran 4m15s, then <b><code>503: no healthy upstream</code></b> — the Foundry backend went down under event load. <code>fixes propose</code> then read the stale round-2 store and proposed nothing. Retried at 19:18: <code>503</code> again, backend fully down. Armed a watcher to fire the round the moment it recovered; deadline 19:27.</div>
<div class="step"><b>19:21</b> — Round 3 detect (after the server recovered) named three modes. Two are on SIA's own patch: the retry guard re-prompts but doesn't enforce the bar-fill it asked for, and <code>compose()</code> returns <code>{{}}</code> when both LLM attempts fail to parse — which is exactly what happened to <code>tense</code> in v3-run4. SIA diagnosed the weakness in its own fix. Propose returned no patch before time ran out.</div>
<div class="step"><b>Final:</b> baseline <b>0/5</b> → v3 <b>3/5</b>. One SIA-authored patch. Round 3 never landed — the backend stayed overloaded past the deadline. Total SIA spend on this project: $1.84 (dashboard figure).</div>

<h2>Our feedback on SIA Foundry, from this use case</h2>
<p class="say">What worked, what hurt, ranked by what it cost us tonight — written while it was fresh.</p>
{feedback_html}

<p class="sub" style="margin-top:40px">Every scored gain came from <code>sia fixes propose</code>. The hand-written code is the agent, the evaluator, and this page.</p>
""")
