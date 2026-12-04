# Figure localisation in text-heavy pages

The page explorer now uses PP-DocLayout_plus-L through the existing ONNX Runtime
CPU installation. It first proposes figure and paragraph regions. The existing
physics detectors supply component evidence around each proposal; geometric
structure, text blocks and exercise headings then refine the boundary. Whole
nearby label boxes are included on all four sides, with ownership checks against
neighbouring figures. Pixels in the delivered crop come from the original page.

The text reader used for localisation is a separate detection-only RapidOCR
instance. It needs only the configured local text detector, does not mutate the
shared label reader's flags, and logs missing files/inference failures. Label
recognition is still performed by the existing domain pipelines.

Figure presence and domain classification have separate scores. OCR keywords
cannot establish that a figure exists. Empty trained-layout results return no
figure; on a large page two overlapping model views can recover a small/shaded
figure. Proposals cut at an internal tile edge are rejected. The old whole-page
fallback is not invoked after a successful trained-layout pass.

## Configuration

Defaults in `config.example.yaml`:

```yaml
page_layout:
  backend: auto
  weights: models/layout/pp-doclayout-plus-l.onnx
  spec: models/layout/pp-doclayout-plus-l.yml
  confidence: 0.40
```

`auto` uses the learned layout when installed and logs an explicit geometric
fallback if its files or inference are unavailable. `model` requires the model
and raises on failure. `legacy` selects the prior pipeline for comparison.
An `auto` fallback also returns `layout_warning` and `layout_source` on its boxes.
Ordinary results carry `figure_confidence` and `layout_source`; the existing
`confidence` remains the domain score.

The original component-model choices and private local overrides are preserved.
The layout weights are in the portable manifest and use Git LFS. Restore them
explicitly if needed:

```powershell
.venv/Scripts/python.exe tools/fetch_layout_model.py
.venv/Scripts/python.exe -m backend.tools.check_models
```

The installer pins the upstream revision and verifies both SHA-256 hashes before
replacing files. The application never downloads models in an upload request.
Cached page results and crop URLs change when the layout/model configuration or
model files change, so a previous crop is not reused after a detector update.
The browser checks `/api/page-detector` before requesting boxes and verifies the
response version. An older running server produces an actionable restart message
instead of displaying its old figure boxes. Domain routing also refreshes its
model instance when the selected checkpoint, file contents or input size changes.

### Running-server verification follow-up

The reported four false/real boxes on `photo_70_2026-11-27_01-48-03.jpg` were
reproduced through the app on port 8001. That server was still the process started
before the layout change; its responses had no layout source/version and used
the old crop URLs. The original offline validation had not checked that process.

The app was restarted on the same port with the updated code. The same image now
returns one circuit region `[557, 1136, 1137, 1741]` from PP-DocLayout_plus-L.
A text-only crop of its upper section returns no figures. The actual HTTP
responses and server logs are saved in `.cache/page-layout/live-reproduction/`.
Follow-up checks passed: 33 page/API/model-cache tests, three browser API
compatibility tests, Ruff, and the production frontend build.

## Evaluation and limits

`data/eval/page_layout/benchmark.json` fixes source hashes, coarse figure boxes,
selected value regions, negative text-only crops and an English fixture. The
source photographs are in the project's existing labeled archive. Ten Bangla
page photographs and four text crops were initially reserved from calibration.
The first validation exposed an oversized crop and a missed shaded circuit;
those cases informed recovery/refinement changes. The final comparison is
therefore a regression/validation result, not an untouched test-set estimate.
Visual inspection also added four value/node regions on the paired-diagram page
to explicitly guard against cutting off the lower labels.

On the final ten-page diagnostic plus five text-only cases:

| Check | Prior detector | New detector |
| --- | ---: | ---: |
| Figure groups matched at IoU >= 0.50 | 6 / 10 | 10 / 10 |
| Unmatched or poorly sized boxes | 16 | 0 |
| Marked value/node regions retained | 16 / 20 | 20 / 20 |
| Text-only cases with a false box | 3 / 5 | 0 / 5 |

The paired visual report is generated locally at
`output/page-layout-review/index.html`; machine-readable results are in the same
folder. `docs/page-layout-validation.json` records the summary and source hashes.
The earlier legacy outputs were reused because that comparison path/settings
were unchanged; its metrics were recalculated against the final value regions.

The annotations were visually reviewed by the agent, not by a human. They are
coarse and this same-book sample is small. The existing component detectors have
previously used this archive, although the layout checkpoint was not trained or
fine-tuned here. English coverage includes the mixed-domain fixture and a dense
generated text-only page; real English textbook performance remains unmeasured.

Matching uses one-to-one IoU >= 0.50. A false-positive count includes an overly
large/poorly aligned box that fails that threshold, not only a box over text.
Value coverage requires at least 95% of each marked value region to remain in a
crop. These are localisation checks, not OCR transcription or simulation scores.
Timing includes cold initialization and is diagnostic, not a controlled speed
benchmark.
Some curved or closely spaced exercise layouts still include part of a heading
in an otherwise complete rectangular crop. No claim of perfect text exclusion is
made, and no new Bangla-specific training was performed.

Run a fresh paired comparison:

```powershell
.venv/Scripts/python.exe -m backend.tools.eval_page_layout --out output/page-layout-review --split holdout
.venv/Scripts/python.exe -m backend.tools.eval_page_layout --out output/page-layout-fixture --split calibration
```

Each run writes `results.json`, annotated previews, and `index.html`. Green boxes
are references and red boxes are detector results. Representative failure pages
from other books, real English pages, small isolated figures and handwriting
should extend this benchmark before making broader accuracy claims.
