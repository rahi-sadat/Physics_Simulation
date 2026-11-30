"""Verify the activated server, complete OCR phase, and selected workers."""
from pathlib import Path
import json
import time
import requests

OUT=Path(__file__).resolve().parent;OLD=OUT.parent/'ocr-comparison-2026-11-29'
BASE='http://127.0.0.1:8000'

def request(method,path,**kw):
    r=requests.request(method,BASE+path,timeout=15,**kw);r.raise_for_status();return r.json()

def main():
    for _ in range(100):
        try:
            health=request('GET','/api/health')
            if health.get('ocr')=='ready':break
        except requests.ConnectionError:
            pass
        time.sleep(.5)
    assert health['ocr']=='ready' and health['ocr_engines']=={'rapidocr':'ready'},health
    results=[]
    for cid in ('02','05','16','11'):
        started=time.perf_counter()
        job=request('POST','/api/analyze/start',files={'image':(cid+'.png',(OLD/'inputs'/f'{cid}.png').read_bytes(),'image/png')},data={'domain':'circuit','style':'printed'})['job_id']
        while True:
            state=request('GET',f'/api/analyze/{job}?include_image=false')
            if state.get('result') is not None or state.get('error'):break
            assert time.perf_counter()-started<100
            time.sleep(.3)
        assert not state.get('error'),state.get('error')
        r=state['result'];d=r.get('diagnostics',{})
        assert [s['stage'] for s in d.get('stages',[])]==['rapidocr'],d.get('stages')
        assert not d.get('engine_timeouts'),d
        if cid=='02':
            sources=[c for c in r['netlist']['components'] if c['type']=='dc_source']
            assert any(c['value']['number']==24 and c['value']['status']=='given' for c in sources),sources
        row={'id':cid,'wall_seconds':time.perf_counter()-started,'stage_timings':state.get('stage_timings'),'timings':r['timings'],'ocr_seconds':d.get('ocr_seconds'),'engine_stages':d.get('stages'),'components':r['netlist']['components'],'texts':d.get('texts'),'engine_readings':d.get('engine_readings')}
        results.append(row)
        (OUT/'live-verification.json').write_text(json.dumps({'health_before':health,'cases':results},ensure_ascii=False,indent=2),encoding='utf8')
        print(cid,'OCR',round(row['ocr_seconds'],3),'engine',d['stages'],'total',round(row['wall_seconds'],3),flush=True)
        request('DELETE',f'/api/analyze/{job}')
    after=request('GET','/api/health')
    assert after['ocr_engines']=={'rapidocr':'ready'},after
    (OUT/'live-verification.json').write_text(json.dumps({'health_before':health,'health_after':after,'cases':results},ensure_ascii=False,indent=2),encoding='utf8')
    print('LIVE VERIFICATION PASSED',flush=True)

if __name__=='__main__':main()
