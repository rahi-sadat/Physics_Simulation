# Synthetic mechanics dataset v2 (2026-11-20)

Replaces the earlier generator (`backend/tools/mechanics/make_synthetic.py`, removed),
whose label boxes were partly estimated (e.g. text width = characters × 14 px) and
whose detector failed on real diagrams. Scope, at the owner's request: **projectile
motion, simple pendulum and inclined plane** only.

## What makes the boxes exact

`backend/tools/mechanics/synth/` draws every object (ball, rope, label, arrow, …)
inside its own canvas *element*. Each element is painted on the image **and** on a
private mask at 2× resolution, so its box is the bounding box of the ink that was
actually rendered: glyphs, arrowheads and line caps included, plus 2 px. Nothing
is estimated.

- Labels are placed only after all geometry is drawn and never on existing ink.
  Leader lines, titles, captions and book paragraphs are drawn but **unlabeled**.
- An owner map tracks which element is on top of each pixel. An object that is
  more than 65 % hidden, touches the page edge or draws nothing makes the page
  regenerate (with a new seed) instead of producing a doubtful label.
- Photographed pages are warped by a homography. Boxes are recomputed by mapping
  each element's ink hull through the same homography, not by thresholding.
- Bangla is shaped by a browser engine (Edge via Playwright,
  `render_bangla.mjs`) into sprites. This Pillow build has no complex-script
  shaping and would put vowel signs in the wrong order.
- Geometry is physical: drawn angles equal labelled angles, trajectories are true
  parabolas for the drawn launch angle, bobs sit on their string.

Labeling conventions follow the 60-image CVAT reference set
(`mechanics_annotated_from_cvat_20261120.zip`) and are listed at the top of
`synth/kit.py`. One example: the free "g" arrow is unlabeled while its "g" text is a
`text_label`, exactly as in the reference annotations.

## Contents of the 400-image set

Scenes (≈⅓ each): projectile from the ground, from a table, from a cliff (`wall`);
pendulum simple / with forces / three positions / double; block on an incline with
any subset of N, mg, f, mg sinθ, mg cosθ, velocity, dimensions, surface notes; ball
rolling on an incline. Looks: clean print, coloured textbook (banners), aged paper,
scan, and photographed page. About 30 % are mirrored and about 20 % carry Bangla labels.

The class order is the app's 21-class schema (`data/mechanics_class_schema.yaml`),
so a trained checkpoint drops straight into `models/mechanics.pt`. `cart`,
`pulley`, `rod` and `spring` have no boxes by design.

## Commands (PowerShell, repo root)

One-time: shape the Bangla sprites (cached in `.cache/mech_synth/bangla`).

```powershell
node backend/tools/mechanics/synth/render_bangla.mjs
```

Generate and verify (the output folder must be new; about 1 s per image with 4 workers):

```powershell
$env:PYTHONUTF8 = '1'; .\.venv\Scripts\python.exe -m backend.tools.mechanics.synth --out "$PWD\data\generated_mechanics\mech-synth-v2-20261120" --count 400 --seed 20261120
```

Re-run the checks on an existing set:

```powershell
.\.venv\Scripts\python.exe -m backend.tools.mechanics.synth.verify "$PWD\data\generated_mechanics\mech-synth-v2-20261120"
```

Output: `images/{train,val}`, `labels/{train,val}` (YOLO), `data.yaml`,
`manifest.json` (the contract `backend.tools.mechanics.train` checks),
`annotations/<image>.json` (exact boxes + scene parameters), `annotations.xml`
(CVAT 1.1, to review or correct in CVAT), `previews/` (overlays, per-scene
sheets), `REPORT.md` and `verification.json`.

The verifier re-checks everything independently: the training tool's
manifest/hash/label contract, a YOLO ↔ JSON round trip, visible ink inside every
box, occlusion, duplicate boxes, every in-scope class in both splits, and the
same split-leakage audit training runs.

## Training

Plan only (validates data and hashes):

```powershell
.\.venv\Scripts\python.exe -m backend.tools.mechanics.train --data "$PWD\data\generated_mechanics\mech-synth-v2-20261120" --pretrained "$PWD\models\yolo26n.pt" --out "$PWD\.cache\mech-train-v2\run" --synthetic-bootstrap --epochs 60 --imgsz 640 --batch 4 --threads 6 --patience 15
```

Add `--execute` to train. Then copy the run's `best.pt` to `models/mechanics.pt`.
The detector loader verifies the 21 class names on load.

Synthetic validation scores do not measure accuracy on real diagrams. Evaluate the
checkpoint on the 60 CVAT-annotated real images before trusting it. Those boxes
were AI-assisted and are not independently human-reviewed.
