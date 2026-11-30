"""Use the already-warmed live application; never load duplicate OCR models."""
import base64
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

import cv2
import numpy as np
import requests

OUT=Path(__file__).resolve().parent
ROOT=OUT.parents[1]
sys.path.insert(0,str(ROOT))
from backend.core.preprocess import preprocess
from backend.core.config import load_config

BASE='http://127.0.0.1:8000'

def request(method,path,**kwargs):
    for attempt in range(30):
        response=requests.request(method,BASE+path,timeout=20,**kwargs)
        if response.status_code==429:
            time.sleep(2)
            continue
        response.raise_for_status()
        return response.json()
    raise RuntimeError('Server remained busy')

def prepared(image):
    transformations=[]
    original=cv2.warpPerspective
    def capture(image,matrix,size,*args,**kwargs):
        transformations.append(matrix.tolist())
        return original(image,matrix,size,*args,**kwargs)
    cv2.warpPerspective=capture
    try:
        result,warnings,style=preprocess(image,style='printed')
    finally:
        cv2.warpPerspective=original
    matrix=np.eye(3)
    for m in transformations:
        matrix=np.asarray(m)@matrix
    return result,matrix,warnings,style

def main():
    cases=json.loads((OUT/'gold.json').read_text(encoding='utf-8'))['cases']
    (OUT/'raw').mkdir(exist_ok=True)
    (OUT/'processed').mkdir(exist_ok=True)
    environment=dict(server_health=request('GET','/api/health'),configuration=load_config(),git_commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),started_local=time.strftime('%Y-%m-%d %H:%M:%S'),method='20 sequential live hybrid API jobs, warmed existing server; Rapid-only is a frozen-reading ablation, no production configuration changes.')
    (OUT/'environment.json').write_text(json.dumps(environment,indent=2),encoding='utf-8')
    for case in cases:
        dest=OUT/'raw'/f"{case['id']}.json"
        if dest.exists():
            print('RESUME',case['id'],flush=True)
            continue
        print('START',case['id'],case['file'],flush=True)
        image=cv2.imread(str(OUT/case['input_file']))
        pred,matrix,pwarnings,pstyle=prepared(image)
        t=time.perf_counter()
        started=request('POST','/api/analyze/start',files={'image':(case['file']+'.png',(OUT/case['input_file']).read_bytes(),'image/png')},data={'domain':'circuit','style':'printed','lang':'en','use_label_reader':'false'})
        job=started['job_id']
        while True:
            state=request('GET',f'/api/analyze/{job}?include_image=false')
            if state.get('result') is not None or state.get('error'):
                break
            if time.perf_counter()-t>150:
                request('DELETE',f'/api/analyze/{job}')
                raise TimeoutError(f"Case {case['id']} exceeded watchdog")
            time.sleep(.7)
        result=state.get('result') or {}
        image_url=result.pop('source_image','')
        region=(result.get('netlist') or {}).get('meta',{}).get('region',[0,0,pred.shape[1],pred.shape[0]])
        if not region:
            region=[0,0,pred.shape[1],pred.shape[0]]
        x,y,r,b=map(int,region)
        verification=None
        if image_url:
            data=base64.b64decode(image_url.split(',',1)[1]);(OUT/'processed'/f"{case['id']}.png").write_bytes(data)
            actual=cv2.imdecode(np.frombuffer(data,np.uint8),cv2.IMREAD_COLOR)
            expected=pred[y:b,x:r]
            verification=bool(actual.shape==expected.shape and np.array_equal(actual,expected))
        record=dict(case_id=case['id'],job_id=job,request_wall_seconds=time.perf_counter()-t,error=state.get('error'),stage_timings=state.get('stage_timings'),preprocessing=dict(matrix=matrix.tolist(),warnings=pwarnings,style=pstyle,shape=list(pred.shape),region=region,pixel_identical_to_live_source=verification),result=result)
        # Prevent any redundant embedded images in stored evidence.
        def strip(value):
            if isinstance(value,dict):
                return {k:strip(v) for k,v in value.items() if k!='source_image'}
            if isinstance(value,list):
                return [strip(v) for v in value]
            return value
        dest.write_text(json.dumps(strip(record),ensure_ascii=False,indent=2),encoding='utf-8')
        diag=result.get('diagnostics',{})
        print('DONE',case['id'],round(record['request_wall_seconds'],2),'s',diag.get('stages'), 'aligned=',verification,'region=',region,flush=True)
        request('DELETE',f'/api/analyze/{job}')
    print('BENCHMARK COMPLETE',flush=True)

if __name__=='__main__':
    main()
