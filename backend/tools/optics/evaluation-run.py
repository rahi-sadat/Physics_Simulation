# SPDX-License-Identifier: AGPL-3.0-only
import json,os,time,urllib.request,uuid
from pathlib import Path
base=os.getenv('OPTICS_EVAL_URL','http://127.0.0.1:8765/api/optics')
ds=Path(os.getenv('OPTICS_DATASET_ROOT', 'data/optics_mixed_v1/data')) / 'images' / 'test'
files=[Path(os.getenv('OPTICS_IMAGES', 'optics_images'))/name for name in ('5.png','6.png','7.png','8.png','Screenshot 2026-11-13 002320.png','Screenshot 2026-11-13 003948.png','Screenshot 2026-11-13 004106.png')]
files.extend(next(ds.glob('*'+kind+'*')) for kind in ('thin_lens','spherical_mirror','prism','interface'))
out=Path('evaluation')
out.mkdir(exist_ok=True)
for file in files:
 boundary=uuid.uuid4().hex
 prefix=f'--{boundary}\r\nContent-Disposition: form-data; name="image"; filename="source.png"\r\nContent-Type: image/png\r\n\r\n'.encode()
 req=urllib.request.Request(base+'/analyze',data=prefix+file.read_bytes()+f'\r\n--{boundary}--\r\n'.encode(),headers={'Content-Type':'multipart/form-data; boundary='+boundary})
 job=json.load(urllib.request.urlopen(req))['job_id']
 while True:
  state=json.load(urllib.request.urlopen(base+'/jobs/'+job))
  if state['result'] or state['error']: break
  time.sleep(.2)
 (out/(file.stem+'.json')).write_text(json.dumps(state,ensure_ascii=False,indent=2),encoding='utf-8')
 r=state['result'] or {}
 print(file.name,state['elapsed_seconds'],[(e['kind'],e.get('focal'),bool(e.get('object_arrow'))) for e in r.get('scene',{}).get('elements',[])],[(x['text'],x.get('role')) for x in r.get('readings',[])],r.get('warnings'),state['error'],flush=True)

