# Augmented Optics — Work Report

**Date:** 17–18 Nov 2026 · **Project:** `D:\optics-simulation\optics-sim`

## Update 18 Nov — SAM 2 + ray vectorizer (fully automatic, no VLM)

**Pipeline for an uploaded image now:**

1. **YOLO** (`models/optics.pt`) finds the lens/mirror/prism, the object arrow and the image arrow. **RapidOCR** reads the labels. *(existing)*
2. **Ray vectorizer** (`backend/rays.py`, new) turns every printed line into a straight segment:
   - solid lines: Hough transform, with the two edges of a thick stroke merged into one segment;
   - **dashed lines:** short collinear dashes grouped into one segment;
   - text boxes are masked out first.
3. **Prism recovery** (new, uses those segments):
   - the prism's corners are found as the largest triangle whose three sides are supported by printed lines; broken sides are joined first;
   - every (incident, emergent) pair of printed rays is traced with Snell's law. The pair and the refractive index that best reproduce the printed emergent ray win;
   - if the figure prints no *n*, *n* is **fitted from the drawing**, with the residual recorded as provenance.
4. **SAM 2.1** (Hiera-tiny, CUDA, from `<prototype-workspace>`) is prompted automatically with the detector's boxes. It returns pixel-exact masks for the object arrow and the lens/mirror (`backend/sam_worker.py` + `backend/segmentation.py`).
   - It runs as a helper process in the earlier prototype Python environment and is pre-loaded at server start.
   - If it is unavailable, the browser falls back to classical segmentation.
5. **Browser** (`web/aug/`) uses the SAM masks as sprites and erases exactly the vectorized printed rays and their arrowheads. It then fills the holes from the paper, re-simulates and shows the worked formula.

**What SAM solves and what it does not.** SAM gives clean cut-outs: lens with fill, mirror with hatching, arrows with **no ray stubs attached**. It does not tell what anything is: lens vs. ray, the axis, F/2F, the incident ray. That comes from the detector, OCR, the vectorizer and the physics fit. (The comparison in `<prototype-workspace>\docs` says the base paper used SAM with a human selecting the objects, plus GPT-4V for recognition.)

### Plane surfaces in both directions (glass → air, TIR, critical angle, normal incidence)

New module `backend/interface.py`:
- **Surface:** the longest horizontal printed line.
- **Point of incidence O:** where the vectorized rays meet the surface. A ray drawn straight through the surface (normal incidence) is split at O.
- **Direction of travel:** read from the **printed arrowheads**. A filled arrowhead appears as a sharp widening of the line that tapers to the tip; bumps where other lines cross are ignored.
  - If no arrowhead is readable, the medium labelled n₁ is taken as the incident side (textbook convention).
- **Index of each medium, by side of the surface:**
  1. a printed value ("n₁ = 1.50");
  2. otherwise the standard value of a **named medium** (air 1.00, water 1.33, glass 1.50, diamond 2.42, incl. Bengali names), recorded as "not printed";
  3. otherwise fitted from the printed rays with Snell's law.
- **Printed angles win:** a printed angle label ("i = 45°") is used when the drawing is schematic, e.g. a ray drawn at 48.7° but labelled 45°. This is recorded in provenance.
- **Live labels:** printed "n = …" labels are redrawn with the value of the medium on their side; printed angle labels are replaced by the live readouts.

The same arrowhead reader now also chooses the prism's incident ray. That fixed `233227`, where the printed normal line B had been taken as the ray.

| Figure | Printed | Simulated |
|---|---|---|
| air → glass | i = 45°, r = 28.1° | 45.00° → 28.13° |
| glass → air | i = 30°, r = 48.6° | 29.90° → 48.39° |
| normal incidence | i = r = 0° | 0.21° → 0.16° |
| critical angle (light from below) | i = 41.8°, r = 90° | 41.80° → 88.85°, c = 41.81° |
| TIR (light from below) | i = 55° | 55.00° → total internal reflection |
| `7.png` (air → water, no numbers) | i = 45°, r = 28° | 45.00° → 32.12° with water = 1.33 (the printed 28° is schematic) |

