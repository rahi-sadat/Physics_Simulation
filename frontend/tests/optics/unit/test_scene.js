// SPDX-License-Identifier: AGPL-3.0-only
import assert from 'node:assert/strict';
import {solveScene} from '../../../public/optics/solve.js';

const bounds = {width:600,height:400};
const base = {kind:'convex_lens',x:300,y:200,slope:0,focal:80};
for (const [distance, state] of [[200,'real_diminished'],[160,'real_same_size'],
  [120,'real_magnified'],[80,'infinity'],[50,'virtual_magnified']]) {
  for (const side of [-1,1]) {
    const result = solveScene({...base,object_arrow:{x:300+side*distance,height:-50}},bounds);
    assert.equal(result.imageType,state);
    assert.ok(result.rays.length);
  }
}
const optic = {rayOrigin:{x:150,y:100},rayTarget:{x:250,y:200},n1:1,n2:1.5};
const slab = solveScene({...optic,kind:'slab',thickness:50},bounds);
assert.ok(Math.abs(slab.angles.emergentDeg-45) < 1e-8);
const expected = 50*Math.sin(Math.PI/4-Math.asin(Math.sin(Math.PI/4)/1.5)) /
  Math.cos(Math.asin(Math.sin(Math.PI/4)/1.5));
assert.ok(Math.abs(slab.displacement-expected) < 1e-8);
assert.equal(solveScene({...optic,kind:'interface',n1:1.5,n2:1},bounds).tir,true);
assert.equal(solveScene({...base,focal:null},bounds),null);
console.log('Scene adapter: five textbook lens cases in both directions, slab shift and TIR passed');
const prism = {
  kind:'prism_body', n2:1.33,
  vertices:[{x:300,y:70},{x:150,y:340},{x:450,y:340}],
  rayOrigin:{x:30,y:240},rayTarget:{x:230,y:200}
};
const fromAir = solveScene(prism,bounds);
assert.equal(fromAir.hitPrism,true);
assert.equal(fromAir.rays.length,3);
assert.deepEqual(fromAir,solveScene({...prism,n1:1},bounds));
assert.notEqual(fromAir.angles.r1Deg,solveScene({...prism,n1:1.2},bounds).angles.r1Deg);
assert.equal(solveScene({...prism,n2:null},bounds),null);
console.log('Prism scene uses air for a missing incident index and preserves explicit indices');
