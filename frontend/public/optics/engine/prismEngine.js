// SPDX-License-Identifier: AGPL-3.0-only
/** optics/engines/prismEngine.js
 * Pure mathematical solver for polygonal prism refraction via Snell's Law.
 * Does not depend on DOM, canvas, or p5.
 */
import {
  normalize,
  dot,
  refract,
  reflect,
  raySegmentIntersection,
  getEdgeNormal,
  rayToBounds,
} from './rayGeometry.js';

function _normPt(p) {
  if (!p) return { x: 0, y: 0 };
  if (Array.isArray(p)) return { x: Number(p[0]), y: Number(p[1]) };
  return { x: Number(p.x ?? 0), y: Number(p.y ?? 0) };
}

export function solvePrismRefraction({
  prismVertices,
  refractiveIndex = 1.52, exteriorIndex = 1,
  rayOrigin,
  rayDirection,
  bounds = {},
}) {
  const normVerts = (prismVertices || []).map(_normPt);
  const ro = _normPt(rayOrigin);
  const rd = _normPt(rayDirection);

  const boundBox = {
    minX: bounds.minX ?? 0,
    minY: bounds.minY ?? 0,
    maxX: bounds.maxX ?? bounds.width ?? 800,
    maxY: bounds.maxY ?? bounds.height ?? 600,
  };
  const nAir = exteriorIndex;
  const nGlass = refractiveIndex;
  const I0 = normalize(rd);

  // Compute centroid of prism to orient surface normals outward
  let cx = 0, cy = 0;
  const nVerts = normVerts.length;
  normVerts.forEach(v => { cx += v.x; cy += v.y; });
  const centroid = { x: cx / (nVerts || 1), y: cy / (nVerts || 1) };

  const edges = [];
  for (let i = 0; i < nVerts; i++) {
    const A = normVerts[i];
    const B = normVerts[(i + 1) % nVerts];
    edges.push({ A, B, normal: getEdgeNormal(A, B, centroid) });
  }

  // 1. Find first intersection (Air -> Glass)
  let hit1 = null;
  let minT1 = Infinity;
  let hitEdge1 = null;

  for (const edge of edges) {
    const hit = raySegmentIntersection(ro, I0, edge.A, edge.B);
    if (hit && hit.distance < minT1) {
      minT1 = hit.distance;
      hit1 = hit.point;
      hitEdge1 = edge;
    }
  }

  if (!hit1) {
    // Ray misses prism completely
    const exitPt = rayToBounds(ro, I0, boundBox);
    return {
      hitPrism: false,
      prismVertices: normVerts,
      segments: [{ type: 'incident', start: ro, end: exitPt }],
      normals: [],
      angles: null,
      tir: false
    };
  }

  // Refraction at face 1 (Air -> Glass)
  const N1 = hitEdge1.normal; // Points outward from prism
  const refr1 = refract(I0, N1, nAir, nGlass);

  // Normal lines for visual rendering (drawn 35px outward & inward)
  const normalViz1 = {
    p1: { x: hit1.x + N1.x * 35, y: hit1.y + N1.y * 35 },
    p2: { x: hit1.x - N1.x * 35, y: hit1.y - N1.y * 35 }
  };

  // Angle of incidence i1 (angle between incident ray and -N1)
  const cosI1 = Math.min(1.0, Math.max(0.0, -dot(I0, N1)));
  const i1Deg = (Math.acos(cosI1) * 180) / Math.PI;

  if (refr1.type === 'tir') {
    return {hitPrism: true, tir: true, normals: [normalViz1],
      segments: [{start: ro, end: hit1}, {start: hit1, end: rayToBounds(hit1, refr1.direction, boundBox)}],
      angles: {i1Deg, criticalAngleDeg: Math.asin(nGlass/nAir) * 180 / Math.PI}};
  }

  // Internal ray direction
  const I_internal = refr1.direction;
  const cosR1 = Math.min(1.0, Math.max(0.0, dot(I_internal, { x: -N1.x, y: -N1.y })));
  const r1Deg = (Math.acos(cosR1) * 180) / Math.PI;

  // 2. Find second intersection (Glass -> Air) inside prism
  let hit2 = null;
  let minT2 = Infinity;
  let hitEdge2 = null;

  for (const edge of edges) {
    if (edge === hitEdge1) continue; // Ray came from this edge
    const hit = raySegmentIntersection(hit1, I_internal, edge.A, edge.B);
    if (hit && hit.distance < minT2) {
      minT2 = hit.distance;
      hit2 = hit.point;
      hitEdge2 = edge;
    }
  }

  if (!hit2) {
    return {
      hitPrism: true,
      segments: [
        { type: 'incident', start: rayOrigin, end: hit1 },
        { type: 'internal', start: hit1, end: rayToBounds(hit1, I_internal, boundBox) }
      ],
      normals: [normalViz1],
      angles: { i1: i1Deg, r1: r1Deg },
      tir: false
    };
  }

  // Refraction at face 2 (Glass -> Air)
  const N2 = hitEdge2.normal; // Outward normal
  const normalViz2 = {
    p1: { x: hit2.x + N2.x * 35, y: hit2.y + N2.y * 35 },
    p2: { x: hit2.x - N2.x * 35, y: hit2.y - N2.y * 35 }
  };

  const refr2 = refract(I_internal, N2, nGlass, nAir);
  const isTir = refr2.type === 'tir';

  const segments = [
    {type:'incident', start:ro, end:hit1},
    {type:'internal', start:hit1, end:hit2}
  ];
  const normals = [normalViz1, normalViz2];
  let point = hit2, edge = hitEdge2, exit = refr2;
  for (let bounce = 0; exit.type === 'tir' && bounce < 12; bounce++) {
    const next = edges.filter(candidate => candidate !== edge)
      .map(candidate => ({candidate, hit: raySegmentIntersection(point, exit.direction, candidate.A, candidate.B)}))
      .filter(candidate => candidate.hit)
      .sort((a,b) => a.hit.distance-b.hit.distance)[0];
    if (!next) break;
    segments.push({type:'tir_reflected',start:point,end:next.hit.point});
    point = next.hit.point;
    edge = next.candidate;
    const {x,y} = edge.normal;
    normals.push({p1:{x:point.x+35*x,y:point.y+35*y},p2:{x:point.x-35*x,y:point.y-35*y}});
    exit = refract(exit.direction,edge.normal,nGlass,nAir);
  }
  if (exit.type !== 'tir') {
    segments.push({type:'emergent',start:point,end:rayToBounds(point,exit.direction,boundBox)});
  }

  return {
    hitPrism: true,
    prismVertices: normVerts,
    tir: isTir,
    hit1,
    hit2,
    N1,
    N2,
    I0,
    I_internal,
    segments,
    normals,
    angles: {
      i1Deg,
      r1Deg,
      deviationDeg: exit.type === 'tir' ? null : Math.acos(Math.max(-1,Math.min(1,dot(I0,exit.direction)))) * 180/Math.PI,
      criticalAngleDeg: nGlass > nAir ? (Math.asin(nAir / nGlass) * 180) / Math.PI : null
    }
  };
}



