// SPDX-License-Identifier: AGPL-3.0-only
import type { Params, Scene, State, Trajectory } from "./types";
import { gravity, inclineOf, mass, read, RAD } from "./archetypes/common";
import { canonical, isMirrored, reflectState } from "./mirror";
import { valueAt } from "./validate";
import {
  fraction as frac,
  root,
  variable as v,
  power as sq,
  numeric,
  result,
  mathLine as line,
  plainNumber,
  type MathLine,
  type MathWork,
  type NumberText,
} from "../../shared/worked-math";

export type WorkedLine = MathLine;
export type Worked = MathWork;

/** The displayed parameters and sampled trajectory are the same inputs as the canvas. */
export function workedSolution(
  scene: Scene,
  p: Params,
  run: Trajectory,
  number: NumberText = plainNumber,
  current: State = run.states[0],
): Worked | null {
  if (!run.supported || !current) return null;
  try {
    const s = canonical(scene);
    const now = isMirrored(scene) ? reflectState(current) : current;
    const g = gravity(s, p),
      n = (x: number, d = 2) => number(x, d);
    const q = (x: number, d = 4) => numeric(x, number, "input", d);
    const r = (x: number, u: string) => result(x, u, number);
    const usesAssumptions = s.bindings.some(
      (binding) =>
        !(binding.path in p) && valueAt(s, binding.path).status === "assumed",
    );
    const given = (html: string, text?: string): MathLine => ({
      ...line("mech.worked_given", html, text),
      note: usesAssumptions ? "math.assumed_note" : undefined,
    });
    const clock = line(
      "math.current",
      `t = ${numeric(now.t, number, "now", 3)} s`,
    );
    if (s.archetype === "projectile") {
      const u = read(s, p, "params.launch_speed"),
        deg = read(s, p, "params.launch_angle"),
        h = read(s, p, "params.launch_height"),
        a = deg * RAD;
      const ux = u * Math.cos(a),
        uy = u * Math.sin(a),
        T = run.metrics.flight_time;
      return {
        key: "mech.worked_projectile",
        note: s.annotations.some(a=>a.id.startsWith("trajectory_printed_")) ? "math.printed_flight_note" : "math.projectile_note",
        lines: [
          line(
            "math.formula",
            `${v("x")} = ${v("uₓ")}t,　${v("y")} = h + ${v("uᵧ")}t − ${frac("gt²", "2")}`,
          ),
          given(
            `u = ${q(u)} m/s,　θ = ${q(deg, 1)}°,　h = ${q(h)} m,　g = ${q(g)} m/s²`,
            `u = ${n(u)} m/s, θ = ${n(deg, 1)}°, h = ${n(h)} m, g = ${n(g)} m/s²`,
          ),
          line(
            "mech.worked_components",
            `uₓ = ${q(u)} cos ${q(deg, 1)}° = ${r(ux, "m/s")},　uᵧ = ${q(u)} sin ${q(deg, 1)}° = ${r(uy, "m/s")}`,
          ),
          line(
            "mech.worked_flight_time",
            `t = ${frac(`uᵧ + ${root("uᵧ² + 2gh")}`, "g")} = ${frac(`${q(uy)} + ${root(`${sq(q(uy))} + 2 × ${q(g)} × ${q(h)}`)}`, q(g))} = ${r(T, "s")}`,
            `h + u_y t − ½ g t² = 0 ⇒ t = (u_y + √(u_y² + 2gh)) / g = ${n(T)} s`,
          ),
          line(
            "mech.worked_range",
            `R = uₓt = ${q(ux)} × ${q(T)} = ${r(run.metrics.range, "m")}`,
            `R = uₓ t = ${n(run.metrics.range)} m`,
          ),
          line(
            "mech.worked_peak",
            `H = h + ${frac("uᵧ²", "2g")} = ${q(h)} + ${frac(sq(q(uy)), `2 × ${q(g)}`)} = ${r(run.metrics.peak_height, "m")}`,
          ),
          clock,
          line(
            "math.position",
            `x = ${q(ux)} × ${q(now.t)} = ${r(now.positions[s.bodies[0].id].x, "m")},　y = ${r(-now.positions[s.bodies[0].id].y, "m")}`,
          ),
        ],
      };
    }
    if (s.archetype === "pendulum") {
      const link = s.links.find((l) => l.type === "rope" || l.type === "rod")!,
        L = read(s, p, `links.${link.id}.length_m`),
        c = read(s, p, `links.${link.id}.damping`),
        deg = read(s, p, "params.release_angle"),
        omega = read(s, p, "params.angular_speed", 0),
        m = mass(s, p);
      const angle = now.scalars.angle_deg * RAD,
        speed = Math.abs(now.scalars.omega_rad_s * L);
      const lines: MathLine[] = [
        line("math.formula", `θ̈ + ${q(c)}θ̇ + ${frac("g", "L")} sin θ = 0`),
        given(
          `L = ${q(L)} m,　θ₀ = ${q(deg, 1)}°,　ω₀ = ${q(omega)} rad/s,　m = ${q(m)} kg,　g = ${q(g)} m/s²`,
        ),
        {
          ...line(
            "mech.worked_period",
            `T₀ ≈ 2π${root(frac("L", "g"))} = 2π${root(frac(q(L), q(g)))} = ${r(run.metrics.small_angle_period, "s")}`,
          ),
          note: "math.small_angle",
        },
      ];
      if (run.metrics.measured_period)
        lines.push(
          line(
            "math.measured_period",
            `T = ${r(run.metrics.measured_period, "s")}`,
          ),
        );
      if (
        omega === 0 &&
        c === 0 &&
        !run.events.some((event) => event.type === "rope_slack")
      ) {
        const bottom = Math.sqrt(2 * g * L * (1 - Math.cos(deg * RAD)));
        lines.push(
          line(
            "mech.worked_speed_bottom",
            `v = ${root("2gL(1 − cos θ₀)")} = ${root(`2 × ${q(g)} × ${q(L)} × (1 − cos ${q(deg, 1)}°)`)} = ${r(bottom, "m/s")}`,
          ),
        );
      }
      lines.push(
        clock,
        line(
          "math.angular_state",
          `θ = ${r(now.scalars.angle_deg, "°")},　v = L|ω| = ${q(L)} × ${q(Math.abs(now.scalars.omega_rad_s))} = ${r(speed, "m/s")}`,
        ),
        line(
          "math.tension",
          `T = m(g cos θ + ${frac("v²", "L")}) = ${q(m)}(${q(g)} cos ${q(angle / RAD, 1)}° + ${frac(sq(q(speed)), q(L))}) = ${r(now.scalars.tension, "N")}`,
        ),
      );
      return { key: "mech.worked_pendulum", note: "math.pendulum_note", lines };
    }
    if (s.archetype === "incline_block") {
      const sf = inclineOf(s)!,
        prefix = `surfaces.${sf.id}`,
        deg = read(s, p, prefix + ".angle_deg"),
        angle = deg * RAD,
        m = mass(s, p),
        muS = read(s, p, prefix + ".mu_s"),
        muK = read(s, p, prefix + ".mu_k"),
        F = read(s, p, "params.applied_force", 0),
        initialSpeed = read(s, p, "params.initial_speed", 0),
        k = read(s, p, "params.inertia_factor", 0);
      const rolls =
          k > 0 &&
          s.bodies[0].type === "ball" &&
          !run.warnings.includes("rolling_slips"),
        N = m * g * Math.cos(angle),
        drive = F - m * g * Math.sin(angle),
        first = run.states[0].scalars;
      const lines: MathLine[] = [
        line(
          "math.formula",
          rolls
            ? `m(1 + ${frac("I", "mr²")})a = F − mg sin θ`
            : "ma = F − mg sin θ − f",
        ),
        given(
          `m = ${q(m)} kg,　θ = ${q(deg, 1)}°,　F = ${q(F)} N,　μₛ = ${q(muS)},　μₖ = ${q(muK)},　u = ${q(initialSpeed)} m/s`,
        ),
        line(
          "mech.worked_normal",
          `N = mg cos θ = ${q(m)} × ${q(g)} cos ${q(deg, 1)}° = ${r(N, "N")}`,
        ),
      ];
      if (rolls) {
        const magnitude = Math.abs(first.a);
        lines.push(
          line(
            "mech.worked_acceleration",
            `a = ${frac("F − mg sin θ", "m(1 + I/mr²)")} = ${frac(`${q(F)} − ${q(m)} × ${q(g)} sin ${q(deg, 1)}°`, `${q(m)} × (1 + ${q(k)})`)} = ${r(first.a, "m/s²")}`,
            `a = (F − m g sin θ) / (m(1 + I/mr²)) = ${n(first.a)} m/s²; |a| = |F/m − g sin θ| / (1 + I/mr²) = ${n(magnitude)} m/s²`,
          ),
        );
      } else {
        lines.push({
          ...line(
            "mech.worked_friction_check",
            `|F − mg sin θ| = ${q(Math.abs(drive))} N　${Math.abs(drive) <= muS * N ? "≤" : ">"}　μₛN = ${q(muS)} × ${q(N)} = ${r(muS * N, "N")}`,
          ),
          note: "math.friction_note",
        });
        lines.push(
          line(
            "mech.worked_acceleration",
            `a = ${frac("F − mg sin θ − f", "m")} = ${frac(`${q(drive)} − (${q(first.friction)})`, q(m))} = ${r(first.a, "m/s²")}`,
          ),
        );
      }
      lines.push(
        clock,
        line(
          "math.motion",
          `a = ${r(now.scalars.a, "m/s²")},　v = ${r(now.scalars.v, "m/s")},　q = ${r(now.scalars.q, "m")}`,
        ),
      );
      const bottom = run.events.find((e) => e.type === "bottom_contact");
      if (bottom)
        lines.push(
          line("mech.worked_time_to_end", `t = ${r(bottom.time, "s")}`),
        );
      return { key: "mech.worked_incline", note: "math.incline_note", lines };
    }
    if (s.archetype === "spring_mass") {
      const link = s.links.find((l) => l.type === "spring")!,
        prefix = `links.${link.id}`,
        k = read(s, p, prefix + ".k"),
        c = read(s, p, prefix + ".damping"),
        m = mass(s, p),
        alpha = c / (2 * m),
        omega = Math.sqrt(k / m),
        x = now.scalars.stretch,
        speed = now.scalars.speed;
      const damped = omega * omega - alpha * alpha,
        vertical = read(s, p, "params.vertical", 0) !== 0;
      const lines: MathLine[] = [
        line("math.formula", "mẍ + cẋ + k(x − xₑ) = 0"),
        given(
          `m = ${q(m)} kg,　k = ${q(k)} N/m,　c = ${q(c)} N·s/m,　x₀ = ${q(read(s, p, "params.initial_stretch"))} m,　u = ${q(read(s, p, "params.initial_speed", 0))} m/s`,
        ),
        line(
          "math.equilibrium",
          `xₑ = ${vertical ? frac("mg", "k") : "0"} = ${r(run.metrics.equilibrium, "m")}`,
        ),
        line(
          "math.frequency",
          `ω₀ = ${root(frac("k", "m"))} = ${root(frac(q(k), q(m)))} = ${r(omega, "rad/s")},　α = ${frac("c", "2m")} = ${r(alpha, "s⁻¹")}`,
        ),
      ];
      if (damped > 1e-10)
        lines.push(
          line(
            "mech.worked_period",
            `T = ${frac("2π", root("ω₀² − α²"))} = ${r((2 * Math.PI) / Math.sqrt(damped), "s")}`,
          ),
        );
      else
        lines.push(
          line(
            "math.damping",
            `α² ${Math.abs(damped) < 1e-10 ? "=" : ">"} ω₀²`,
          ),
        );
      lines.push(
        clock,
        line("math.motion", `x = ${r(x, "m")},　v = ${r(speed, "m/s")}`),
        line(
          "math.spring_force",
          `F = −kx − cv = −${q(k)} × (${q(x)}) − ${q(c)} × (${q(speed)}) = ${r(now.scalars.spring_force, "N")}`,
        ),
      );
      return {
        key: "math.spring_mass",
        note: damped > 1e-10 ? "math.spring_note" : "math.no_oscillation",
        lines,
      };
    }
    if (["atwood", "table_pulley", "incline_pulley"].includes(s.archetype)) {
      const [b1, b2] = s.bodies,
        m1 = mass(s, p, b1.id),
        m2 = mass(s, p, b2.id),
        pulley = s.pulleys[0],
        M = pulley.mass ? read(s, p, `pulleys.${pulley.id}.mass`) : 0,
        atwood = s.archetype === "atwood",
        sf = inclineOf(s) ?? s.surfaces.find((sf) => sf.id === b1.on_surface),
        deg =
          s.archetype === "incline_pulley"
            ? read(s, p, `surfaces.${sf!.id}.angle_deg`)
            : 0,
        drive = g * (m2 - m1 * (atwood ? 1 : Math.sin(deg * RAD))),
        first = run.states[0].scalars,
        total = m1 + m2 + M / 2;
      if (!Number.isFinite(first.a)) return null;
      return {
        key: "math." + s.archetype,
        note: "math.pulley_note",
        lines: [
          line(
            "math.formula",
            `(m₁ + m₂ + ${frac("M", "2")})a = ${atwood ? "(m₂ − m₁)g" : "m₂g − m₁g sin θ − f"}`,
          ),
          given(
            `m₁ = ${q(m1)} kg,　m₂ = ${q(m2)} kg,　M = ${q(M)} kg,　g = ${q(g)} m/s²${atwood ? "" : `,　θ = ${q(deg, 1)}°`}`,
          ),
          line(
            "math.driving_force",
            `F = ${atwood ? "(m₂ − m₁)g" : "m₂g − m₁g sin θ"} = ${r(drive, "N")}`,
          ),
          line(
            "mech.worked_acceleration",
            `a = ${frac("F − f", "m₁ + m₂ + M/2")} = ${frac(`${q(drive)} − (${q(first.friction)})`, q(total))} = ${r(first.a, "m/s²")}`,
          ),
          clock,
          line(
            "math.motion",
            `a = ${r(now.scalars.a, "m/s²")},　v = ${r(now.scalars.v, "m/s")}`,
          ),
          line(
            "math.tension",
            `T₂ = m₂(g − a) = ${q(m2)} × (${q(g)} − (${q(now.scalars.a)})) = ${r(now.scalars.T2, "N")},　T₁ = T₂ − ${frac("Ma", "2")} = ${r(now.scalars.T1, "N")}`,
          ),
        ],
      };
    }
    if (s.archetype === "collision_1d") {
      const [b1, b2] = s.bodies,
        m1 = mass(s, p, b1.id),
        m2 = mass(s, p, b2.id),
        u1 = read(s, p, `bodies.${b1.id}.initial.velocity.x`),
        u2 = read(s, p, `bodies.${b2.id}.initial.velocity.x`),
        e = read(s, p, "params.restitution"),
        v1 = run.metrics.v1_after,
        v2 = run.metrics.v2_after;
      const lines: MathLine[] = [
        line(
          "math.formula",
          `m₁u₁ + m₂u₂ = m₁v₁ + m₂v₂,　e = ${frac("v₂ − v₁", "u₁ − u₂")}`,
        ),
        given(
          `m₁ = ${q(m1)} kg,　m₂ = ${q(m2)} kg,　u₁ = ${q(u1)} m/s,　u₂ = ${q(u2)} m/s,　e = ${q(e)}`,
        ),
      ];
      if (run.events.some((event) => event.type === "collision"))
        lines.push(
          line(
            "math.after_collision",
            `v₁ = ${frac("m₁u₁ + m₂u₂ − m₂e(u₁ − u₂)", "m₁ + m₂")} = ${r(v1, "m/s")},　v₂ = ${frac("m₁u₁ + m₂u₂ + m₁e(u₁ − u₂)", "m₁ + m₂")} = ${r(v2, "m/s")}`,
          ),
          line(
            "math.momentum",
            `p = ${q(m1)} × (${q(u1)}) + ${q(m2)} × (${q(u2)}) = ${r(m1 * u1 + m2 * u2, "kg·m/s")}`,
          ),
        );
      else
        lines.push({
          key: "math.after_collision",
          text: "",
          note: "math.no_contact",
        });
      lines.push(
        clock,
        line(
          "math.motion",
          `v₁ = ${r(now.velocities[b1.id].x, "m/s")},　v₂ = ${r(now.velocities[b2.id].x, "m/s")}`,
        ),
      );
      return { key: "math.collision", note: "math.collision_note", lines };
    }
  } catch {
    return null;
  }
  return null;
}
