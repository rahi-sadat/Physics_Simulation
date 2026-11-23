// Worked solution for the formula panel: each textbook formula with the current
// values substituted, recomputed on every edit or drag (as in the optics view).
// Pure functions returning plain text, so the same code runs in node tests.
import type { Params, Scene, Trajectory } from "./types";
import { gravity, inclineOf, mass, read, RAD } from "./archetypes/common";

export interface WorkedLine {
  key: string; // i18n key of the step name
  text: string;
}
export interface Worked {
  key: string; // i18n key of the system name
  lines: WorkedLine[];
}

type Num = (value: number, places?: number) => string;
const plain: Num = (v, places = 2) =>
  Number.isFinite(v) ? String(Number(v.toFixed(places))) : "—";

export function workedSolution(
  s: Scene,
  p: Params,
  run: Trajectory,
  number: Num = plain,
): Worked | null {
  if (!run.supported) return null;
  try {
    const g = gravity(s, p),
      n = (v: number, places = 2) => number(v, places);
    if (s.archetype === "projectile") {
      const u = read(s, p, "params.launch_speed"),
        deg = read(s, p, "params.launch_angle"),
        h = read(s, p, "params.launch_height"),
        a = deg * RAD;
      const ux = u * Math.cos(a),
        uy = u * Math.sin(a),
        T = (uy + Math.sqrt(uy * uy + 2 * g * h)) / g;
      return {
        key: "mech.worked_projectile",
        lines: [
          {
            key: "mech.worked_given",
            text: `u = ${n(u)} m/s,  θ = ${n(deg, 1)}°,  h = ${n(h)} m,  g = ${n(g)} m/s²`,
          },
          {
            key: "mech.worked_components",
            text: `uₓ = u cos θ = ${n(ux)} m/s,   u_y = u sin θ = ${n(uy)} m/s`,
          },
          {
            key: "mech.worked_flight_time",
            text: `h + u_y t − ½ g t² = 0  ⇒  t = (u_y + √(u_y² + 2gh)) / g = ${n(T)} s`,
          },
          { key: "mech.worked_range", text: `R = uₓ t = ${n(ux * T)} m` },
          {
            key: "mech.worked_peak",
            text: `H = h + u_y² / 2g = ${n(h + (uy * uy) / (2 * g))} m`,
          },
        ],
      };
    }
    if (s.archetype === "pendulum") {
      const link = s.links.find((l) => l.type === "rod" || l.type === "rope")!,
        L = read(s, p, `links.${link.id}.length_m`),
        deg = read(s, p, "params.release_angle"),
        m = mass(s, p),
        a = Math.abs(deg) * RAD;
      const T0 = 2 * Math.PI * Math.sqrt(L / g);
      const lines: WorkedLine[] = [
        {
          key: "mech.worked_given",
          text: `L = ${n(L)} m,  θ₀ = ${n(deg, 1)}°,  m = ${n(m)} kg,  g = ${n(g)} m/s²`,
        },
        {
          key: "mech.worked_period",
          text:
            `T₀ = 2π √(L/g) = ${n(T0)} s` +
            (run.metrics.measured_period
              ? `;  at θ₀ = ${n(deg, 1)}° the swing takes T = ${n(run.metrics.measured_period)} s`
              : ""),
        },
      ];
      if (read(s, p, "params.angular_speed", 0) === 0)
        lines.push(
          {
            key: "mech.worked_speed_bottom",
            text: `½ m v² = m g L (1 − cos θ₀)  ⇒  v = √(2gL(1 − cos θ₀)) = ${n(Math.sqrt(2 * g * L * (1 - Math.cos(a))))} m/s`,
          },
          {
            key: "mech.worked_tension",
            text: `T = m g (3 − 2 cos θ₀) = ${n(m * g * (3 - 2 * Math.cos(a)))} N`,
          },
        );
      return { key: "mech.worked_pendulum", lines };
    }
    if (s.archetype === "incline_block") {
      const sf = inclineOf(s)!,
        deg = read(s, p, `surfaces.${sf.id}.angle_deg`),
        a = deg * RAD,
        m = mass(s, p),
        muS = read(s, p, `surfaces.${sf.id}.mu_s`),
        muK = read(s, p, `surfaces.${sf.id}.mu_k`),
        k = s.params.inertia_factor
          ? read(s, p, "params.inertia_factor", 0)
          : 0;
      const rolling =
        k > 0 &&
        s.bodies[0].type === "ball" &&
        !run.warnings.includes("rolling_slips");
      const N = m * g * Math.cos(a);
      const lines: WorkedLine[] = [
        {
          key: "mech.worked_given",
          text:
            `θ = ${n(deg, 1)}°,  m = ${n(m)} kg,  g = ${n(g)} m/s²` +
            (rolling
              ? `,  I/mr² = ${n(k)}`
              : `,  μs = ${n(muS)},  μk = ${n(muK)}`),
        },
        { key: "mech.worked_normal", text: `N = m g cos θ = ${n(N)} N` },
      ];
      if (rolling)
        lines.push({
          key: "mech.worked_acceleration",
          text: `m g sin θ − f = m a,  f r = I a / r  ⇒  a = g sin θ / (1 + I/mr²) = ${n((g * Math.sin(a)) / (1 + k))} m/s²`,
        });
      else {
        const slides = Math.tan(a) > muS + 1e-12;
        lines.push({
          key: "mech.worked_friction_check",
          text: `tan θ = ${n(Math.tan(a), 3)} ${slides ? ">" : "≤"} μs = ${n(muS, 3)}${slides ? "" : "  ⇒  a = 0"}`,
        });
        if (slides)
          lines.push({
            key: "mech.worked_acceleration",
            text: `a = g (sin θ − μk cos θ) = ${n(g * (Math.sin(a) - muK * Math.cos(a)))} m/s²`,
          });
      }
      const bottom = run.events.find((e) => e.type === "bottom_contact");
      if (bottom && bottom.time > 0) {
        const last = run.states.at(-2) ?? run.states.at(-1)!,
          v = Object.values(last.velocities)[0];
        lines.push({
          key: "mech.worked_time_to_end",
          text: `t = ${n(bottom.time)} s,  v = ${n(Math.hypot(v.x, v.y))} m/s`,
        });
      }
      return { key: "mech.worked_incline", lines };
    }
  } catch {
    return null;
  }
  return null;
}
