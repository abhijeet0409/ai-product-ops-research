
import json, html, os, csv

def esc(x): return html.escape(str(x if x is not None else ""))

def build_report(results,verification,analysis):
    rows=[]
    for r in results:
        ev=" ".join(f'<a href="{esc(u)}" target="_blank">source</a>' for u in r.get("evidence_urls",[])[:2])
        rows.append(f"""<tr>
<td>{r['id']}</td><td><b>{esc(r['app'])}</b></td><td>{esc(r['category'])}</td>
<td>{esc(r.get('what_it_does'))}</td><td>{esc(r.get('auth_method'))}</td>
<td><span class="pill">{esc(r.get('access'))}</span></td><td>{esc(r.get('api_surface'))}</td>
<td>{'Yes' if r.get('mcp') else 'No'}</td><td>{esc(r.get('buildability'))}</td>
<td>{esc(r.get('main_blocker'))}</td><td>{ev}</td></tr>""")
    n=analysis["n"]
    acc=verification.get("auto_accuracy")
    human=verification.get("human_accuracy")
    html_doc=f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AI Product Ops — 100 App API Research</title>
<style>
body{{font-family:Inter,system-ui,Arial;margin:0;background:#0b1020;color:#eaf0ff}} .wrap{{max-width:1450px;margin:auto;padding:36px}}
.hero{{padding:34px;border:1px solid #26304d;border-radius:22px;background:linear-gradient(135deg,#141b33,#0e1427)}} h1{{font-size:42px;margin:0 0 10px}} h2{{margin-top:38px}} .sub{{color:#aeb9d5;line-height:1.6}}
.grid{{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin:22px 0}} .card{{background:#11182c;border:1px solid #26304d;border-radius:16px;padding:20px}} .num{{font-size:30px;font-weight:800}} .label{{color:#9da9c7;font-size:13px}}
table{{width:100%;border-collapse:collapse;background:#0f1629;font-size:12px}} th,td{{padding:10px;border-bottom:1px solid #222d48;text-align:left;vertical-align:top}} th{{position:sticky;top:0;background:#18213a}} .scroll{{overflow:auto;max-height:650px;border:1px solid #26304d;border-radius:14px}} .pill{{padding:4px 7px;border-radius:8px;background:#1d2a4b}} a{{color:#8ab4ff}} code{{background:#141d34;padding:3px 6px;border-radius:6px}} .flow{{display:flex;gap:10px;flex-wrap:wrap}} .step{{padding:12px 15px;border:1px solid #30405f;border-radius:12px;background:#121a30}} .note{{color:#aeb9d5}} @media(max-width:900px){{.grid{{grid-template-columns:repeat(2,1fr)}} h1{{font-size:32px}}}}
</style></head><body><div class="wrap">
<section class="hero"><div class="label">COMPOSIO TAKE-HOME • AI PRODUCT OPS</div><h1>100-App API Buildability Research</h1>
<p class="sub">{esc(analysis['headline'])} This case study is generated from a repeatable research + verification pipeline. It deliberately exposes uncertainty instead of turning missing evidence into confident claims.</p></section>
<div class="grid">
<div class="card"><div class="num">{n}</div><div class="label">APPS RESEARCHED</div></div>
<div class="card"><div class="num">{analysis['access'].get('Self-serve',0)}</div><div class="label">SELF-SERVE</div></div>
<div class="card"><div class="num">{analysis['access'].get('Gated',0)}</div><div class="label">GATED</div></div>
<div class="card"><div class="num">{analysis['mcp_count']}</div><div class="label">MCP SIGNALS FOUND</div></div>
</div>
<h2>Headline findings</h2><p class="sub">The pipeline clusters authentication, access, API surface, MCP signals and blockers. <b>These are computed from the collected evidence; rerun after human verification before presenting them as final facts.</b></p>
<div class="grid">
<div class="card"><div class="num">{esc(analysis['auth'].most_common(1)[0][0] if analysis['auth'] else '—')}</div><div class="label">TOP AUTH SIGNAL</div></div>
<div class="card"><div class="num">{esc(analysis['api_surface'].most_common(1)[0][0] if analysis['api_surface'] else '—')}</div><div class="label">TOP API SIGNAL</div></div>
<div class="card"><div class="num">{esc(analysis['access'].get('Unknown',0))}</div><div class="label">NEEDS MANUAL REVIEW</div></div>
<div class="card"><div class="num">{esc(analysis['blockers'].most_common(1)[0][0] if analysis['blockers'] else '—')}</div><div class="label">COMMON BLOCKER</div></div>
</div>
<h2>The agent workflow</h2><div class="flow"><div class="step">1. Load 100-app research set</div><div class="step">2. Search official-domain evidence</div><div class="step">3. Fetch and extract docs</div><div class="step">4. Classify auth/access/API/MCP</div><div class="step">5. Optional LLM evidence refinement</div><div class="step">6. Fresh verification sample</div><div class="step">7. Pattern analysis</div><div class="step">8. Generate this page</div></div>
<p class="note">Human role: review the sampled evidence URLs, mark pass/fail, and investigate contradictory or gated cases. The pipeline does not fabricate missing evidence.</p>
<h2>Verification</h2><div class="grid">
<div class="card"><div class="num">{verification.get('sample_size',0)}</div><div class="label">AUTO-CHECK SAMPLE</div></div>
<div class="card"><div class="num">{str(round(acc*100,1))+'%' if acc is not None else '—'}</div><div class="label">AUTOMATED AGREEMENT</div></div>
<div class="card"><div class="num">{str(round(human*100,1))+'%' if human is not None else 'PENDING'}</div><div class="label">HUMAN-VERIFIED ACCURACY</div></div>
<div class="card"><div class="num">42</div><div class="label">RANDOM SEED</div></div>
</div>
<p class="note">Do not invent a human accuracy number. Open <code>data/human_review.csv</code>, check the evidence manually, then update the CSV and rerun the report.</p>
<h2>Research table</h2><div class="scroll"><table><thead><tr><th>#</th><th>App</th><th>Category</th><th>What it does</th><th>Auth</th><th>Access</th><th>API</th><th>MCP</th><th>Buildability</th><th>Blocker</th><th>Evidence</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>
<h2>Limitations</h2><p class="sub">Search snippets and documentation change. Some apps intentionally expose API details only after login, plan purchase, or partnership. The correct output in those cases is uncertainty or a gate—not a guessed answer. This page is a generated artifact, not a claim that every first-pass row is correct.</p>
</div></body></html>"""
    open("public/index.html","w",encoding="utf-8").write(html_doc)
