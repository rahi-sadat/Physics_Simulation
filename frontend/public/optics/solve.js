// SPDX-License-Identifier: AGPL-3.0-only
import {solveThinLens} from './engine/thinLensEngine.js';
import {solveMirror} from './engine/mirrorEngine.js';
import {solvePrismRefraction} from './engine/prismEngine.js';
import {add, dot, normalize, rayToBounds, reflect, refract, scale, sub} from './engine/rayGeometry.js';

const degrees = radians => radians * 180 / Math.PI;
const angle = (a, b) => degrees(Math.acos(Math.min(1, Math.abs(dot(a, b)))));

export function solveScene(e, bounds) {
  if (['interface', 'slab', 'prism_body'].includes(e.kind)) {
    return solveRefraction(e, bounds);
  }
  if (!e.kind || !e.object_arrow || !(e.kind === 'plane_mirror' || e.focal > 0)) return null;
  const mirror = e.kind.endsWith('mirror');
  const side = e.object_arrow.x < e.x ? 1 : -1;
  const tangent = scale(normalize({x: 1, y: e.slope}), side);
  const normal = normalize({x: -e.slope, y: 1});
  const center = {x: e.x, y: e.y};
  const toSource = p => add(center, add(scale(tangent, p.x), scale(normal, p.y)));
  const u = Math.abs(e.x - e.object_arrow.x) * Math.hypot(1, e.slope);
  if (u < 1 || !e.object_arrow.height) return null;
  const extent = Math.hypot(bounds.width, bounds.height);
  const config = {axisY: 0, objectX: -u, objectHeight: e.object_arrow.height,
    focalLength: e.kind === 'concave_lens' ? -e.focal : e.focal,
    bounds: {minX: -extent, minY: -extent, maxX: extent, maxY: extent}};
  const result = mirror
    ? solveMirror({...config, mirrorX: 0, mirrorType: e.kind.split('_')[0]})
    : solveThinLens({...config, lensX: 0});
  if (mirror && result.imageType === 'infinity') {
    const direction = {x: -1, y: -config.objectHeight / u};
    result.rays = [0, config.objectHeight].map(y => ({points: [
      {x: -u, y: config.objectHeight}, {x: 0, y}, rayToBounds({x: 0, y}, direction, config.bounds)
    ]}));
  }
  return {...result, rays: result.rays.map(ray => ({...ray, points: ray.points.map(toSource)})),
    image: Number.isFinite(result.imageX) ? [toSource({x: result.imageX, y: 0}),
      toSource({x: result.imageX, y: result.imageHeight})] : null,
    focus: e.kind === 'plane_mirror' ? [] : (mirror ? [-1, -2] : [-2,-1,1,2])
      .map(k => ({point: toSource({x:k*e.focal*(e.kind === 'convex_mirror' ? -1 : 1), y:0}),
        label: Math.abs(k) === 1 ? 'F' : mirror ? 'C' : '2F'}))};
}

export function solveRefraction(e, bounds) {
  const n1 = e.n1 ?? 1;
  if (!(n1 > 0 && e.n2 > 0) || !e.rayOrigin || !e.rayTarget) return null;
  const incident = normalize(sub(e.rayTarget, e.rayOrigin));
  if (!Math.hypot(incident.x, incident.y)) return null;
  if (e.kind === 'prism_body') {
    if (e.vertices?.length !== 3) return null;
    const result = solvePrismRefraction({
      prismVertices: e.vertices, refractiveIndex:e.n2, exteriorIndex:n1,
      rayOrigin:e.rayOrigin, rayDirection:incident, bounds
    });
    return {...result, rays:result.segments.map(s => ({points:[s.start,s.end]}))};
  }
  if (e.kind === 'slab' && !(e.thickness > 0)) return null;
  if (Math.abs(incident.y) < 1e-8) return null;
  const p = e.rayTarget;
  const normal = {x:0, y: incident.y >= 0 ? 1 : -1};
  const bend = refract(incident, normal, n1, e.n2);
  const isTIR = bend.type === 'tir';
  const reflected = reflect(incident, normal);
  const rays = [{points:[e.rayOrigin,p]}, {points:[p,rayToBounds(p,reflected,bounds)], dashed:!isTIR}];
  const normals = [{p1:add(p,scale(normal,-35)),p2:add(p,scale(normal,35))}];
  const angles = {i1Deg:angle(incident,normal), r1Deg:isTIR ? null : angle(bend.direction,normal),
    criticalAngleDeg:n1 > e.n2 ? degrees(Math.asin(e.n2/n1)) : null};
  let displacement = null;
  if (!isTIR && e.kind === 'slab' && Math.abs(dot(bend.direction,normal)) > 1e-8) {
    const exit = add(p,scale(bend.direction,e.thickness/dot(bend.direction,normal)));
    const emergent = refract(bend.direction,normal,e.n2,n1).direction;
    rays.push({points:[p,exit,rayToBounds(exit,emergent,bounds)]});
    normals.push({p1:add(exit,scale(normal,-35)),p2:add(exit,scale(normal,35))});
    const shift = sub(exit,p);
    displacement = Math.abs(shift.x * incident.y - shift.y * incident.x);
    angles.emergentDeg = angle(emergent,normal);
  } else if (!isTIR) {
    rays.push({points:[p,rayToBounds(p,bend.direction,bounds)]});
  }
  return {rays,normals,angles,tir:isTIR,displacement};
}

