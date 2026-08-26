"""Build the self-contained demo page: what we did, what SIA found, and playable
before/after audio embedded as base64 (no server, no external files — open it and click).

    python make_report.py > report.html

Reads: baseline_audio/results.jsonl + WAVs, out/ (improved WAVs), improved_results.jsonl,
       sia_diff.patch (whatever `sia fixes show` printed), sia_failures.txt
"""
import base64, html, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))

def read(p, default=""):
    try: return open(os.path.join(HERE, p), encoding="utf-8").read()
    except OSError: return default

def rows(p):
    out = []
    for line in read(p).splitlines():
        line = line.strip()
        if line:
            try: out.append(json.loads(line))
            except json.JSONDecodeError: pass
    return out

def audio_tag(path):
    full = os.path.join(HERE, path)
    if not os.path.exists(full): return "<em>no audio</em>"
    b64 = base64.b64encode(open(full, "rb").read()).decode()
    return f'<audio controls preload="none" src="data:audio/wav;base64,{b64}"></audio>'

def checks_html(r):
    c = r.get("checks", {})
    return " ".join(f'<span class="chk {"ok" if v else "bad"}">{html.escape(k)}</span>' for k, v in c.items())

base = {r["case_id"]: r for r in rows("baseline_audio/results.jsonl")}
imp  = {r["case_id"]: r for r in rows("improved_results.jsonl")}
b_ok = sum(1 for r in base.values() if r.get("correct")); b_n = len(base)
i_ok = sum(1 for r in imp.values() if r.get("correct"));  i_n = len(imp)

case_rows = ""
for cid, b in base.items():
    i = imp.get(cid, {})
    case_rows += f"""
<tr><td><b>{html.escape(cid)}</b></td>
<td>{audio_tag(f"baseline_audio/{cid}.wav")}<div class="score">{b.get("score",0):.2f}</div><div>{checks_html(b)}</div></td>
<td>{audio_tag(f"out/{cid}.wav")}<div class="score">{i.get("score",0):.2f}</div><div>{checks_html(i)}</div></td></tr>"""

print(f"""<!doctype html><meta charset="utf-8"><title>moodmusic × SIA</title>
<style>
body{{font:16px/1.5 -apple-system,system-ui,sans-serif;max-width:1000px;margin:40px auto;padding:0 20px;color:#1a1a1a}}
h1{{font-size:2rem;margin-bottom:0}} .sub{{color:#666;margin-top:4px}}
.big{{display:flex;gap:24px;margin:28px 0}} .big div{{flex:1;padding:18px 22px;border-radius:12px;background:#f4f4f5}}
.big .n{{font-size:2.6rem;font-weight:700;line-height:1}} .big .l{{color:#666;font-size:.9rem}}
table{{width:100%;border-collapse:collapse}} td,th{{padding:12px 8px;border-top:1px solid #e5e5e5;vertical-align:top;text-align:left}}
audio{{width:100%;max-width:300px}} .score{{font-weight:700;margin-top:4px}}
.chk{{display:inline-block;font-size:.72rem;padding:2px 7px;border-radius:999px;margin:2px 2px 0 0;background:#eee}}
.chk.ok{{background:#dcfce7;color:#166534}} .chk.bad{{background:#fee2e2;color:#991b1b}}
pre{{background:#0f172a;color:#e2e8f0;padding:16px;border-radius:10px;overflow:auto;font-size:.82rem}}
h2{{margin-top:44px}} .step{{margin:6px 0}}
</style>
<h1>moodmusic — a mood → music agent, improved by SIA</h1>
<p class="sub">Click a mood, it composes a loop. SIA Foundry found what was wrong and fixed it. Listen.</p>
<div class="big">
 <div><div class="n">{b_ok}/{b_n}</div><div class="l">baseline — cases passing every check</div></div>
 <div><div class="n">{i_ok}/{i_n}</div><div class="l">after SIA's fix</div></div>
</div>
<h2>Why this is a good SIA target</h2>
<p>The evaluator is <b>fully objective</b> — no LLM judge. Valid key, scale matches the mood, tempo in range,
≥80% of notes in scale, non-degenerate melody, fills the bars, WAV playable. Every failure is a named, diagnosable check.
That is what lets <code>sia failures detect</code> produce real findings instead of "unclassified failure".</p>
<h2>What we did</h2>
<div class="step">1. Wrote the agent: one LLM call → note list JSON → stdlib WAV synth. Deliberately naive prompt.</div>
<div class="step">2. <code>sia init</code> · <code>sia evals generate</code> · <code>sia evals run</code> → baseline <b>{b_ok}/{b_n}</b></div>
<div class="step">3. <code>sia failures detect</code> → <code>sia fixes propose</code> → <code>sia fixes apply</code> → <code>sia evals run</code> → <b>{i_ok}/{i_n}</b></div>
<h2>What SIA found</h2>
<pre>{html.escape(read("sia_failures.txt", "(run: sia failures list > sia_failures.txt)"))}</pre>
<h2>The fix SIA wrote — not us</h2>
<pre>{html.escape(read("sia_diff.patch", "(run: sia fixes show p1 > sia_diff.patch)"))}</pre>
<h2>Hear it</h2>
<table><tr><th>mood</th><th>baseline</th><th>after SIA</th></tr>{case_rows}</table>
<p class="sub">Project #55 on sia.hexo.ai · every scored gain came from <code>sia fixes propose</code>; the only hand-written code is the agent, the evaluator and this page.</p>
""")
