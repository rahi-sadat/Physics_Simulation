# Mechanics image analysis (M5)

Choose Mechanics and upload PNG, JPEG or WebP. The job reports received,
preprocess, detect, text, geometry, associate, archetype, validate and done. Native
partial boxes and raw text appear while the job runs. Cancel, replacement,
fixture/import, editing or leaving the domain invalidates pending results.
Circuit remains the default domain. `auto` remains an unimplemented interface;
the routes reject it with the existing `unknown_domain` HTTP 400.

The independent checkpoint must have the exact ordered classes in
`data/mechanics_class_schema.yaml`. The yolo26s checkpoint (2026-11-21, 960 px,
synthetic + 60 CVAT images) is bundled through Git LFS at `models/mechanics.pt`,
and the shared `config.local.yaml` selects it. Set
`MECHANICS_MODEL` to use another compatible local `.pt` path. No model
is downloaded by analysis. Do not use circuit weights or promote the M4 one-epoch
smoke as a useful detector. Missing, incompatible or unreadable weights produce
an explicit `weights_unavailable` unsupported scene with its source image.
Fixtures and manual authoring continue to work. Doctor verifies all six required
runtime files, including the mechanics checkpoint, against the model manifest.
Matching hashes establish file integrity, not recognition accuracy.

`POST /api/analyze` and `/api/analyze/start` accept `domain=mechanics`; polling
and deletion reuse the existing job routes. The result contains domain,
provenance, scene, reason, source_image, warnings, diagnostics, style_estimate
and timings. It contains no circuit netlist, solution or demonstration.
Unexecuted timings are null. Engine time excludes service-queue time; job elapsed
time includes it. Model inference is cooperatively cancellable before/after the
native call, not interruptible during it.

The source_image is the actual raster after shared decoding, orientation and size
limiting. Mechanics retains those pixels and dimensions: shared perspective/ruling
modifications are not applied without an inverse coordinate-transform contract.
Coarse figure proposals are layout evidence only. All detections, measurements and
relationships use native pixels. The controller validates dimensions before drawing
partial boxes. Complete results are schema-validated in Python and TypeScript.
Partial/unsupported results open Fix interpretation; Explore and Advanced authoring
remain explicitly available. Circuit preprocessing is unchanged.

The pipeline measures ink lines, circles, masked skeletons, spring coils,
pendulum geometry, trajectory tangents and dimension scale. It extracts native
body polygons and static-line repairs. The label grammar handles SI units,
English/Bangla/subscript digits and raw OCR alternatives; a bare m/M/g is a
name, and an unowned number stays in Unplaced Values. Hungarian assignment is
typed and distance-limited. Mechanics ranks the shared local engines' **raw**
readings independently of circuit OCR semantics. Confident conflicts and ambiguous
body ownership remain unresolved. OCR confidence and geometric rule scores are not
calibrated accuracy estimates. The Bengali unit table and UI need native review.

Printed angles override geometry with an angle_mismatch warning above five
degrees. Candidate contacts within 12 native pixels and alternative link owners
are scored against physical constraints. A masked incline is fitted from all
collinear ink support, so an uninterrupted parallel rope need not replace its
two visible edge pieces. Every alternative is diagnostic evidence, not certainty.
Body box masks, inferred pulley wrapping and unsupported arrangements remain
explicit. Unknown objects are retained for editing and block simulation.

Since 2026-11-17 each failed template requirement is classified as *missing*
evidence (with a named assumption) or *conflicting* evidence in `archetypes.py`.
When no template is contradiction-free but exactly one best template lacks only
assumable evidence, the result is a **tentative** interpretation: the assumptions
are materialised visibly (`pivot_assumed`, `floor_assumed`, `contact_assumed`,
`launch_angle_assumed`, `launch_height_assumed`, `body_class_assumed`), provenance
is `partial`, readiness is `needs_review` and the UI lists them. Conflicting
evidence, ties and gaps that nothing may assume (a missing spring, pulley, rope,
second mass, or the table/incline of a pulley system) stay unsupported.
`recovery.py` may add a pivot or floor recovered from measured ink, tagged
`source: recovered` with its own warning. An unlabelled arrow from a body that is
aligned with gravity is treated as that body's assumed weight
(`force_role_assumed`). `diagnostics.recognition.summary` states which recognizer
ran, the checkpoint state and any fallback reason.