**Measured on 45 unknown figures** in `D:\optics_images` (21 textbook screenshots, 4 scans, 20 AI-generated). Each was uploaded, analysed, dragged and graded by eye after all changes. Screenshots and `summary.json` are in `evaluation/unknown_all_v2/`.

| Grade | Before (first SAM run) | Now | Notes |
|---|---|---|---|
| Good: clean, correct, draggable | 29 | **34** | all 6 plane-surface figures, 7 of 9 prisms, most lenses and mirrors |
| Usable with flaws | 7 | **4** | a few printed leftovers (e.g. `prism_01` keeps part of its printed internal ray) |
| Poor | 6 | **7** | figures **without an object arrow** (an object is invented); very small or coloured scans; `prism_03` (old fallback, wrong ray) |
| Wrong | 3 | **0** | |

So **38 of 45 (84 %) are good or usable**, with no VLM and no human input. "Any image" is still not reached.

### Clean-up fixes (19 Nov), from the TIR screenshot

| Problem | Cause | Fix |
|---|---|---|
| Dashed normal vanished | The printed normal was erased and replaced by a short one (~80 screen px). | Each printed normal's reach is measured (its dashed pieces lie on the normal's line, even where arcs and labels break it) and the live normal is drawn just as long. The printed one is erased along its whole length, through label gaps too. |
| Blue pieces left | The printed rays ran inside the OCR boxes of "i = 55°" / "r = 55°", and text boxes were protected. | Inside text boxes, pixels of the ray's own hue are erased and the black glyphs are kept. |
| Faint ghost of the old ray | Only pixels darker than a threshold were erased; the soft JPEG edge of a stroke stayed. | The whole band along each printed ray is cleared and inpainted. |
| Prism outline nibbled, label "C" lost (found while checking) | Prism faces were taken for construction lines; "C" was read as a centre-of-curvature marker. | Lines lying on a surface are never erased. Surface bands use the measured stroke width. The F/2F/C letter rule applies only to lenses and mirrors. |

Re-run on all 45 figures (`evaluation/unknown_all_v3/`): same grades as above, no regressions. Known small leftovers: a piece of a printed angle arc where it runs under a label, and the printed grazing ray of the critical-angle figure, which lies on the protected surface line.

**Remaining work, in order of payoff:**
1. Support diagrams without an object arrow (parallel beams; ray-only lens figures).
2. Make the prism fallback use the same fit as the main path (fixes `prism_03`).
3. Retrain the detector with key points on a large synthetic set from the figure generator plus your annotated scans.

**Before/after on your screenshots:** in the plane mirror, the printed dashed rays are now removed. In the prism scan `233513`, the prism was a skewed triangle with i = 2.4° and δ = 90.8°. It is now the correct 60° prism with i = 46.7°, r = 29.8°, δ = 36.6° and n = 1.46 fitted. Screenshots: `evaluation/sam_vectorizer/`.

**To use it:** restart your server (`.\run.ps1`). The code on port 8765 was started before these changes. Analysis takes about 10 s per image once warm.

---

## 0. Short answers

**What did I use to build the augmented simulation?**
No SAM and no generative or vision AI does the augmentation itself. The pipeline is:

1. **Detection (existing):** your YOLO checkpoint `models/optics.pt` finds the lens/mirror/prism, the object arrow and the image arrow. RapidOCR reads the labels (F, 2F, f = 15 cm, R = 20 cm, n = 1.5, A, B, M, N…).
2. **Segmentation (new, classical image processing, in the browser — `web/aug/layers.js`):**
   - estimate the paper colour and threshold the ink;
   - cut the printed **object arrow**, the **lens/mirror** and the **letters belonging to them** out of the scan as transparent sprites;
   - find printed rays as **connected ink strokes** touching the computed rays or a moving part, and erase them;
   - fill the holes by **inpainting** from the surrounding paper.
