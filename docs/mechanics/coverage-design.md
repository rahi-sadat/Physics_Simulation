# Coverage beyond the eight templates: design proposal (not implemented)

Status: **proposal for review**. Nothing in this document is implemented. It
records how the mechanics domain could simulate diagrams that are not one of the
eight scalar templates, what that would cost, and what the scene schema needs.

## Where the current design stops

Recognition ends in `archetypes.match`, which must name one of eight templates.
Each template is a hand-written closed-form or 1-D solver in
`frontend/src/domains/mechanics/archetypes/` with its own layout, handles and
regime text. That design gives exact, explainable motion, but every new
arrangement needs a new template, a new matcher, new handles and new tests.

The synthetic diagnosis ([diagnosis.md](diagnosis.md)) shows two kinds of
failure that more templates would not fix:

- **Orientation conventions**: mirrored diagrams (left-rising inclines, leftward
  launches, right-hand spring supports) are about a quarter of the synthetic
  validation split and are rejected by the scalar solvers, not by recognition.
- **Composition**: a block on an incline with a spring, two pulleys, a cart with
  a hanging mass on a ramp, a double pendulum. Each is a small combination of
  parts the pipeline already measures (bodies, surfaces, ropes, rods, springs,
  pulleys), but none matches exactly one template.

## Step 1 (small): a direction convention for existing templates — implemented 2026-11-18

Before any engine work, carry a signed horizontal direction through the
templates that assume "rightwards":

- perception records `direction = ±1` per incline, launch and spring axis from
  the measured geometry instead of rejecting the negative case;
- solvers work in the mirrored frame and layout mirrors back into native pixels;
- drag handles use the same sign; bindings keep their positive ranges.

Implemented as `frontend/src/domains/mechanics/mirror.ts` (a mirrored scene is
reflected into the right-facing frame, solved unchanged, and reflected back)
with `params.direction = -1` set by perception, and five authored mirrored
fixtures. Effort estimate was 3 to 5 days. Expected
effect on the synthetic split: most of the ~30 mirrored images that now stop at
validation. No schema change: `direction` fits in existing `params` as an
assumed-free geometry Value (`unit "1"`), like the existing `vertical` flag.

## Step 2 (large): a bodies-and-joints sandbox

Compile the measured scene graph into a small 2-D rigid-body model and step it,
instead of matching a template.

| Scene part | Sandbox element |
| --- | --- |
| block, cart, ball, bob | rigid body (box or circle) with mass, from the measured mask |
| floor, incline, wall | static segment; friction from `mu_s`/`mu_k` |
| ceiling + pivot | static anchor |
| rod | distance constraint (rigid) |
| rope | distance constraint that only acts in tension; over a pulley, a pulley constraint |
| spring | spring-damper with `k`, rest length and damping |
| pulley | fixed or massive wheel; rope length conserved across it |
| drawn force with magnitude | constant applied force |

Library options (all must run offline in the browser, no network):

- **Write a minimal constraint solver** (sequential impulses or position-based
  dynamics) specialised to these joints: about 1,500 to 2,500 lines of TypeScript,
  fully under our control, deterministic, easy to keep in SI units.
- **Planck.js** (a Box2D port, MIT): mature contacts, joints and pulleys; needs
  SI scaling care, deterministic stepping configuration, and a vendored copy.
- **Rapier (WASM)**: fast and deterministic, but a larger WASM bundle and a
  heavier build change for this repository.

Recommendation: Planck.js for a prototype, kept behind a `sandbox` archetype so
the eight exact templates stay authoritative where they apply (the sandbox is
used only when no template matches, and its result is always `partial`).

What the sandbox changes elsewhere:

- **Recognition**: `match` gains an outcome "compilable but no template": every
  body, link and surface was measured and every link end reaches an object.
  Missing-versus-conflicting classification still applies; conflicts stay
  unsupported.
- **Rendering**: the renderer already moves source sprites from per-body anchor
  and rotation. The sandbox supplies those per frame, so frame-zero checks and
  background reconstruction are unchanged.
- **Interaction**: handles become generic: drag any dynamic body; the solver
  resolves the constraint (a mouse joint). Release velocity carries over.
- **Explanations and readouts**: closed-form metrics (period, range) are not
  available; readouts become sampled energy, momentum and constraint forces.
  Regime text must say "numerical simulation", and energy drift must be shown.

Effort estimate: 3 to 5 weeks for one engineer, including determinism tests,
an energy-drift budget per scene, browser tests for at least ten composed
synthetic scenes, and documentation. The generator would need composed
templates too, so detector and perception can be exercised on them.

## Schema needs

Scene v1 can describe most sandbox inputs already. Additions, as a v2 schema
with an explicit v1 migration:

- `archetype: "sandbox"` with `meta.solver: "template" | "sandbox"`.
- `links[].type`: add `"pulley_rope"` with an ordered `via: [pulley ids]`
  instead of the inferred single-pulley route.
- `bodies[].shape`: `"box" | "circle" | "polygon"` and an optional measured
  moment of inertia Value (`kg*m^2`, assumed by default).
- `surfaces[].static: true` and an optional `restitution` Value.
- `constraints[]`: typed joints (`pivot`, `distance`, `prismatic`) with
  endpoints in native pixels, alongside the existing `after_velocity` check.
- `frame.direction` or per-object direction for step 1, if it is not stored in
  `params`.

All new Values keep the existing `status/source/confidence` provenance, and
assumed defaults stay `assumed/prior` and visible.

## Risks

- Numerical results are not exact; tests must compare against the closed-form
  templates where both apply (pendulum, incline, Atwood) within stated tolerances.
- More scenes "move" without being correct; the tentative and partial labelling
  must stay strict, and the UI must keep showing what was assumed.
- Real textbook diagrams remain unmeasured. None of this changes the need for
  reviewed real data before any accuracy claim.

## Decision needed from the owner

1. Step 1 is done; see [diagnosis.md](diagnosis.md) for its measured effect.
2. Choose between a minimal in-house solver and Planck.js for step 2, or defer it.
