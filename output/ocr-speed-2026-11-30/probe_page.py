"""Compare batched page inference against the frozen 20-image OCR benchmark."""
import os
os.environ['OPENBLAS_NUM_THREADS']='1'
os.environ['OMP_NUM_THREADS']='1'
os.environ['MKL_NUM_THREADS']='1'
from pathlib import Path
import importlib.util
import json
import statistics
import sys
import time

import cv2

OUT=Path(__file__).resolve().parent
ROOT=OUT.parents[1]
OLD=ROOT/'output/ocr-comparison-2026-11-29'
sys.path.insert(0,str(ROOT))
from backend.core.config import load_config
from backend.core.ocr_hybrid.rapidocr_adapter import RapidOCRAdapter,output_rows
from backend.core.ocr_hybrid.normalize import record
from backend.core.ocr_hybrid.router import fuse

spec=importlib.util.spec_from_file_location('frozen_scoring',OLD/'score.py')
scoring=importlib.util.module_from_spec(spec);spec.loader.exec_module(scoring)

def main():
    adapter=RapidOCRAdapter(load_config()['ocr']['rapidocr'])
    started=time.perf_counter();engine=adapter.get_engine()
    sample=cv2.imread(str(OLD/'processed/01.png'))
    engine(sample,use_det=True,use_cls=True,use_rec=True)
    print('LOAD_AND_WARM',round(time.perf_counter()-started,3),flush=True)
    cases=json.loads((OLD/'gold.json').read_text(encoding='utf8'))['cases']
    result={}
    for side in (1024,1450):
        rows=[]
        for case in cases:
            image=cv2.imread(str(OLD/'processed'/f"{case['id']}.png"))
            h,w=image.shape[:2];factor=min(2.,side/max(h,w))
            started=time.perf_counter()
            scaled=cv2.resize(image,None,fx=factor,fy=factor,interpolation=cv2.INTER_LINEAR)
            output=engine(scaled,use_det=True,use_cls=True,use_rec=True)
            records=[]
            for polygon,text,confidence in output_rows(output):
                points=[[float(x)*w/scaled.shape[1],float(y)*h/scaled.shape[0]] for x,y in polygon]
                records.append(record(str(text),points,float(confidence),'rapidocr',orientation_method='quadrilateral_rectification'))
            elapsed=time.perf_counter()-started
            old=json.loads((OLD/'raw'/f"{case['id']}.json").read_text(encoding='utf8'))
            targets=scoring.mapped(case,old['preprocessing'])
            visual=len(scoring.match(targets,records,.65,'recognition'))
            ready=len(scoring.match(targets,fuse(records)))
            row=dict(id=case['id'],seconds=elapsed,readings=records,visual=visual,ready=ready,targets=len(targets))
            rows.append(row)
            print(side,case['id'],round(elapsed,3),visual,ready,flush=True)
        result[str(side)]={'cases':rows,'summary':{'median':statistics.median(r['seconds'] for r in rows),'max':max(r['seconds'] for r in rows),'within_2_seconds':sum(r['seconds']<=2 for r in rows),'visual':sum(r['visual'] for r in rows),'ready':sum(r['ready'] for r in rows)}}
        (OUT/'page-probe.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
        print('SUMMARY',side,json.dumps(result[str(side)]['summary']),flush=True)

if __name__=='__main__':main()
