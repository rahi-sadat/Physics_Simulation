# Mechanics stage diagnosis on synthetic images (2026-11-17)

**Synthetic only.** Every number below comes from the 120-image validation split
of the generator corpus `data/generated_mechanics/m4-r1-20261113-v4` (seed 42,
same template families as training). It measures which pipeline stage each
image reaches and why it stops. It is not accuracy on real textbook diagrams,
and no checkpoint was promoted.

Produced by `python -m backend.tools.mechanics.diagnose_synthetic` (commands in
[synthetic-training.md](synthetic-training.md)). Two detector inputs are used:

- **model**: the experimental checkpoint `models/mechanics-synthetic-20261113.pt`
  at the application defaults (640 px, confidence 0.25), with the generator's
  printed label strings as oracle OCR so association runs without the OCR engines.
- **gold**: the dataset's own label boxes as a controlled detector (same oracle
  OCR), which isolates perception, association and archetype failures from
  detector misses.

Stage columns count images: *Detect* = at least one detection; *Geometry* = at
least one measured body; *Associate* = at least one accepted label assignment;
*Archetype* = the expected archetype was chosen; *Validate* = that archetype
passed physical validation (provenance `partial` or `extracted`); *Tentative* =
the result is a flagged tentative interpretation (counted inside *Validate*).

## Before (commit beedfb4, baseline)

### Model boxes

| Archetype | Images | Detect | Geometry | Associate | Archetype | Validate | Tentative | Most common contradictions for the expected archetype |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| projectile | 13 | 13 | 13 | 13 | 4 | 1 | 0 | a landing reference was measured (8); a projectile body was measured (2); solver supports one moving body (1) |
| incline_block | 13 | 13 | 13 | 13 | 11 | 0 | 0 | the moving body contacts an incline (2) |
| pendulum | 16 | 16 | 16 | 15 | 8 | 0 | 0 | one measured link connects bob and fixed pivot (8) |
| spring_mass | 19 | 19 | 18 | 18 | 14 | 0 | 0 | one spring connects the moving body (2); no additional device constrains the spring mass (2); solver supports one moving body (1) |
| atwood | 18 | 18 | 18 | 18 | 18 | 0 | 0 | none |
| table_pulley | 12 | 12 | 12 | 12 | 7 | 0 | 0 | one body contacts a horizontal table and the other hangs (5); solver supports two moving bodies (1); one rope connects both bodies (1) |
| incline_pulley | 17 | 17 | 17 | 17 | 13 | 0 | 0 | one body contacts an incline and the other hangs (3); one rope connects both bodies (2); both bodies share one mechanical link (2) |
| collision_1d | 12 | 12 | 12 | 12 | 1 | 0 | 0 | both bodies contact the same horizontal surface (11); solver supports two moving bodies (3) |
| **total** | **120** | 120 | 119 | 118 | **76** | **1** | 0 | |

### Gold boxes

| Archetype | Images | Detect | Geometry | Associate | Archetype | Validate | Tentative | Most common contradictions for the expected archetype |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| projectile | 13 | 13 | 13 | 13 | 13 | 0 | 0 | none |
| incline_block | 13 | 13 | 13 | 13 | 13 | 0 | 0 | none |
| pendulum | 16 | 16 | 16 | 16 | 16 | 0 | 0 | none |
| spring_mass | 19 | 19 | 19 | 19 | 15 | 0 | 0 | none |
| atwood | 18 | 18 | 18 | 18 | 18 | 0 | 0 | none |
| table_pulley | 12 | 12 | 12 | 12 | 12 | 0 | 0 | none |
| incline_pulley | 17 | 17 | 17 | 17 | 14 | 0 | 0 | one body contacts an incline and the other hangs (3) |
| collision_1d | 12 | 12 | 12 | 12 | 12 | 0 | 0 | none |
| **total** | **120** | 120 | 120 | 120 | **113** | **0** | 0 | |

### What stopped the baseline

- **Every image validated as unsupported** because each synthetic diagram draws
  an unlabelled weight arrow (`mg`) on the body, and any drawn force without a
  readable role blocked the solver (`unsupported_applied_force`, 120/120).
- With model boxes the detector missed the **floor** (recall 0.14) in most
  collision (11/12) and projectile (8/13) images, and the **pivot** (recall 0.0)
  in 8/16 pendulum images; those templates had a hard requirement for each.
