"""Measure the native-tile batched reader on the frozen evaluation images."""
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
from types import SimpleNamespace
import cv2

OUT=Path(__file__).resolve().parent;ROOT=OUT.parents[1];OLD=ROOT/'output/ocr-comparison-2026-11-29'
sys.path.insert(0,str(ROOT))
from backend.core.config import load_config
from backend.core.ocr_hybrid.rapidocr_adapter import RapidOCRAdapter
from backend.core.ocr_hybrid.router import Run,fuse
spec=importlib.util.spec_from_file_location('frozen_scoring',OLD/'score.py')
scoring=importlib.util.module_from_spec(spec);spec.loader.exec_module(scoring)

def main():
    adapter=RapidOCRAdapter({**load_config()['ocr']['rapidocr'],'mode':'batched'})
    started=time.perf_counter();adapter.warmup();print('WARMUP',round(time.perf_counter()-started,3),flush=True)
    cases=json.loads((OLD/'gold.json').read_text(encoding='utf8'))['cases'];result=[]
    for case in cases:
        old=json.loads((OLD/'raw'/f"{case['id']}.json").read_text(encoding='utf8'))
        image=cv2.imread(str(OLD/'processed'/f"{case['id']}.png"))
        cs=[SimpleNamespace(bbox=c['bbox']) for c in old['result']['netlist']['components']]
        started=time.perf_counter();readings=adapter.extract(image,Run(time.monotonic()+10,lambda:None,{}),cs);elapsed=time.perf_counter()-started
        targets=scoring.mapped(case,old['preprocessing'])
        visual=len(scoring.match(targets,readings,.65,'recognition'));ready=len(scoring.match(targets,fuse(readings)))
        result.append(dict(id=case['id'],seconds=elapsed,readings=readings,visual=visual,ready=ready,targets=len(targets)))
        print(case['id'],round(elapsed,3),visual,ready,flush=True)
    summary={'median':statistics.median(r['seconds'] for r in result),'max':max(r['seconds'] for r in result),'within_2_seconds':sum(r['seconds']<=2 for r in result),'visual':sum(r['visual'] for r in result),'ready':sum(r['ready'] for r in result)}
    (OUT/'batch-probe.json').write_text(json.dumps({'summary':summary,'cases':result},ensure_ascii=False,indent=2),encoding='utf8')
    print('SUMMARY',json.dumps(summary),flush=True)

if __name__=='__main__':main()
