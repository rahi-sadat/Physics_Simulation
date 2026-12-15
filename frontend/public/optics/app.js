// SPDX-License-Identifier: AGPL-3.0-only
import {solveScene} from './solve.js';

const $ = id => document.getElementById(id);
const canvas = $('canvas'), ctx = canvas.getContext('2d');
const viewport = $('viewport');
const refraction = kind => ['interface','slab','prism_body'].includes(kind);
let photo, editable = [], initial = [], scene, index = 0, job, upload = 0;
let placing, drag, frame;
let fields = {};
const current = () => editable[index];

async function json(url, options) {
  const response = await fetch(url, options);
  const data = await response.json();
  if (!response.ok) throw Error(data.detail || response.statusText);
  return data;
}
const status = message => { $('status').textContent = message; };
json('/api/optics/health').then(data => {
  $('model').textContent = data.checkpoint_present ? 'Local checkpoint available' : 'Checkpoint missing';
}).catch(() => { $('model').textContent = 'Local backend unavailable'; });

$('file').addEventListener('change', async () => {
  const file = $('file').files[0];
  if (!file) return;
  $('file').value = '';
  const id = ++upload;
  if (job) await cancel();
  if (id !== upload) return;
  scene = null; editable = []; initial = []; placing = null; drag = null; index = 0;
  $('evidence').textContent = '';
  $('empty').hidden = true;
  $('canvas').hidden = true;
  controls();
  const url = URL.createObjectURL(file);
  try {
    status('Reading image…');
    const bitmap = new Image();
    bitmap.src = url;
    await bitmap.decode();
    if (id !== upload) return;
    photo = bitmap;
    canvas.width = photo.naturalWidth;
    canvas.height = photo.naturalHeight;
    canvas.hidden = false;
    resize();
    const form = new FormData();
    form.append('image', file);
    $('progress').hidden = false;
    $('progress').value = 0;
    const result = await json('/api/optics/analyze?bengali=' + $('bengali').checked, {method:'POST',body:form});
    if (id !== upload) {
      await fetch('/api/optics/jobs/'+result.job_id+'/cancel', {method:'POST'});
      return;
    }
    job = result.job_id;
    $('cancel').hidden = false;
    while (id === upload) {
      const state = await json('/api/optics/jobs/' + job);
      if (id !== upload) break;
      $('progress').value = state.percent;
      status(({received:'Reading diagram',detect:'Detecting optical elements',ocr:'Reading labels',
        geometry:'Finding optical geometry',associate:'Matching labels',scene:'Building simulation'})[state.stage] || 'Preparing analysis…');
      if (state.error) throw Error(state.error.code.replaceAll('_',' '));
      if (state.result) {
        scene = state.result.scene;
        editable = scene.elements.map(e => ({...e,n2:e.n2 ?? e.refractive_index?.value ?? null}));
        if (!editable.length) editable.push({kind:'',slope:0});
        initial = structuredClone(editable);
        $('evidence').textContent = JSON.stringify({...state.result, timings:state.stage_timings},null,2);
        status(scene.elements.length ? 'Analysis complete. Drag the colored handles to edit.'
          : 'No optical element detected. Choose a family and place it on the diagram.');
        if (state.result.warnings.length) status(status.textContent + ' See analysis evidence for warnings.');
        controls();
        break;
      }
      await new Promise(resolve => setTimeout(resolve,250));
    }
  } catch (error) {
    if (id === upload) {
      status(error.message);
      if (photo && !canvas.hidden) {
        scene = {width:canvas.width,height:canvas.height};
        editable = [{kind:'',slope:0}];
        initial = structuredClone(editable);
        controls();
      }
    }
  } finally {
    URL.revokeObjectURL(url);
    if (id === upload) {
      job = null;
      $('progress').hidden = true;
      $('cancel').hidden = true;
    }
  }
});

async function cancel() {
  const active = job;
  job = null;
  if (active) await fetch('/api/optics/jobs/' + active + '/cancel', {method:'POST'}).catch(() => {});
}
$('cancel').onclick = async () => {
  const id = ++upload;
  await cancel();
  if (id !== upload) return;
  $('cancel').hidden = $('progress').hidden = true;
  status('Analysis cancelled. You can place the optical elements yourself.');
  scene = {width:canvas.width,height:canvas.height};
  editable = [{kind:'',slope:0}];
  initial = structuredClone(editable);
  controls();
};

