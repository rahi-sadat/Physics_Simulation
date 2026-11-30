"""Score spatial value/unit candidate coverage and replay existing OCR fusion."""
import os
os.environ['OPENBLAS_NUM_THREADS']='1'
os.environ['OMP_NUM_THREADS']='1'
os.environ['MKL_NUM_THREADS']='1'
from pathlib import Path
import copy
import json
import math
import re
import sys
import unicodedata

import cv2
import numpy as np
from scipy.optimize import linear_sum_assignment

OUT=Path(__file__).resolve().parent
sys.path.insert(0,str(OUT.parents[1]))
from backend.core.ocr_hybrid.normalize import parse, normalize, NUMBER, UNIT
from backend.core.ocr_hybrid.router import fuse

def area(b):
    return max(0,b[2]-b[0])*max(0,b[3]-b[1])

def intersection(a,b):
    return max(0,min(a[2],b[2])-max(a[0],b[0]))*max(0,min(a[3],b[3])-max(a[1],b[1]))

def overlap(g,b):
    inter=intersection(g,b)
    # Target zones contain the value/unit; OCR can also include the printed name.
    if inter/max(1,min(area(g),area(b))) < .35:
        return 0.
    return inter/max(1,area(g)+area(b)-inter)

def equal_value(g,item,mode='strict'):
    text=item.get('text','')
    values=[parse(text)]
    if mode=='recognition':
        # OCR may read a correct numeric token inside an unparseable whole label.
        # Do not mistake that parser rejection for a visual recognition failure.
        for m in re.finditer(r'(?<![\d.])('+NUMBER+r')\s*[pnuµμmkKMG]?\s*'+UNIT,normalize(text)):
            values.append(parse(m[0]))
    return any(v and v['unit']==g['parsed']['unit'] and v['number'] is not None and math.isclose(v['number'],g['parsed']['number'],rel_tol=1e-6,abs_tol=1e-12) for v in values)

def eligible(item,floor):
    return item.get('confidence',0)>=floor and not (floor and item.get('ocr_conflict',False))

def match(targets,items,floor=.65,mode='strict'):
    matrix=np.zeros((len(targets),len(items)))
    for i,g in enumerate(targets):
        for j,t in enumerate(items):
            o=overlap(g['bbox'],t['bbox'])
            if o and eligible(t,floor) and equal_value(g,t,mode):
                matrix[i,j]=10+o
    matched={}
    if matrix.size:
        ri,ci=linear_sum_assignment(-matrix)
        matched={int(r):items[c] for r,c in zip(ri,ci) if matrix[r,c]>0}
    return matched

def nearest(g,items):
    candidates=[]
    seen=set()
    for t in sorted(items,key=lambda t:overlap(g['bbox'],t['bbox']),reverse=True):
        if not overlap(g['bbox'],t['bbox']):
            continue
        key=(t['text'],round(t.get('confidence',0),5))
        if key in seen:
            continue
        seen.add(key)
        candidates.append({k:t.get(k) for k in ('text','confidence','engine','ocr_conflict','bbox')})
    return candidates[:5]

def mapped(case,pre):
    matrix=np.asarray(pre['matrix'],float)
    x,y,r,b=pre['region']
    targets=copy.deepcopy(case['targets'])
    for t in targets:
        a,c,d,e=t['bbox']
        points=np.array([[[a,c],[d,c],[d,e],[a,e]]],dtype=np.float64)
        points=cv2.perspectiveTransform(points,matrix)[0]
        xs,ys=points[:,0]-x,points[:,1]-y
        t['bbox']=[float(xs.min()),float(ys.min()),float(xs.max()),float(ys.max())]
        t['parsed']=parse(t['text'])
        assert t['parsed'] and t['parsed']['unit'] and t['parsed']['number'] is not None,t
        t['visible_fraction']=intersection(t['bbox'],[0,0,r-x,b-y])/max(1,area(t['bbox']))
    return targets

