// SPDX-License-Identifier: AGPL-3.0-only
import { inclineOf } from "./common";
import type { ArchetypeModule, Params, Scene } from "../types";
import { valueAt } from "../validate";
import {
  guarded,
  gravity,
  mass,
  read,
  RAD,
  state,
  trajectory,
  motion,
  info,
  scale,
  halfAlongSlope,
  screenSlopeAngle,
} from "./common";
import { layout } from "../layout";

/** A round body with an inertia factor k = I/(m r²) > 0 rolls without slipping,
 * unless a given (not assumed) static friction is below the k tanθ/(1+k) it needs. */
function rolling(s: Scene, p: Params, theta: number) {
  const k = s.params.inertia_factor
    ? read(s, p, "params.inertia_factor", 0)
    : 0;
  if (!(k > 0) || s.bodies[0].type !== "ball") return { k: 0, rolls: false };
  if (k > 1) throw new Error("invalid_inertia_factor");
  const sf = inclineOf(s)!,
    mu = valueAt(s, `surfaces.${sf.id}.mu_s`),
    needed = (k * Math.tan(theta)) / (1 + k);
  const given =
    mu.status !== "assumed" || p[`surfaces.${sf.id}.mu_s`] !== undefined;
  return {
    k,
    rolls: !given || read(s, p, `surfaces.${sf.id}.mu_s`) >= needed - 1e-12,
  };
}

export const inclineBlock: ArchetypeModule = {
  id: "incline_block",
  defaultBindings: (s) => structuredClone(s.bindings),
  layout,
  solve(s, p) {
    return guarded(s, p, () => {
      const b = s.bodies[0],
        surface = inclineOf(s)!;
      const prefix = `surfaces.${surface.id}`,
        m = mass(s, p),
        g = gravity(s, p);
      const theta = read(s, p, `${prefix}.angle_deg`) * RAD;
      if (!(theta > 0 && theta < Math.PI / 2))
        throw new Error("invalid_incline_angle");
      const N = m * g * Math.cos(theta),
        F = read(s, p, "params.applied_force", 0);
      const q0 = read(s, p, "params.start_position"),
        v0 = read(s, p, "params.initial_speed", 0);
      const half = halfAlongSlope(b, surface) / scale(s, p);
      const { k, rolls } = rolling(s, p, theta);
      // Rolling without slipping: static friction does no work, the translational
      // equation carries the rotational inertia, m(1 + k) a = F - m g sin(theta).
      const run = motion(
        q0,
        v0,
        F - m * g * Math.sin(theta),
        rolls ? 0 : read(s, p, `${prefix}.mu_k`) * N,
        rolls ? 0 : read(s, p, `${prefix}.mu_s`) * N,
        rolls ? m * (1 + k) : m,
        half,
        read(s, p, `${prefix}.length_m`) - half,
        [b.id],
      );
      const inertia = rolls ? 1 + k : 1;
      return trajectory(
        run.duration,
        (t) => {
          const { q, v, a } = run.at(t),
            u = { x: Math.cos(theta), y: -Math.sin(theta) };
          const pos = { x: q * u.x, y: q * u.y },
            vel = { x: v * u.x, y: v * u.y };
          return state(
            t,
            { [b.id]: pos },
            { [b.id]: vel },
            0.5 * m * inertia * v * v,
            -m * g * pos.y,
            { [b.id]: m },
            {
              q,
              v,
              a,
              normal: N,
              friction: F - m * g * Math.sin(theta) - m * a,
            },
          );
        },
        run.events,
        { acceleration: -run.initialAcceleration, normal: N },
        [
          ...(run.clamped ? ["initial_position_clamped"] : []),
          ...(k > 0 && !rolls ? ["rolling_slips"] : []),
        ],
      );
    });
  },
  forces(s, p, state) {
    const id = s.bodies[0].id,
      sf = inclineOf(s)!;
    // Magnitudes use the physical angle; directions follow the slope as drawn,
    // so arrows stay along and normal to the printed line even when the figure's
    // slope differs from its labelled angle (perspective, a sketch).
    const theta = read(s, p, `surfaces.${sf.id}.angle_deg`) * RAD,
      a = screenSlopeAngle(s, p),
      N = state.scalars.normal,
      f = state.scalars.friction,
      down = mass(s, p) * gravity(s, p) * Math.sin(theta);
    return [
      {
        body: id,
        label: "weight",
        vector: { x: 0, y: mass(s, p) * gravity(s, p) },
      },
      {
        body: id,
        label: "normal",
        vector: { x: -N * Math.sin(a), y: -N * Math.cos(a) },
      },
      {
        body: id,
        label: "friction",
        vector: { x: -f * Math.cos(a), y: f * Math.sin(a) },
      },
      {
        body: id,
        label: "slope weight",
        component: true,
        vector: { x: -down * Math.cos(a), y: down * Math.sin(a) },
      },
      {
        body: id,
        label: "applied",
        vector: {
          x: read(s, p, "params.applied_force", 0) * Math.cos(a),
          y: -read(s, p, "params.applied_force", 0) * Math.sin(a),
        },
      },
    ];
  },
  regime(s, p) {
    const sf = inclineOf(s)!,
      a = read(s, p, `surfaces.${sf.id}.angle_deg`) * RAD;
    if (rolling(s, p, a).rolls)
      return info(
        "roll",
        "Rolls without slipping: a = g sin θ / (1 + I/mr²); stops at the drawn slope endpoint.",
        s,
      );
    const m = mass(s, p),
      g = gravity(s, p),
      drive = read(s, p, "params.applied_force", 0) - m * g * Math.sin(a);
    const stick =
      Math.abs(drive) <=
        read(s, p, `surfaces.${sf.id}.mu_s`) * m * g * Math.cos(a) &&
      read(s, p, "params.initial_speed", 0) === 0;
    return info(
      stick ? "stick" : "slide",
      "Coulomb friction; stops at the drawn slope endpoint.",
      s,
    );
  },
};