3. **Physics (new — `web/aug/physics.js`):** paraxial thin-lens and mirror formula; exact vector Snell's law with total internal reflection for surfaces, slabs and prisms.
4. **Rendering (new — `web/aug/app.js`):** rays, focal points and the **image** are drawn back into the cleaned page. The image is the printed object sprite, scaled by *m*, flipped if inverted and dashed if virtual. The **worked formula** at the bottom updates on every drag.

The approach is segment, remove, re-insert as live sprites, with SAM for segmentation. *(17 Nov state. Since 18 Nov, SAM 2 is connected for uploads; see the update above.)*

**Where are the diagrams I generated?**
`D:\optics-simulation\optics-sim\textbook_diagrams\` holds 13 PNGs plus one JSON per figure with the exact answers. They are also in the **"Textbook figure"** dropdown of the app. The generator is `tools\make_textbook_diagrams.py`.

**Does it work for any unknown diagram?**
**No.** It works when the detector correctly finds one lens or mirror, the object arrow and the principal axis. It works well on clean figures and acceptably on many NCERT/NCTB scans, with some printed leftovers. It does **not** work reliably on prism scans, figures with several optical elements, or figures where the object is not an arrow. Details are in section 4.

## 1. Generated textbook figures (ground truth)

| # | File (in `textbook_diagrams\`) | Exact answer |
|---|---|---|
| 1 | `01_convex_lens_beyond_2F.png` | f = 10, u = 30 → v = 15 cm, m = −0.5 |
| 2 | `02_convex_lens_at_2F.png` | u = 20 → v = 20 cm, m = −1 |
| 3 | `03_convex_lens_between_F_2F.png` | u = 15 → v = 30 cm, m = −2 |
| 4 | `04_convex_lens_magnifier.png` | f = 15, u = 10 → v = −30 cm, m = +3 |
| 5 | `05_concave_lens.png` | f = −15, u = 30 → v = −10 cm, m = +⅓ |
| 6 | `06_concave_mirror_beyond_C.png` | f = 10, u = 25 → v = 16.67 cm, m = −⅔ |
| 7 | `07_concave_mirror_inside_F.png` | f = 15, u = 10 → v = −30 cm, m = +3 |
| 8 | `08_convex_mirror.png` | f = −15, u = 30 → v = −10 cm, m = +⅓ |
| 9 | `09_plane_mirror.png` | v = −u, m = +1 |
| 10 | `10_refraction_air_glass.png` | i = 45°, n = 1.5 → r = 28.13° |
| 11 | `11_glass_slab.png` | i = 40°, r = 25.37°, e = i, d = 1.40 cm |
| 12 | `12_prism_min_deviation.png` | A = 60°, n = 1.5, r₁ = r₂ = 30°, δm = 37.18° |
| 13 | `13_total_internal_reflection.png` | c = 41.81°, i = 50° > c |

## 2. What the student can do (augmented view, `http://127.0.0.1:8765`)

- **Drag:**
  - the printed object (sideways changes *u*; the tip changes *h*)
  - the lens or mirror
  - F, 2F or C (changes *f*)
  - the image (the object moves so the formula holds)
  - for refraction: the light source (changes *i*) and the point of incidence
