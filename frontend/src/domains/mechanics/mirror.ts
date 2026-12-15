// SPDX-License-Identifier: AGPL-3.0-only
import type {
  ArchetypeModule,
  BBox,
  Drawables,
  ForceVector,
  Point,
  Scene,
  State,
  Trajectory,
  Value,
} from "./types";

/** Mirrored systems (a slope rising to the left, a leftward launch, a spring held
 * on the right, a pulley at the table's left edge) are the same physics as their
 * right-facing templates. `params.direction = -1` marks them. The solvers keep
 * their right-facing convention: a mirrored scene is reflected about x = width
 * into that frame, solved unchanged, and its layout, states and force vectors are
 * reflected back. Native geometry and every physical parameter stay as stored. */
export function isMirrored(s: Scene) {
  return s.params.direction?.number === -1;
}
export const direction = (s: Scene) => (isMirrored(s) ? -1 : 1);

const cache = new WeakMap<Scene, Scene>();

export function reflectPoint(p: Point, width: number): Point {
  return [width - p[0], p[1]];
}
function reflectBox(b: BBox, width: number): BBox {
  return [width - b[2], b[1], width - b[0], b[3]];
}
const negate = (v: Value): Value => ({
  ...v,
  number: v.number === null ? null : -v.number,
});

/** The scene expressed in the solvers' right-facing frame (cached per scene object). */
export function canonical(s: Scene): Scene {
  if (!isMirrored(s)) return s;
  const hit = cache.get(s);
  if (hit) return hit;
  const W = s.image.width,
    r = (p: Point) => reflectPoint(p, W);
  const c = structuredClone(s);
  for (const b of c.bodies) {
    b.anchor = r(b.anchor);
    b.bbox = reflectBox(b.bbox, W);
    b.mask = b.mask.map(r);
    b.initial.position.x = negate(b.initial.position.x);
    b.initial.velocity.x = negate(b.initial.velocity.x);
  }
  for (const sf of c.surfaces) sf.polyline = sf.polyline.map(r);
  for (const l of c.links) {
    l.a.point = r(l.a.point);
    l.b.point = r(l.b.point);
    l.polyline = l.polyline.map(r);
  }
  for (const p of c.pulleys) p.center = r(p.center);
  for (const a of c.annotations) {
    a.geometry.points = a.geometry.points.map(r);
    if (a.geometry.bbox) a.geometry.bbox = reflectBox(a.geometry.bbox, W);
    if (a.geometry.start_deg !== null && a.geometry.end_deg !== null)
      [a.geometry.start_deg, a.geometry.end_deg] = [
        180 - a.geometry.end_deg,
        180 - a.geometry.start_deg,
      ];
  }
  for (const f of c.forces) {
    f.tail = r(f.tail);
    f.head = r(f.head);
  }
  for (const repair of c.repairs)
    repair.segments = repair.segments.map((seg) => seg.map(r));
  delete c.params.direction;
  cache.set(s, c);
  return c;
}

/** States are symmetric under reflection: SI x and x-velocity change sign. */
export function reflectState(st: State): State {
  const flip = (xy: Record<string, { x: number; y: number }>) =>
    Object.fromEntries(
      Object.entries(xy).map(([k, v]) => [k, { x: -v.x, y: v.y }]),
    );
  return {
    ...st,
    positions: flip(st.positions),
    velocities: flip(st.velocities),
    momentum: { x: -st.momentum.x, y: st.momentum.y },
  };
}

function reflectTrajectory(run: Trajectory): Trajectory {
  return { ...run, states: run.states.map(reflectState) };
}

function reflectDrawables(d: Drawables, width: number): Drawables {
  const r = (p: Point) => reflectPoint(p, width);
  return {
    bodies: d.bodies.map((b) => ({
      ...b,
      anchor: r(b.anchor),
      rotation: -b.rotation,
    })),
    links: d.links.map((l) => ({ ...l, points: l.points.map(r) })),
    pulleys: d.pulleys.map((p) => ({
      ...p,
      center: r(p.center),
      rotation: -p.rotation,
    })),
    surfaces: d.surfaces.map((sf) => ({ ...sf, points: sf.points.map(r) })),
    handles: d.handles.map((h) => ({ ...h, point: r(h.point) })),
  };
}

/** Wrap a right-facing archetype so mirrored scenes solve and draw natively. */
export function mirrorable(module: ArchetypeModule): ArchetypeModule {
  return {
    ...module,
    solve(s, p) {
      if (!isMirrored(s)) return module.solve(s, p);
      return reflectTrajectory(module.solve(canonical(s), p));
    },
    layout(s, p, st) {
      if (!isMirrored(s)) return module.layout(s, p, st);
      return reflectDrawables(
        module.layout(canonical(s), p, reflectState(st)),
        s.image.width,
      );
    },
    forces(s, p, st): ForceVector[] {
      if (!isMirrored(s)) return module.forces(s, p, st);
      return module
        .forces(canonical(s), p, reflectState(st))
        .map((f) => ({ ...f, vector: { x: -f.vector.x, y: f.vector.y } }));
    },
    regime(s, p) {
      return module.regime(canonical(s), p);
    },
  };
}
