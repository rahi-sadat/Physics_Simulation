import copy
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend.core.preprocess import decode
from backend.page.figures import find_figures
from backend.domains.mechanics.engine import analyze_mechanics_page
import cv2

OUT = Path(__file__).resolve().parent
SOURCE = Path(r'C:\Users\saher\Downloads\mecha_images\mecha_images\1 (41).png')
raw = SOURCE.read_bytes()
image = decode(raw)
cv2.imwrite(str(OUT / '01_decoded.png'), image)
started = time.perf_counter()
figures = find_figures(image)
(OUT / 'figures.json').write_text(json.dumps(figures, indent=2), encoding='utf-8')
print('FIGURES ' + json.dumps([{k: f[k] for k in ['id','bbox','domain','scores','objects']} for f in figures]), flush=True)
mechanics = [f for f in figures if f['domain'] == 'mechanics']
if mechanics:
    figure = max(mechanics, key=lambda f: (f['bbox'][2]-f['bbox'][0])*(f['bbox'][3]-f['bbox'][1]))
    x0,y0,x1,y1 = figure['bbox']
else:
    figure = {'id': 'manual_review_region', 'bbox': [300,440,1160,890], 'domain':'mechanics'}
    x0,y0,x1,y1 = figure['bbox']
crop = image[y0:y1, x0:x1].copy()
cv2.imwrite(str(OUT / '02_figure.png'), crop)
seen = set()
def progress(stage, partial=None):
    if stage not in seen:
        print('STAGE ' + stage, flush=True)
        seen.add(stage)
    if partial:
        (OUT / ('stage_' + stage + '.json')).write_text(json.dumps(copy.deepcopy(partial), indent=2), encoding='utf-8')
result = analyze_mechanics_page(crop, options={'lang':'en','always_simulate':True}, progress=progress)
(OUT / 'analysis.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
(OUT / 'scene.json').write_text(json.dumps(result['scene'], indent=2), encoding='utf-8')
meta = {'source':str(SOURCE), 'sha256':hashlib.sha256(raw).hexdigest(), 'decoded_size':[image.shape[1],image.shape[0]], 'figure':figure, 'elapsed_s':time.perf_counter()-started}
(OUT / 'trace_meta.json').write_text(json.dumps(meta, indent=2), encoding='utf-8')
summary = {k: result[k] for k in ['provenance','reason','warnings','timings','readiness']}
summary['scene'] = {k: result['scene'][k] for k in ['archetype','frame','bodies','surfaces','constants','params','bindings']}
summary['diagnostics'] = {k: result['diagnostics'].get(k) for k in ['recognition','detections','texts','measurements','assignments','interpretation','completion']}
(OUT / 'summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
print('FINISHED ' + json.dumps({'archetype':result['scene']['archetype'], 'provenance':result['provenance'], 'warnings':result['warnings'], 'timings':result['timings']}), flush=True)