def score_case(case,record):
    pre=record['preprocessing']
    if pre['pixel_identical_to_live_source'] is not True:
        raise RuntimeError(f"Unverified image alignment for {case['id']}")
    targets=mapped(case,pre)
    diag=record['result'].get('diagnostics',{})
    raw=diag.get('engine_readings',[])
    rapid=[t for t in raw if t.get('engine')=='rapidocr']
    easy=[t for t in raw if t.get('engine')=='easyocr-bn']
    streams={'rapid_raw':rapid,'easy_raw':easy,'rapid_recognition':rapid,'easy_recognition':easy,'hybrid_recognition':raw,'rapid':fuse(rapid),'easy':fuse(easy),'hybrid':fuse(raw)}
    matches={name:match(targets,items,0. if name.endswith('_raw') else .65,'recognition' if name.endswith(('_raw','_recognition')) else 'strict') for name,items in streams.items()}
    labels=[]
    for i,g in enumerate(targets):
        g['correct']={k:i in v for k,v in matches.items()}
        g['matching_reading']={k:{f:v[i].get(f) for f in ('text','confidence','engine','bbox','ocr_conflict')} for k,v in matches.items() if i in v}
        g['rapid_nearby']=nearest(g,rapid)
        g['easy_nearby']=nearest(g,easy)
        g['hybrid_nearby']=nearest(g,streams['hybrid'])
        g['easy_potential_rescue']=not g['correct']['rapid'] and g['correct']['easy']
        g['easy_visual_rescue']=not g['correct']['rapid_recognition'] and g['correct']['hybrid_recognition']
        g['hybrid_rescue']=not g['correct']['rapid'] and g['correct']['hybrid']
        g['hybrid_loss']=g['correct']['rapid'] and not g['correct']['hybrid']
        labels.append(g)
    stages=diag.get('stages',[])
    timings={s['stage']:s.get('seconds') for s in stages}
    return dict(id=case['id'],file=case['file'],group=case['group'],labels=labels,counts={name:len(m) for name,m in matches.items()},easy_potential_rescues=sum(t['easy_potential_rescue'] for t in labels),easy_visual_rescues=sum(t['easy_visual_rescue'] for t in labels),hybrid_rescues=sum(t['hybrid_rescue'] for t in labels),hybrid_losses=sum(t['hybrid_loss'] for t in labels),timings=timings,engine_stages=stages,request_wall_seconds=record['request_wall_seconds'],pipeline_timings=record['result'].get('timings'),pipeline_provenance=record['result'].get('provenance'),preprocessing=pre,fully_read_rapid=len(matches['rapid'])==len(targets),fully_read_hybrid=len(matches['hybrid'])==len(targets),fully_recognized_rapid=len(matches['rapid_recognition'])==len(targets),fully_recognized_hybrid=len(matches['hybrid_recognition'])==len(targets))

def main():
    gold=json.loads((OUT/'gold.json').read_text(encoding='utf8'))
    scored=[]
    for c in gold['cases']:
        path=OUT/'raw'/f"{c['id']}.json"
        if path.exists():
            scored.append(score_case(c,json.loads(path.read_text(encoding='utf8'))))
    summary=dict(images=len(scored),labels=sum(len(c['labels']) for c in scored),counts={name:sum(c['counts'][name] for c in scored) for name in ('rapid_raw','easy_raw','rapid_recognition','easy_recognition','hybrid_recognition','rapid','easy','hybrid')},easy_potential_rescues=sum(c['easy_potential_rescues'] for c in scored),easy_visual_rescues=sum(c['easy_visual_rescues'] for c in scored),hybrid_rescues=sum(c['hybrid_rescues'] for c in scored),hybrid_losses=sum(c['hybrid_losses'] for c in scored),fully_read_rapid=sum(c['fully_read_rapid'] for c in scored),fully_read_hybrid=sum(c['fully_read_hybrid'] for c in scored),fully_recognized_rapid=sum(c['fully_recognized_rapid'] for c in scored),fully_recognized_hybrid=sum(c['fully_recognized_hybrid'] for c in scored),preprocessing_lost_targets=sum(t['visible_fraction']<.5 for c in scored for t in c['labels']))
    data=dict(summary=summary,method=dict(metric='Spatial one-to-one coverage of visually transcribed numeric values AND explicit units; names not scored. Recognition allows a correct token within a longer string; parser-ready additionally requires complete-label parse and no conflict.',usable_confidence_floor=.65,spatial_rule='Intersection / smaller box area >= 0.35; one-to-one maximum correct-candidate matching.',raw='Raw candidate upper bound ignores confidence. Raw correct strings need not be accepted by the application.',ablation='Rapid-only and hybrid replay existing fuse() over engine_readings from the SAME live run. No second model inference or standalone Rapid-only full-pipeline latency measurement.',exclusions='Bangla prose, solution duplicates, symbol identities, unknown X, meter range 0-5A, implicit or inferred battery values. No topology/solver accuracy score.'),cases=scored)
    (OUT/'scores.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps(summary,indent=2))
    for c in scored:
        print(c['id'],c['counts'],'rescue',c['hybrid_rescues'],'loss',c['hybrid_losses'])

if __name__=='__main__':
    main()