$('reset').onclick = () => {
  editable = structuredClone(initial);
  placing = null;
  controls();
};
$('element').onchange = () => { index = Number($('element').value); placing = null; controls(); };
$('kind').onchange = () => { current().kind = $('kind').value; placing = null; controls(); };
function controls() {
  const e = current();
  $('reset').disabled = !e;
  $('kind').disabled = !e;
  $('element').disabled = editable.length < 2;
  $('element').replaceChildren(...editable.map((item,i) => new Option(
    item.kind ? item.kind.replaceAll('_',' ') : 'Manual placement', i, false, i === index)));
  $('kind').value = e?.kind || '';
  const container = $('inputs');
  container.replaceChildren();
  fields = {};
  $('instruction').textContent = '';
  function number(key, title, get, set, positive = true) {
    const label = document.createElement('label');
    label.textContent = title;
    const input = document.createElement('input');
    input.type = 'number'; input.step = 'any';
    if (positive) input.min = '0.01';
    input.value = get() ?? '';
    input.oninput = () => {
      const v = input.valueAsNumber;
      set(Number.isFinite(v) && input.validity.valid ? v : null);
      render();
    };
    fields[key] = {input,get};
    label.append(input); container.append(label);
  }
  function place(key, title) {
    const button = document.createElement('button');
    button.textContent = title;
    button.onclick = () => {
      placing = {key, points:[]};
      $('instruction').textContent = key === 'vertices' ? 'Click the three prism vertices.' : 'Click the position on the diagram.';
    };
    container.append(button);
  }
  if (e?.kind && refraction(e.kind)) {
    number('n1', 'Incident medium index (air = 1)', () => e.n1 ?? 1, v => {e.n1=v;});
    number('n2', 'Second medium index', () => e.n2, v => {e.n2=v;});
    if (e.kind === 'slab') number('thickness', 'Slab thickness (px)', () => e.thickness, v => {e.thickness=v;});
    if (e.kind === 'prism_body') place('vertices','Place prism vertices');
    place('rayOrigin','Place ray source');
    place('rayTarget', e.kind === 'prism_body' ? 'Aim ray' : 'Place incidence point');
  } else if (e?.kind) {
    place('center','Place optical center');
    place('object_arrow','Place object tip');
    if (e.kind !== 'plane_mirror') {
      number('focal','Focal length magnitude (px)', () => rounded(e.focal), v => {e.focal=v; e.provenance ??= {}; e.provenance.focal='Manual';});
      place('focus','Mark focus on diagram');
    }
    number('distance','Object distance (px)', () => e.object_arrow && rounded(Math.abs(e.object_arrow.x-e.x)*Math.hypot(1,e.slope)), v => {
      if (v && e.object_arrow && Number.isFinite(e.x)) {
        const side = e.object_arrow.x < e.x ? -1 : 1;
        e.object_arrow.x = e.x + side*v/Math.hypot(1,e.slope);
      }
    });
    fields.distance.input.disabled = !e.object_arrow;
    number('height','Object height (px)', () => e.object_arrow && rounded(-e.object_arrow.height), v => {
      if (v !== null && e.object_arrow) e.object_arrow.height = -v;
    }, false);
    fields.height.input.disabled = !e.object_arrow;
  }
  render();
}

const rounded = value => Number.isFinite(value) ? Number(value.toFixed(2)) : null;
const axisAt = (e,x) => e.y + e.slope*(x-e.x);
const objectTip = e => ({x:e.object_arrow.x, y:axisAt(e,e.object_arrow.x)+e.object_arrow.height});
function handles(e) {
  if (!e?.kind) return [];
  if (refraction(e.kind)) return ['rayOrigin','rayTarget'].filter(key => e[key]).map(key => [key,e[key]]);
  const points = Number.isFinite(e.x) ? [['center',{x:e.x,y:e.y}]] : [];
  if (e.object_arrow) points.push(['object_arrow',objectTip(e)]);
  return points;
}
function resize() {
  if (!photo) return;
  const base = Math.min(viewport.clientWidth / canvas.width, viewport.clientHeight / canvas.height);
  const zoom = Number($('zoom').value);
  canvas.style.width = canvas.width*base*zoom+'px';
  canvas.style.height = canvas.height*base*zoom+'px';
  $('sheet').style.width = Math.max(viewport.clientWidth,canvas.width*base*zoom)+'px';
  render();
}
new ResizeObserver(resize).observe(viewport);
$('zoom').oninput = resize;
$('opacity').oninput = render;

