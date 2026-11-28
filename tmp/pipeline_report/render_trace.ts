import { MechanicsRenderer } from '../../frontend/src/domains/mechanics/renderer';
import { BindingEngine } from '../../frontend/src/domains/mechanics/bindings';
import { archetypes } from '../../frontend/src/domains/mechanics/archetypes';
import { parseScene } from '../../frontend/src/domains/mechanics/validate';
import { sample } from '../../frontend/src/domains/mechanics/sampling';

export async function inspect(data: any) {
  const scene = parseScene(data.scene);
  const engine = new BindingEngine(scene);
  const renderer = await MechanicsRenderer.load(scene, data.source_image);
  const run = engine.trajectory;
  if (!run.supported) throw new Error('Solver unsupported: '+ run.reason);
  const frame0 = renderer.renderFrame0Check(run.states[0]);
  renderer.fitTrajectory(run, {});
  const options = {forces: true, components: false, trail: true, original: false, marker: false, handles: false};
  const snapshot = (t: number) => {
    const canvas = document.createElement('canvas');
    renderer.render(canvas, {}, sample(run, t), run, options);
    return canvas.toDataURL('image/png');
  };
  const images = {frame0: snapshot(0), frame04: snapshot(.4), frame07: snapshot(.7)};
  const base = structuredClone(run.metrics);
  engine.set('mass_B1', 10);
  const doubleMass = structuredClone(engine.trajectory.metrics);
  engine.backToOriginal();
  engine.setMany({mu_s_S2:.2, mu_k_S2:.2});
  const friction = structuredClone(engine.trajectory.metrics);
  engine.backToOriginal();
  engine.set('g', 9.8);
  const textbook = structuredClone(engine.trajectory.metrics);
  engine.backToOriginal();

  document.body.innerHTML = `<main><div class="eyebrow">LIVING PHYSICS  /  PIPELINE VERIFICATION VIEW</div><h1>Block on an inclined plane</h1><p class="intro">Source image augmented with the project solver and renderer. Scale and initial state are assumed.</p><div class="layout"><section><canvas id="scene"></canvas><div class="transport"><button id="play">Play</button><button id="reset">Reset</button><label>Time <input aria-label="Time" id="time" type="range" min="0" max="${run.duration}" step="0.01" value="0.4"></label><output id="timestamp"></output></div><div class="readouts"><span id="acceleration"></span><span id="normal"></span><span id="speed"></span></div></section><aside><h2>Parameters</h2><label>Mass <output id="mass-out">5.00 kg</output><input aria-label="Mass" id="mass" type="range" min="1" max="10" value="5" step="0.1"></label><p>Read from image</p><label>Friction <output id="friction-out">0.00</output><input aria-label="Friction" id="friction" type="range" min="0" max="0.7" value="0" step="0.01"></label><p>Assumed zero for the smooth plane</p><h2>Interpretation</h2><dl><dt>Incline angle</dt><dd>30 degrees from OCR</dd><dt>Gravity</dt><dd>9.81 m/s² assumed</dd><dt>Ramp length</dt><dd>3.00 m assumed</dd><dt>Readiness</dt><dd>Needs review</dd></dl></aside></div><p class="note">This verification view uses the existing BindingEngine and MechanicsRenderer. It is not a screenshot of the main application.</p></main>`;
  const style = document.createElement('style');
  style.textContent = `*{box-sizing:border-box}body{margin:0;background:#f4f5f7;font:15px Arial;color:#18212d}main{max-width:1240px;margin:auto;padding:28px}.eyebrow{font-size:12px;letter-spacing:1.6px;color:#435872}h1{margin:12px 0;font-size:30px}h2{font-size:17px;margin:0 0 18px}.intro{color:#536174;margin:0 0 24px}.layout{display:grid;grid-template-columns:minmax(0,1fr) 250px;gap:20px}section,aside{background:white;border:1px solid #dce1e7;border-radius:10px;padding:18px}canvas{display:block;max-width:100%;height:auto!important}aside label{display:block;font-weight:bold}aside input{display:block;width:100%;margin:15px 0 0}aside output{float:right;font-weight:normal}aside p{font-size:12px;color:#536174;margin:7px 0 25px}dl{font-size:13px}dt{color:#657185;margin-top:15px}dd{margin:4px 0}.transport{display:flex;gap:12px;align-items:center;margin-top:18px}.transport label{display:flex;gap:10px;align-items:center;flex:1}.transport input{width:100%}button{border:0;border-radius:5px;background:#263e58;color:white;padding:10px 18px;cursor:pointer}.readouts{display:flex;justify-content:space-between;padding:18px 0 0;font-size:14px}.note{color:#657185;font-size:12px}`;
  document.head.append(style);
  let t=.4, playing=false, last=0;
  const canvas = document.querySelector<HTMLCanvasElement>('#scene')!;
  const time = document.querySelector<HTMLInputElement>('#time')!;
  const redraw = () => {
    const current = engine.trajectory;
    t = Math.min(t,current.duration);
    const state = sample(current,t);
    renderer.render(canvas,engine.solverParameters(),state,current,options);
    time.max=String(current.duration);time.value=String(t);
    document.querySelector('#timestamp')!.textContent=t.toFixed(2)+' s';
    document.querySelector('#acceleration')!.textContent='a = '+current.metrics.acceleration.toFixed(3)+' m/s²';
    document.querySelector('#normal')!.textContent='N = '+current.metrics.normal.toFixed(2)+' N';
    document.querySelector('#speed')!.textContent='speed = '+Math.abs(state.scalars.v).toFixed(2)+' m/s';
  };
  document.querySelector<HTMLInputElement>('#mass')!.oninput = (e:any) => { engine.set('mass_B1',Number(e.target.value)); document.querySelector('#mass-out')!.textContent=Number(e.target.value).toFixed(2)+' kg';redraw(); };
  document.querySelector<HTMLInputElement>('#friction')!.oninput = (e:any) => {engine.setMany({mu_s_S2:Number(e.target.value),mu_k_S2:Number(e.target.value)});document.querySelector('#friction-out')!.textContent=Number(e.target.value).toFixed(2);redraw();};
  time.oninput = () => {playing=false;t=Number(time.value);redraw();};
  document.querySelector('#reset')!.addEventListener('click',()=>{engine.backToOriginal();t=0;playing=false;document.querySelector<HTMLInputElement>('#mass')!.value='5';document.querySelector('#mass-out')!.textContent='5.00 kg';document.querySelector<HTMLInputElement>('#friction')!.value='0';document.querySelector('#friction-out')!.textContent='0.00';redraw();});
  document.querySelector('#play')!.addEventListener('click',()=>{playing=!playing;last=0;document.querySelector('#play')!.textContent=playing?'Pause':'Play';});
  const tick=(now:number)=>{if(playing){if(last)t+=(now-last)/1000;last=now;if(t>=engine.trajectory.duration)playing=false;redraw();}requestAnimationFrame(tick);};
  requestAnimationFrame(tick);redraw();
  (window as any).reportView = {engine,redraw,setTime:(n:number)=>{t=n;redraw();}};
  return {images,frame0,degraded:renderer.degraded,explanation:renderer.explain(),backgroundChecks:renderer.backgroundChecks,base,doubleMass,friction,textbook,duration:run.duration,events:run.events,states:run.states,forces:archetypes[scene.archetype].forces(scene,{},run.states[0]),bindingCount:engine.original.bindings.length};
}