- **Mirrored geometry**: half of the corpus is mirrored, so inclines rise to the
  left (`unsupported_incline_orientation`, 9/13 incline and 10/17 incline-pulley
  images), projectiles launch leftward (`invalid_launch`, 8/13) and some spring
  supports sit to the right (`unsupported_spring_orientation`, 4/19). These are
  solver limits recorded in perception.md, not detector failures.
- `mask_unmeasured` on rotated blocks (incline, 6-10 images) degrades sprite
  cut-outs but does not block the archetype.

## After Phase 1 and 2 (branch `interactive-mechanics`)

Changes measured here: tentative interpretation of missing evidence,
pixel recovery of pivot and floor, and the unlabelled gravity-aligned arrow
treated as an assumed weight. Same images, same checkpoint, same protocol.

### Model boxes

| Archetype | Images | Detect | Geometry | Associate | Archetype | Validate | Tentative | Most common contradictions for the expected archetype |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| projectile | 13 | 13 | 13 | 13 | 12 | 5 | 2 | a projectile body was measured (2); solver supports one moving body (1) |
| incline_block | 13 | 13 | 13 | 13 | 13 | 4 | 2 | none |
| pendulum | 16 | 16 | 16 | 16 | 16 | 14 | 9 | none |
| spring_mass | 19 | 19 | 18 | 18 | 14 | 14 | 0 | one spring connects the moving body (2); no additional device constrains the spring mass (2); solver supports one moving body (1) |
| atwood | 18 | 18 | 18 | 18 | 18 | 18 | 0 | none |
| table_pulley | 12 | 12 | 12 | 12 | 10 | 10 | 0 | one body contacts a horizontal table and the other hangs (2); solver supports two moving bodies (1); one rope connects both bodies (1) |
| incline_pulley | 17 | 17 | 17 | 17 | 15 | 7 | 2 | one rope connects both bodies (2); both bodies share one mechanical link (2); one body contacts an incline and the other hangs (1) |
| collision_1d | 12 | 12 | 12 | 12 | 10 | 10 | 0 | solver supports two moving bodies (2); both bodies contact the same horizontal surface (2) |
| **total** | **120** | 120 | 119 | 119 | **108** | **82** | 15 | |

### Gold boxes

| Archetype | Images | Detect | Geometry | Associate | Archetype | Validate | Tentative | Most common contradictions for the expected archetype |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| projectile | 13 | 13 | 13 | 13 | 13 | 5 | 0 | none |
| incline_block | 13 | 13 | 13 | 13 | 13 | 4 | 0 | none |
| pendulum | 16 | 16 | 16 | 16 | 16 | 16 | 0 | none |
| spring_mass | 19 | 19 | 19 | 19 | 15 | 15 | 0 | none |
| atwood | 18 | 18 | 18 | 18 | 18 | 18 | 0 | none |
| table_pulley | 12 | 12 | 12 | 12 | 12 | 12 | 0 | none |
| incline_pulley | 17 | 17 | 17 | 17 | 17 | 7 | 3 | none |
| collision_1d | 12 | 12 | 12 | 12 | 12 | 12 | 0 | none |
| **total** | **120** | 120 | 120 | 120 | **116** | **89** | 3 | |

### What still stops images after Phase 2

- **Mirrored geometry** (29 images with model boxes, 31 with gold): left-rising
  inclines, leftward launches and right-hand spring supports remain outside the
  scalar solvers' orientation conventions. This is the single largest remaining
  lever; it needs a direction convention through perception, layout, the incline
  and pulley solvers and the drag handles (see [coverage-design.md](coverage-design.md)).
- **Table-pulley and incline-pulley systems with a missed floor or incline**
  stay unsupported by design: nothing may invent a surface for a pulley system,
  and an Atwood reading is rejected when a measured rope leg is not vertical.
- `floor_recovered` appears on 68 of 120 model-box images (floor recall is
  0.14). Where the detector missed a real floor this is the intended recovery;
  where the hatching belongs to a missed ceiling or wall it is spurious. The two
  cases were not counted separately. Every recovered floor is flagged and keeps
  provenance `partial`; it did not change any expected archetype in this split.
- Spring images with `attachment_unreached` / `unknown_type` (2) and
  `unsupported_spring_orientation` (3) need the orientation work above or manual
  repair.

Both "after" tables were re-run on the final branch code (after the renderer,
interaction and UI commits, which do not touch the backend) and reproduced the
same counts exactly.

## After the direction convention and evidence fixes (2026-11-18)