function point(event) {
  const rect = canvas.getBoundingClientRect();
  return {x: Math.max(0,Math.min(canvas.width,(event.clientX-rect.left)*canvas.width/rect.width)),
    y:Math.max(0,Math.min(canvas.height,(event.clientY-rect.top)*canvas.height/rect.height))};
}
function move(e,key,p) {
  if (key === 'center') Object.assign(e,{x:p.x,y:p.y});
  else if (key === 'object_arrow') {
    if (!Number.isFinite(e.x)) return false;
    e.object_arrow = {x:p.x,height:p.y-axisAt(e,p.x)};
  } else if (key === 'focus') {
    if (!Number.isFinite(e.x)) return false;
    e.focal = Math.abs(p.x-e.x)*Math.hypot(1,e.slope);
    e.provenance ??= {};
    e.provenance.focal = 'Manually marked on source image';
  } else e[key] = p;
  return true;
}
canvas.onpointerdown = event => {
  const e = current(), p = point(event);
  if (!e) return;
  if (placing) {
    if (placing.key === 'vertices') {
      placing.points.push(p);
      if (placing.points.length === 3) { e.vertices = placing.points; placing = null; }
    } else if (move(e,placing.key,p)) placing = null;
    else { $('instruction').textContent = 'Place the optical center first.'; placing = null; return; }
    if (!placing) controls();
    render();
    return;
  }
  drag = handles(e).find(([,q]) => Math.hypot(q.x-p.x,q.y-p.y) < 18*canvas.width/canvas.clientWidth)?.[0];
  if (drag) canvas.setPointerCapture(event.pointerId);
};
canvas.onpointermove = event => {
  if (!drag) return;
  move(current(),drag,point(event));
  for (const {input,get} of Object.values(fields)) input.value = get() ?? '';
  render();
};
canvas.onlostpointercapture = () => { drag = null; };