Since 2026-11-18 a left-facing system (slope rising to the left, leftward
launch, spring held on the right, pulley at the table's left edge) is the same
template mirrored: inclines are stored foot-first with a positive angle and
`params.direction = -1` is recorded; the browser solves it in the right-facing
frame and reflects the motion back. Rival readings of one drawn shape are
resolved in `competition.py`; `recovery.py` also extends a short link box along
ink that reaches a body and recovers a floor line per unexplained hatch.
Readings outside a quantity's physical range stay unplaced, and m1/m2/v1/v2
legend values are assigned left to right as assumptions.

**Always simulate (owner policy, 2026-11-18, default on).** When recognition
leaves a scene unsupported, `completion.py` picks the template that best fits the
measured evidence and completes it with assumed parts: an assumed pivot and rod,
spring and support, 30° incline, floor or table, pulley and rope, or a second
body; extra bodies and links are set aside and unknown readings become plain
labels. Every constructed object id starts with `assumed_`, is drawn dashed and
labelled "assumed" in the canvas (never cut from the image), and every step adds
a warning listed in the UI. Invalid or unread values become their assumed
defaults; two unread Atwood masses become 1 kg and 2 kg (larger drawn body
heavier); a spring without a printed scale is taken as 0.75 m drawn. If no
template can be completed consistently, the main body is simulated as a
projectile under gravity. Provenance is `partial`, never `extracted`. Pass
`always_simulate: False` in the analysis options (or set it in the `mechanics`
config) for the strict behaviour below, which the evaluation tools use.

No-archetype results are unsupported with a reason (strict mode). A recognized arrangement
with invalid physical inputs also remains unsupported and withholds simulation;
its objects/archetype are retained for repair. Supported scenes with priors or
unresolved parts are partial. Extracted requires all required Values to be read
or measured and no unresolved warning. Producing a simulation never establishes
correctness. Use the [authoring guide](authoring.md) to repair the scene.

Limits include one initial figure, one pulley, inclines rising either way,
horizontal springs held on either side (vertical springs hang from above), and the existing eight scalar solver models.
Spring floors are ideal frictionless guides, not continuing contact constraints;
projectile launch surfaces are not continuing contacts. Arbitrary drawn forces
are retained but currently require manual repair to a supported arrangement.
Rope wrapping is inferred and badged. Default scale, rest states, masses and
friction can substantially change the resulting trajectory. A schema-valid
scene is not independent physical validation. Preview masks may degrade frame-0
matching; the existing strict renderer checks and fallback remain unchanged.

Figure splitting uses the shared gutter helper. For two-panel collisions, only
the left panel supplies initial conditions. Readable right-panel body speeds
become after_velocity checks for the existing browser solver. Body mapping is
assumed left-to-right and must be reviewed; this is not identity recognition.
Missing after labels receive collision_check_unmeasured. All source pixels,
detector boxes and panel bounds remain available in the result diagnostics.

To save a correction, check the consent box and press Save correction. The box
starts unchecked and resets on replacement/unmount/save. The endpoint rejects
requests without explicit opt_in and mismatched scene/image dimensions. It
stores native PNG, scene JSON and consent metadata below ignored
`data/corrections/mechanics/`. These are unreviewed corrections, not HUMAN gold.
Nothing is automatically sent to a provider, put in training or persisted by
ordinary upload. The existing optional label reader requires explicit per-upload
consent and server configuration; local-only behavior is the default.

## Evidence and compilation contracts

`understanding.py` proposes figure regions before recognition. The independent
detector and shared OCR execution retain their existing jobs, cancellation and
offline model behavior. `ocr.py` performs mechanics candidate fusion; `labels.py`
normalizes supported units/digits without assigning units to arbitrary numbers.
`relationships.py` requires measured trace points to reach body boundaries.
`archetypes.py` ranks topology requirements and contradictions for all eight models;
moving-object counts remain solver capability limits, not sufficient evidence.

`parameters.py` remaps observed speeds to authoritative solver paths after topology
resolution: launch speed for projectiles, scalar initial speed for incline/spring/
pulley systems, and per-body signed velocity for collisions. Annotation ownership
and binding labels follow the same paths. Coupled speed conflicts remain unresolved.
The existing calibration and SI Value provenance remain explicit.

`evidence.py` provides a typed diagnostic representation outside the portable v1
scene: native image/regions, source detection identities, measurements, raw OCR and
alternatives/engines, candidate relationships, hypotheses/contradictions, unassigned
labels, unresolved attachments, assumptions and warnings. Relation states distinguish
supported, candidate, assumed and unresolved evidence. Inferred rope wraps remain
assumptions. `readiness.py` returns actionable issues separately from structural
scene validity and solver support. The UI recomputes readiness after repairs.

The mechanics-only optional `figure_region` form field accepts four native image
coordinates. The main route validates bounds and wraps the selected mechanics
domain in a request-local options adapter; shared circuit analysis is unchanged.
Circuit requests ignore this mechanics field. No global domain option is mutated.

## Reproduce evaluation

With the workspace environment active:

```powershell
python -m pytest backend/tests/mechanics -q
python -m circuit_sim.backend.tests.mechanics.perception_probe
python -m backend.tools.mechanics.eval_end_to_end --out .cache/frozen-end-to-end.json
# From frontend, after npm ci and npm run build:
npx.cmd playwright test browser-tests/mechanics-analysis.spec.ts
```

The probe supplies only detector boxes and actual printed OCR strings from ten
M2 QA fixtures; geometry, association and archetypes execute normally. It is
synthetic, not real accuracy, not held out, and not an evaluation of the model or
OCR. It reports failures and assumptions along with successes. The browser file
starts an isolated loopback API with the same test-owned providers and deliberate
stage delays; no production environment flag or HTTP endpoint enables a stub.

The frozen evaluator requires the M4 HUMAN review/hash contract. Printed and
handwritten partitions are separate, with all metrics null when empty. It
matches scene objects by compatible type/native geometry; IDs have no semantic
meaning. Detector recall uses reviewed YOLO labels at IoU .5 and confidence .25;
missing label support remains null. Scene correspondence permits IoU .2 for
thin measured geometry; point supports must be within 12 px. Attachment accuracy
includes link endpoints and body contact relationships. Parameter correctness
requires exact SI text numbers/units, or geometry angles within three degrees;
missing/assumed Values count as incorrect even when numerically equal. This
strict metric also covers required scale, initial state and physical inputs.

Trajectory evaluation invokes the unchanged TypeScript solvers through pinned
tsx, with 121 equal-time samples over at most five seconds. Compare physical
displacements from each initial position within .05 m, with capped end times
within .02 s. This explicit protocol is separate from simulation_produced. It
does not compare rendered pixels or provide a perceptual accuracy guarantee.
Install the pinned frontend dependencies before evaluating trajectories. Gold
whose own solver fails causes an evaluation error, not a fabricated score.

Current measured gates and limitations are in [status.md](status.md). No reviewed
real set or useful production mechanics checkpoint was created in M5. HUMAN:
independently author/review and freeze real scenes, review real object labels and
licences, run adequate training/evaluation, and review Bangla and real devices.