Same 120 synthetic validation images, same checkpoint and oracle OCR. Two
columns were added: **Simulates** runs every scene through the browser's own
TypeScript solver (the scene must produce a run, not only pass backend
validation), and **Moves** counts runs in which a body actually moves without
any input. Changes measured here:

- mirrored (left-facing) systems solve in the right-facing frame
  (`params.direction = -1`), instead of being rejected;
- the incline a body rests on defines the slope frame, not the first
  incline-like line;
- rival class readings of one drawn shape (bob/pulley, block/cart, partial
  boxes of one rotated block) are resolved into one object;
- a rope, rod or spring box that stops short of a body is extended only along
  measured ink that reaches it; each unexplained ground hatching can recover its
  own floor line;
- a body resting on a support line keeps a measured outline;
- OCR values outside a quantity's physical range stay unplaced; legend values
  named m1/m2/v1/v2 go to the bodies left to right as visible assumptions;
- a collision body with a drawn velocity arrow but no printed speed gets an
  assumed 1 m/s along the arrow; collision bodies keep their own height.

### Model boxes (experimental checkpoint)

| Archetype | Images | Archetype | Validate | Simulates | Moves | Tentative |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| projectile | 13 | 13 | 13 | 13 | 13 | 2 |
| incline_block | 13 | 13 | 13 | 13 | 13 | 0 |
| pendulum | 16 | 16 | 15 | 15 | 15 | 10 |
| spring_mass | 19 | 17 | 17 | 17 | 17 | 0 |
| atwood | 18 | 18 | 18 | 18 | 11 | 0 |
| table_pulley | 12 | 12 | 12 | 12 | 12 | 0 |
| incline_pulley | 17 | 16 | 16 | 16 | 16 | 0 |
| collision_1d | 12 | 11 | 11 | 11 | 11 | 0 |
| **total** | **120** | 116 | 115 | **115** | **108** | 12 |

### Dataset label boxes (controlled detector)

| Archetype | Images | Archetype | Validate | Simulates | Moves | Tentative |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| projectile | 13 | 13 | 13 | 13 | 13 | 0 |
| incline_block | 13 | 13 | 13 | 13 | 13 | 0 |
| pendulum | 16 | 16 | 16 | 16 | 16 | 0 |
| spring_mass | 19 | 19 | 19 | 19 | 18 | 0 |
| atwood | 18 | 18 | 18 | 18 | 11 | 0 |
| table_pulley | 12 | 12 | 12 | 12 | 12 | 0 |
| incline_pulley | 17 | 17 | 17 | 17 | 17 | 0 |
| collision_1d | 12 | 12 | 12 | 12 | 12 | 0 |
| **total** | **120** | 120 | 120 | **120** | **112** | 0 |

Not moving is not always a failure: 7 Atwood machines have equal masses
(often both assumed 1 kg) and are in true equilibrium, and one spring starts at
rest at its equilibrium. They can be set moving by dragging and throwing.
The remaining model-box losses are detector misses (a spring not detected, a
rope or contact the detector did not find).

### Per-image detail

Raw JSON reports with per-image stage flags, detected classes, reasons and
hypotheses are kept outside Git under `.cache/interactive/` (`diag-before-*.json`,
`diag-after1-*.json`, `diag-final-*.json`, `diag-v4-*.json`). Rerun the commands in synthetic-training.md to reproduce.

## Owner-600 detector and always-simulate mode (2026-11-18)

The installed detector is now the owner-600 synthetic fine-tune (see
[synthetic-training.md](synthetic-training.md)). The product default is
always-simulate ([perception.md](perception.md)); the tool reports it with
`--strict` off and adds a **Forced** column: scenes that simulate only because
completion added assumed parts. Pass `--strict` for the earlier behaviour.

| Corpus (synthetic validation split) | Mode | Expected template | Simulates | Moves |
| --- | --- | ---: | ---: | ---: |
| Owner archive, 77 images, no OCR | strict | 73 | — | — |
| Owner archive, 77 images, no OCR | always | 77 | 77 | 77 |
| Generator m4, 120 images, oracle OCR | strict | 92 | — | — |
| Generator m4, 120 images, oracle OCR | always | 105 | 119 | 117 |

"Simulates" requires the browser's TypeScript solver to accept the scene. The
m4 always-mode run was measured before the spring minimum-length fix; the one
remaining solver refusal was that spring. An "expected template" in always mode
can still be a wrong guess for the drawing; the scene is then simulated with the
assumptions listed, which is what the owner asked for, not a recognition result.
Real textbook accuracy is unmeasured.