function render() {
  if (!frame) frame = requestAnimationFrame(draw);
}
function draw() {
  frame = null;
  if (!photo) return;
  const w = canvas.width, h = canvas.height, e = current();
  const s = w/Math.max(canvas.clientWidth,1);
  ctx.fillStyle = '#fff'; ctx.fillRect(0,0,w,h);
  ctx.globalAlpha = Number($('opacity').value);
  ctx.drawImage(photo,0,0,w,h);
  ctx.globalAlpha = 1;
  function line(points,color,dashed=false,width=2) {
    if (!points?.length || points.some(p => !p || !Number.isFinite(p.x) || !Number.isFinite(p.y))) return;
    ctx.beginPath(); ctx.moveTo(points[0].x,points[0].y);
    points.slice(1).forEach(p => ctx.lineTo(p.x,p.y));
    ctx.strokeStyle = color; ctx.lineWidth = width*s;
    ctx.setLineDash(dashed ? [5*s,4*s] : []);
    ctx.stroke();
    ctx.setLineDash([]);
  }
  function marker(p,color) {
    ctx.beginPath(); ctx.arc(p.x,p.y,5*s,0,2*Math.PI);
    ctx.fillStyle=color; ctx.fill();
    ctx.strokeStyle='#fff'; ctx.lineWidth=1.5*s; ctx.stroke();
  }
  function arrow([base,tip],color,dashed) {
    const angle = Math.atan2(tip.y-base.y,tip.x-base.x);
    const wing = offset => ({x:tip.x-10*s*Math.cos(angle+offset),y:tip.y-10*s*Math.sin(angle+offset)});
    line([base,tip],color,dashed,3); line([wing(.55),tip,wing(-.55)],color);
  }
  const readouts = [];
  if (e?.kind) {
    const r = solveScene(e,{width:w,height:h});
    if (refraction(e.kind)) {
      if (e.vertices?.length) line([...e.vertices,e.vertices[0]],'#364ae0');
      if (e.rayTarget && e.kind !== 'prism_body') {
        const y = e.rayTarget.y;
        line([{x:0,y},{x:w,y}],'#364ae0');
        if (e.kind === 'slab' && e.thickness > 0 && e.rayOrigin) {
          const exit = y + Math.sign(y-e.rayOrigin.y)*e.thickness;
          line([{x:0,y:exit},{x:w,y:exit}],'#364ae0');
        }
      }
      const captions = {i1Deg:'Incidence',r1Deg:'Refraction',criticalAngleDeg:'Critical angle',
        deviationDeg:'Deviation',emergentDeg:'Emergent angle'};
      for (const [key,title] of Object.entries(captions)) {
        if (Number.isFinite(r?.angles?.[key])) readouts.push([title,rounded(r.angles[key])+'°']);
      }
      if (Number.isFinite(r?.displacement)) readouts.push(['Lateral shift',rounded(r.displacement)+' px']);
      if (r?.tir) readouts.push(['Total internal reflection','Yes']);
      if (r?.hitPrism === false) readouts.push(['Ray','Misses prism']);
    } else if (Number.isFinite(e.x)) {
      line([{x:0,y:axisAt(e,0)},{x:w,y:axisAt(e,w)}],'#6b7685',true,1);
      const half = (e.aperture || h*.35)/2;
      line([{x:e.x+e.slope*half,y:e.y-half},{x:e.x-e.slope*half,y:e.y+half}],'#364ae0',false,3);
      if (e.object_arrow) arrow([{x:e.object_arrow.x,y:axisAt(e,e.object_arrow.x)},objectTip(e)],'#006b55');
      if (r?.image) arrow(r.image,'#7125a2',!r.isReal);
      for (const focus of r?.focus || []) {
        marker(focus.point,'#324258');
        ctx.fillStyle='#26384e'; ctx.font=12*s+'px system-ui';
        ctx.fillText(focus.label,focus.point.x+5*s,focus.point.y+16*s);
      }
      if (r) readouts.push(['Object distance',rounded(r.u)+' px'],['Image distance',Number.isFinite(r.v) ? rounded(r.v)+' px' : '∞'],
        ['Magnification',Number.isFinite(r.magnification) ? rounded(r.magnification)+'×' : '∞'],
        ['Image',r.imageType.replaceAll('_',' ')]);
      if (r && r.isInverted !== null) readouts.push(['Orientation',r.isInverted ? 'Inverted' : 'Upright']);
      if (e.physical_focal) readouts.push(['Printed focal length',e.physical_focal.value+' '+e.physical_focal.unit]);
      if (e.provenance?.focal) readouts.push(['Focal evidence',e.provenance.focal]);
    }
    r?.rays?.forEach(ray => line(ray.points,ray.dashed ? '#a55728' : '#bb4124',ray.dashed));
    r?.normals?.forEach(normal => line([normal.p1,normal.p2],'#59697b',true,1));
    handles(e).forEach(([key,p]) => marker(p,key === 'center' ? '#364ae0' : '#00836a'));
    if (!r) {
      const missing = refraction(e.kind)
        ? [[e.n2 > 0,'second medium index'],
           [e.rayOrigin && e.rayTarget,'incident ray'],
           [e.kind !== 'prism_body' || e.vertices?.length === 3,'prism vertices'],
           [e.kind !== 'slab' || e.thickness > 0,'slab thickness']]
        : [[Number.isFinite(e.x),'optical center'],[e.object_arrow,'object tip'],
           [e.kind === 'plane_mirror' || e.focal > 0,'focal length']];
      const labels = missing.filter(([present]) => !present).map(([,label]) => label);
      readouts.unshift(['Simulation', labels.length ? 'Add ' + labels.join(', ') : 'Adjust the geometry']);
    }
  }
  $('results').replaceChildren(...readouts.flatMap(([name,value]) => {
    const dt = document.createElement('dt'), dd = document.createElement('dd');
    dt.textContent = name; dd.textContent = value;
    return [dt,dd];
  }));
}