- **Formula panel (bottom):** the formula, the given values, solving for *v*, *m* = −*v*/*u*, *h′* = *m·h*, power, R = 2f, and the image's nature and position. For refraction: Snell's law, critical angle/TIR, deviation, slab shift and the prism relations.
- **Sign conventions:** Real-is-positive (NCTB) or New Cartesian.
- **Live labels:** printed labels are updated live (f = …, R = …, n₂ = …, the A′/B′ letters at the image, F/2F at the new focal points).
- **Units:** cm when the figure prints a length (f = … or R = …); otherwise diagram pixels, with a scale box.
- **Classic editor:** the old editor remains at `/classic.html`.

## 3. Verification

| Test | Result |
|---|---|
| Physics vs. the independent Python ground truth (all 13 figures, both sign conventions, closed forms) — `tests/unit/test_augmented_view.js` | 119/119 pass |
| Old engine tests (`npm test`) | pass |
| Browser, real mouse drags on all 13 generated figures — `tests/augmented_browser.cjs` | 13/13 pass |
| Browser, real scans through detector + OCR — `tests/augmented_upload.cjs` | see section 4 |

Screenshots: `evaluation/augmented/` (generated figures and `5.png`/`6.png`) and `evaluation/unknown/` (unknown scans).

## 4. Results on unknown scans (honest)

| Scan (`D:\optics_images\`) | Recognised | Result |
|---|---|---|
| `5.png` convex lens | yes, f = 15 cm read | works; correct image (lands off the page because the book's figure is not to scale) |
| `6.png` concave mirror | yes, R = 20 cm → f = 10 cm | works; the printed C dashed guide stays |
| NCERT `(b)` lens (`…004026`) | yes | works; A/B move, A′/B′ re-typeset; printed u/v/f dimension arrows stay at the old place; units in px (no printed length) |
| NCERT `(d)` lens (`…003948`) | yes | works |
| NCERT concave lens (`…004106`) | yes | works; watermark slightly damaged where rays were erased |
| NCTB hatched lens (`…233119`) | yes (object on the right) | works; some letters misread by OCR |
| Coloured lens (`…002320`) | yes | works; low resolution (246×180) so the cut sprites look soft |
| **Prism scan** (`…233513`) | prism found, **incident ray wrong** | **does not work correctly**: the angles shown are meaningless until you drag the source onto the real ray |

**Why your earlier screenshots looked distorted (fixed now):**
1. **Blurry, giant overlays.** The canvas had the scan's own resolution (some are 246×180 px), so it was stretched up to 6× and everything I drew was sized in image pixels. It now renders at screen resolution, and all overlays (guides, arrowheads, fonts, handles) are sized in screen pixels.
2. **Letters left behind.** Printed letters (A, B, M, N…) stayed put while the object moved. Short labels next to the object now move with it, labels next to the lens move with the lens, and labels at the old image are re-typeset at the new image.
3. **Blank "Textbook figure" box after upload.** It now shows "Uploaded: <file>".

**Known limitations that remain:**
- One optical element per figure.
- Printed dimension arrows (u ←→, v ←→) and other construction lines that are not near a computed ray stay as printed.
- OCR misreads on small scans (e.g. A′ read as A) are re-typeset as read.
- Prism and slab geometry from scans is unreliable.
- Classical segmentation instead of SAM: thick, coloured or photographed objects may be cut imperfectly. Plugging in SAM 2 masks from `<prototype-workspace>` is the natural next step.

## 5. Other findings
- **Bug in the old engine.** In `web/engine/mirrorEngine.js`, the ray reflected at the pole of a spherical mirror goes the wrong way. The classic UI still uses that file, so it is unchanged. The new physics has a regression test for this.
- **Book figures are schematic.** In `5.png`, with the printed f = 15 cm, the lens formula puts the image at 43 cm, but the book draws it at about 32 cm. The augmented view always shows the formula-correct image and marks it when it falls off the page.

## 6. Files
- New: `web/index.html`, `web/aug/physics.js`, `web/aug/layers.js`, `web/aug/formulas.js`, `web/aug/app.js`, `web/aug/style.css`, `tools/make_textbook_diagrams.py`, `textbook_diagrams/`, `tests/unit/test_augmented_view.js`, `tests/augmented_browser.cjs`, `tests/augmented_upload.cjs`.
- Changed: `backend/main.py` (serves `/library`), `backend/analysis.py` (reads "R = … cm"), `package.json`, `README.md`.
- Kept: the old UI, moved to `web/classic.html`.

Run: `.\run.ps1`, then open http://127.0.0.1:8765. Tests: `npm.cmd test`.
