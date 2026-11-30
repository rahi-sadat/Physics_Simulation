"""Build a self-contained, inspectable HTML report and a static chart."""
import os
os.environ['OPENBLAS_NUM_THREADS']='1'
os.environ['OMP_NUM_THREADS']='1'
os.environ['MKL_NUM_THREADS']='1'
import base64
import html
import json
from pathlib import Path
import statistics

from PIL import Image,ImageDraw,ImageFont
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

OUT=Path(__file__).resolve().parent
E=html.escape

def embed(path):
    mime='image/png' if path.suffix=='.png' else 'image/jpeg'
    return f'data:{mime};base64,'+base64.b64encode(path.read_bytes()).decode()

def evidence(items):
    if not items:
        return '<span class="muted">No overlapping reading</span>'
    return '<br>'.join(f'<code>{E(v["text"])}</code> <span class="muted">{v.get("confidence",0):.2f}'+(' · conflict' if v.get('ocr_conflict') else '')+'</span>' for v in items[:3])

def main():
    data=json.loads((OUT/'scores.json').read_text(encoding='utf8'))
    env=json.loads((OUT/'environment.json').read_text(encoding='utf8'))
    s=data['summary'];cases=data['cases'];n=s['labels'];counts=s['counts']
    rapid=[c['timings']['rapidocr'] for c in cases if c['timings'].get('rapidocr') is not None]
    easy=[c['timings']['easyocr-bn'] for c in cases if c['timings'].get('easyocr-bn') is not None]
    limit=sum(any(t['stage']=='easyocr-bn' and t['status']!='ready' for t in c['engine_stages']) for c in cases)
    complete=len(cases)==20
    (OUT/'annotated').mkdir(exist_ok=True)
    for c in cases:
        im=Image.open(OUT/'processed'/f"{c['id']}.png").convert('RGB')
        font=ImageFont.truetype('C:/Windows/Fonts/arial.ttf',max(10,min(18,im.width//50)))
        d=ImageDraw.Draw(im)
        for t in c['labels']:
            col='#218453' if t['correct']['rapid_recognition'] else '#d97706' if t['correct']['hybrid_recognition'] else '#be123c'
            d.rectangle(t['bbox'],outline=col,width=3)
            a,b,_,_=t['bbox'];text=t['id']
            pos=(max(0,a),max(0,b-font.size-3));box=d.textbbox(pos,text,font=font);d.rectangle(box,fill='white');d.text(pos,text,fill=col,font=font)
        im.thumbnail((1000,650));im.save(OUT/'annotated'/f"{c['id']}.jpg",quality=88)

    plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'axes.spines.top':False,'axes.spines.right':False})
    fig,(ax,tx)=plt.subplots(1,2,figsize=(13,5.8),gridspec_kw={'width_ratios':[.9,1.7]})
    vals=[counts['rapid_recognition'],counts['hybrid_recognition'],counts['rapid'],counts['hybrid']]
    names=['Rapid: value + unit read','Both: value + unit read','Rapid: parser-ready','Both: parser-ready']
    bars=ax.barh(names[::-1],vals[::-1],color=['#0f766e','#2563eb','#0f766e','#2563eb'])
    ax.set_xlim(0,n*1.18);ax.set_xlabel(f'Correct target coverage (out of {n})');ax.set_title('Recognition and application parsing differ',loc='left',pad=18)
    for b,v in zip(bars,vals[::-1]):
        ax.text(v+1,b.get_y()+b.get_height()/2,f'{v}/{n}',va='center',fontweight='bold')
    x=np.arange(len(cases));r=np.array([c['timings'].get('rapidocr',0) or 0 for c in cases]);b=np.array([c['timings'].get('easyocr-bn',0) or 0 for c in cases])
    tx.bar(x,r,label='RapidOCR',color='#2563eb');tx.bar(x,b,bottom=r,label='Additional EasyOCR',color='#e7a03d')
    tx.set_xticks(x,[c['id'] for c in cases],rotation=0);tx.set_ylim(0,max(r+b)*1.22);tx.set_ylabel('Measured engine wall time (seconds)');tx.set_xlabel('Image number');tx.set_title('Sequential OCR time in the live application',loc='left',pad=18);tx.legend(frameon=False);tx.grid(axis='y',alpha=.15);tx.set_axisbelow(True)
    fig.tight_layout(pad=2);fig.savefig(OUT/'comparison.png',dpi=150,bbox_inches='tight');plt.close(fig)

    rows=[];details=[];misses=[];rescues=[];losses=[]
    for c in cases:
        g=len(c['labels']);status=next((t['status'] for t in c['engine_stages'] if t['stage']=='easyocr-bn'),'not run')
        rows.append(f'<tr><td><a href="#case-{c["id"]}">{c["id"]}</a></td><td>{E(c["file"])}</td><td>{g}</td><td>{c["counts"]["rapid_recognition"]}/{g}</td><td>{c["counts"]["hybrid_recognition"]}/{g}</td><td>{c["counts"]["rapid"]}/{g}</td><td>{c["counts"]["hybrid"]}/{g}</td><td>{c["timings"].get("rapidocr",0):.2f}</td><td>{c["timings"].get("easyocr-bn",0):.2f}</td><td>{E(status)}</td></tr>')
        labelrows=[]
        for t in c['labels']:
            rv=t['correct']['rapid_recognition'];hv=t['correct']['hybrid_recognition'];rp=t['correct']['rapid'];hp=t['correct']['hybrid']
            labelrows.append(f'<tr><td>{t["id"]}<br><strong>{E(t["text"])}</strong></td><td>{evidence(t["rapid_nearby"])}</td><td>{evidence(t["easy_nearby"])}</td><td>{"Yes" if rv else "No"}</td><td>{"Yes" if hv else "No"}</td><td>{"Yes" if rp else "No"} → {"Yes" if hp else "No"}</td></tr>')
            if not rv:misses.append(f'<li><a href="#case-{c["id"]}">{t["id"]}</a> · {E(c["file"])} · expected <strong>{E(t["text"])}</strong>: {evidence(t["rapid_nearby"])}</li>')
            if t['easy_visual_rescue'] or t['hybrid_rescue']:rescues.append(f'<li><a href="#case-{c["id"]}">{t["id"]}</a> · {E(t["text"])}: {evidence(t["easy_nearby"])}</li>')
            if t['hybrid_loss']:losses.append(f'<li><a href="#case-{c["id"]}">{t["id"]}</a> · {E(t["text"])}: {evidence(t["hybrid_nearby"])}</li>')
        details.append(f'<details id="case-{c["id"]}"><summary>{c["id"]} · {E(c["file"])} · Rapid {c["counts"]["rapid_recognition"]}/{g}; both {c["counts"]["hybrid_recognition"]}/{g}</summary><div class="case"><img class="figure" src="{embed(OUT/"annotated"/f"{c["id"]}.jpg")}" alt="Reviewed figure {c["id"]}"><p class="muted">Green: Rapid read the value and unit. Amber: recovered by EasyOCR. Red: unresolved at the application confidence floor. Boxes mark reviewed target zones, not component detections.</p><div class="scroll"><table><thead><tr><th>Target</th><th>RapidOCR evidence</th><th>EasyOCR evidence</th><th>Rapid read</th><th>Either read</th><th>Parser-ready<br>Rapid → both</th></tr></thead><tbody>{"".join(labelrows)}</tbody></table></div></div></details>')

    def pct(x):return f'{100*x/n:.1f}%'
    blocks=[f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>RapidOCR and EasyOCR — circuit benchmark</title><style>
    :root{{color-scheme:light;--ink:#15273b;--muted:#5a6c7e;--line:#dce4eb}}*{{box-sizing:border-box}}body{{margin:0;background:#edf2f6;color:var(--ink);font:16px/1.6 system-ui,-apple-system,Segoe UI,sans-serif}}main{{max-width:1240px;margin:auto;background:white;padding:45px 48px 70px}}h1{{font-size:38px;line-height:1.15;max-width:850px;margin:12px 0 20px}}h2{{font-size:25px;margin:38px 0 12px}}h3{{font-size:20px}}p{{max-width:1000px}}.eyebrow{{font-size:13px;text-transform:uppercase;letter-spacing:.1em;color:#2563eb;font-weight:700}}.lead{{font-size:21px}}.muted{{color:var(--muted);font-size:14px}}.cards{{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin:25px 0}}.card{{background:#f1f5f9;padding:20px;border-radius:10px}}.card strong{{display:block;font-size:30px;line-height:1.2;margin-bottom:9px}}.callout{{border-left:5px solid #2563eb;background:#eff6ff;padding:16px 22px;margin:20px 0}}table{{width:100%;border-collapse:collapse;font-size:14px}}th,td{{text-align:left;padding:11px 9px;border-bottom:1px solid var(--line);vertical-align:top}}th{{background:#f1f5f9;font-size:12px;white-space:nowrap}}td:nth-child(2){{overflow-wrap:anywhere}}.scroll{{overflow-x:auto}}code{{font:14px/1.5 Consolas,monospace;white-space:pre-wrap;overflow-wrap:anywhere}}a{{color:#1d4ed8}}img.chart{{width:100%;height:auto}}img.figure{{display:block;max-width:100%;max-height:650px;margin:15px auto}}details{{margin:12px 0;border:1px solid var(--line);border-radius:8px;scroll-margin-top:20px}}summary{{padding:14px 18px;cursor:pointer;font-weight:600;background:#f8fafc}}.case{{padding:16px}}li{{margin-bottom:12px}}footer{{margin-top:45px;border-top:1px solid var(--line);padding-top:20px}}@media(max-width:800px){{main{{padding:24px 18px}}h1{{font-size:30px}}.cards{{grid-template-columns:repeat(2,1fr)}}}}@media print{{main{{padding:10px}}details{{break-inside:avoid}}.cards{{grid-template-columns:repeat(4,1fr)}}}}
    </style></head><body><main><div class="eyebrow">Living Physics · OCR evaluation · 29 November 2026</div><h1>Does EasyOCR recover what RapidOCR misses?</h1><p class="lead">A paired test of {s['images']} circuit images and {n} visually transcribed value-and-unit labels.</p><p class="muted">15 supplied images + 5 additional screenshots from the same local textbook folder. {"Complete run" if complete else "INTERIM REPORT"}. All processing stayed on the local machine.</p>
    <div class="cards"><div class="card"><strong>{counts['rapid_recognition']}/{n}</strong>RapidOCR read the value and unit<br><span class="muted">{pct(counts['rapid_recognition'])} coverage at confidence ≥ 0.65</span></div><div class="card"><strong>+{s['easy_visual_rescues']}</strong>Additional readings from EasyOCR<br><span class="muted">among {n-counts['rapid_recognition']} RapidOCR misses</span></div><div class="card"><strong>{statistics.median(rapid):.2f} s</strong>Median RapidOCR time<br><span class="muted">Warm engine; one trial per image</span></div><div class="card"><strong>+{statistics.median(easy):.2f} s</strong>Median additional EasyOCR time<br><span class="muted">Runs sequentially after RapidOCR</span></div></div>
    <div class="callout"><strong>Result for this sample:</strong> EasyOCR added {s['easy_visual_rescues']} reliable value/unit recoveries. Replaying the current parser and fusion produced {s['hybrid_rescues']} parser-ready recoveries and {s['hybrid_losses']} losses caused by the combined readings. This evaluates our configured Bengali/English EasyOCR reader, not every EasyOCR model.</div>
    <img class="chart" src="{embed(OUT/'comparison.png')}" alt="Coverage and measured OCR times">
    <h2>What counts as a failure or a recovery?</h2><p><strong>Recognition coverage</strong> requires a correct numeric value and an explicit correct unit in an OCR reading overlapping the marked target. For example, <code>三E=24V</code> contains a correctly read <code>24V</code>, even though the application parser may reject the complete string. Confidence must be at least 0.65, matching the application's eligibility floor. Each reading can cover at most one target; duplicate tiles cannot inflate the count.</p><p><strong>Parser-ready coverage</strong> additionally requires that the whole selected label passes the existing strict parser and has no OCR conflict after the real <code>fuse()</code> function runs. This remains candidate coverage: component association, circuit topology, and numerical simulation correctness are not scored.</p>
    <div class="scroll"><table><thead><tr><th>Measure</th><th>RapidOCR</th><th>Both engines</th></tr></thead><tbody><tr><td>Correct value/unit candidates at confidence ≥ 0.65</td><td>{counts['rapid_recognition']}/{n} ({pct(counts['rapid_recognition'])})</td><td>{counts['hybrid_recognition']}/{n} ({pct(counts['hybrid_recognition'])})</td></tr><tr><td>Parser-ready candidates after fusion</td><td>{counts['rapid']}/{n} ({pct(counts['rapid'])})</td><td>{counts['hybrid']}/{n} ({pct(counts['hybrid'])})</td></tr><tr><td>Images with every scored value/unit read</td><td>{s['fully_recognized_rapid']}/{s['images']}</td><td>{s['fully_recognized_hybrid']}/{s['images']}</td></tr><tr><td>Images with every scored label parser-ready</td><td>{s['fully_read_rapid']}/{s['images']}</td><td>{s['fully_read_hybrid']}/{s['images']}</td></tr></tbody></table></div>
    <p class="muted">Ignoring confidence altogether, RapidOCR contains {counts['rapid_raw']} correct value/unit candidates and EasyOCR contains {counts['easy_raw']}. These raw counts indicate possible evidence, not values the application can safely accept. Confidence scores are not calibrated between engines.</p>
    <h2>Per-image results</h2><p class="muted">Read = correct numeric value + unit at confidence ≥ 0.65. Ready = selected candidate passes the current parser and conflict filter. Times are seconds, measured inside the existing application. Click an image number for the original readings.</p><div class="scroll"><table><thead><tr><th>ID</th><th>Image</th><th>Labels</th><th>Rapid read</th><th>Both read</th><th>Rapid ready</th><th>Both ready</th><th>Rapid s</th><th>Easy +s</th><th>Easy status</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>
    <h2>Recoveries and unresolved labels</h2><h3>EasyOCR recoveries</h3>{'<ul>'+''.join(rescues)+'</ul>' if rescues else '<p>No target was rescued by EasyOCR under the measured configuration and time limits.</p>'}<h3>Fusion losses</h3>{'<ul>'+''.join(losses)+'</ul>' if losses else '<p>No parser-ready RapidOCR target was lost after combining readings.</p>'}<h3>RapidOCR recognition misses</h3><ul>{''.join(misses)}</ul>
    <h2>Why the current EasyOCR backup struggles</h2><p>The installed <code>bengali.pth</code> recognizer has 169 output characters. Its alphabet includes English letters and digits but does not include <code>Ω</code>, <code>ω</code>, <code>µ</code>, or subscripts. It cannot directly emit an ohm symbol. This explains why resistance readings often end in <code>0</code>, <code>9</code>, or <code>2</code> instead. This is a model-specific limitation, not a claim about the whole EasyOCR library. See <code>model-alphabet-audit.json</code>.</p><h2>Recommendation</h2><p>{'For these printed circuit figures, the measured evidence supports making RapidOCR the default and disabling the unconditional full-figure Bengali EasyOCR pass. Keep the option to run a second reader on an unresolved crop, but do not assume it will recover the value. Improving crop selection and parser handling should be evaluated separately.' if s['easy_visual_rescues']==0 else 'Use RapidOCR first. Preserve EasyOCR as a targeted fallback for the demonstrated failure types rather than scanning every figure twice.'}</p><p>Do not interpret the RapidOCR engine time as total application latency. Detection, value recovery, wire tracing, solving, and queueing add time. A fresh RapidOCR-only end-to-end deployment was not run; its coverage is a frozen-reading ablation using the same engine outputs, so no inference noise or model reloads influence the comparison.</p>
    <h2>Method and limits</h2><ul><li>Sources: all 15 requested files, plus screenshots ending <code>235139</code>, <code>012413</code>, <code>012743</code>, <code>012833</code>, and <code>013734</code>. Exact source paths and SHA-256 hashes are in <code>gold.json</code>.</li><li>Manually selected main figure crops and manually transcribed target values were frozen before the new OCR run. During visual QA, one target-box position (16.2) was corrected; all 111 expected values and all 20 inference images remained unchanged. Both the initial annotation and the correction log are retained in <code>gold.initial.json</code> and <code>annotation-qa.json</code>. Bangla prose, duplicate solution figures, meter ranges, symbol identities, unknown values, and prose-only battery specifications were excluded.</li><li>Each crop was submitted sequentially to the already-warmed local API with domain <code>circuit</code>, style <code>printed</code>, language <code>en</code>, and the external label reader off. The application's preprocessing, detector-conditioned regions, both OCR workers, and deadlines remained active.</li><li>Gold boxes were mapped through the same recorded preprocessing transforms and selected region. All {len(cases)} returned OCR source images were pixel-identical to the expected transformed crop. {s['preprocessing_lost_targets']} targets lost more than half their box before OCR.</li><li>Recognition scoring accepts the correct numeric/unit token inside a longer OCR string. Parser scoring uses the exact installed <code>parse()</code> and <code>fuse()</code> functions. Spatial matching requires intersection / smaller box area ≥ 0.35; one-to-one matching prevents duplicate credit. Missing units are not inferred for this score.</li><li>CPU: AMD Ryzen 5 PRO 5675U, 6 cores / 12 logical processors. Installed usable RAM approximately 7.3 GB; about 0.5 GB was free at the start. Configured OCR inference threads: 2. Both OCR engines use CPU. No duplicate model processes were loaded by the test harness.</li><li>Live startup warmup reported {env['server_health'].get('warmup_seconds')} seconds; startup is excluded from per-engine timings. Local OCR allowance is 35 seconds and total analysis allowance is 60 seconds. EasyOCR was limited or timed out on {limit}/{len(cases)} images. Its results describe this bounded production configuration, not an unlimited run.</li><li>One warm paired run per image. Sizes and difficulty vary; no population-wide failure rate, repeated-run timing distribution, or universal speedup is established. Some examples already exist in the application's detector dataset. This is a practical sample, not an independent held-out benchmark.</li><li>English-only EasyOCR, a newly trained bilingual model, PaddleOCR-VL, handwriting, full Bangla text accuracy, and end-to-end RapidOCR-only simulation accuracy were not tested.</li></ul>
    <h2>Inspect all readings</h2><p class="muted">Expand any figure to inspect the gold targets, overlapping raw readings, model confidence, and parser outcome.</p>{''.join(details)}
    <footer class="muted">Source revision: <code>{E(env['git_commit'])}</code><br>Evidence: <a href="scores.json">scores.json</a> · <a href="gold.json">gold.json</a> · <a href="environment.json">environment.json</a> · <a href="benchmark.log">benchmark.log</a><br>Reproduce using <code>prepare.py</code>, <code>run_benchmark.py</code>, <code>score.py</code>, and <code>build_report.py</code> in this folder. Production source and configuration were unchanged.</footer></main></body></html>''']
    (OUT/'report.html').write_text(''.join(blocks),encoding='utf8')
    timing=dict(rapid_median=statistics.median(rapid),easy_median=statistics.median(easy),rapid_mean=statistics.mean(rapid),easy_mean=statistics.mean(easy),rapid_total=sum(rapid),easy_total=sum(easy),easy_limited_images=limit,rapid_min=min(rapid),rapid_max=max(rapid),easy_min=min(easy),easy_max=max(easy))
    (OUT/'timing-summary.json').write_text(json.dumps(timing,indent=2),encoding='utf8')
    print(json.dumps(timing,indent=2))
    print('Created report.html')

if __name__=='__main__':
    main()
