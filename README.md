# Living Physics

Living Physics turns the diagrams in a physics textbook into simulations that run
on the printed page. Give it a page image, a PDF chapter or a phone photo. It finds
each figure and decides whether it shows a circuit, an optics setup or a mechanics
problem. It then reads the printed parts and values and simulates the figure in
place: the printed block slides, the bob swings and the rays move with the lens.

It runs offline on an ordinary laptop CPU. Uploads stay in memory and are not sent
to any service.

- **Licence:** GNU AGPL-3.0 for the code ([LICENSE.txt](LICENSE.txt)). Models, fonts
  and some images keep their own terms; see [NOTICE.md](NOTICE.md).
- **Cite:** [CITATION.cff](CITATION.cff)
- **Platform:** Windows 10/11 with the scripts below; Linux or macOS through Docker

## Code metadata

| Nr. | Code metadata description | Value |
| --- | --- | --- |
| C1 | Current code version | v0.1.0 |
| C2 | Permanent link to code/repository used for this code version | <https://github.com/rahi-sadat/Physics_Simulation> |
| C3 | Permanent link to reproducible capsule | None |
| C4 | Legal code licence | GNU AGPL-3.0 (code and trained detectors); CC BY 4.0 (images, annotations and synthetic data made by the authors) |
| C5 | Code versioning system used | Git, with Git LFS for model weights |
| C6 | Software code languages, tools and services used | Python 3.12, TypeScript; FastAPI, PyTorch, Ultralytics YOLO26, ONNX Runtime, RapidOCR, OpenCV, SAM 2.1, Vite; Docker; GitHub Actions |
| C7 | Compilation requirements, operating environments and dependencies | Windows 10/11 with Python 3.12 and Node.js 22.12+, or any OS with Docker. A CPU is enough; an NVIDIA GPU is optional. Dependencies are pinned in `requirements.txt` and `frontend/package-lock.json`. |
| C8 | Link to developer documentation/manual | <https://github.com/rahi-sadat/Physics_Simulation/blob/main/README.md> |
| C9 | Support email for questions | rahisadat7@gmail.com, or [GitHub issues](https://github.com/rahi-sadat/Physics_Simulation/issues) |

---

## Why this software exists

Students learn physics from static figures: a circuit with printed resistances, a
lens with an object distance, a block on a slope. Existing simulators (PhET, for
example) start from their own built-in scenes, so a student has to rebuild the
textbook's figure by hand. Research prototypes that animate textbook figures either
need an author to prepare each figure or send the page to a cloud language model,
and we could not find their code published.

Living Physics does this step automatically and locally, and its source is open.
It is meant for:

- **students and teachers**, who can move the values in a figure they are already
  studying and see the result;
- **researchers** in physics education, who can run predict-first activities on
  real textbook figures and log what students change;
- **researchers** in document and diagram understanding, who can reuse the
  detectors, the figure-to-scene pipeline, the scene format and the evaluation
  tools.

Every value in a simulation records where it came from: **read** from the print,
**measured** from the drawing, **assumed** as a default, or **edited** by the
student. Nothing the app guessed is presented as if it had been read.

## What a student can do

- **Drop a whole page.** Pages with several figures and paragraphs of text work.
  Each figure is found, labelled with its physics domain and brought to life in place.
- **Upload a PDF chapter.** Every page is available from the page rail on the left.
- **Move the physics.** Drag the object in front of a lens, the bob of a pendulum or
  a value slider. The simulation, the drawing and the numbers update together.
- **Open the slot.** The sliders icon on a live figure opens its parameters, readouts
  and the worked solution step by step.
- **Open the focus canvas.** The focus icon gives the figure the whole screen.
- **Explore a relationship.** The Explore tab (circuits) and panel (optics) plot any
  value against any result across its range, with the figure as a point on the
  curve. Drag the point and the figure follows. Pin curves to compare. Press
  **Predict** to sketch a guess first and get a match score.
- **Ask a question.** The Ask panel answers questions about the figure on screen
  with a small language model running on the same computer (optional, see below).
- **Build a lesson.** Press **Add to lesson** on any live figure. Each becomes a page
  with notes and an optional predict-first question. Present it, print it to PDF,
  or **Download** it as one HTML file that runs offline in any browser.
- **Send from a phone.** Press **Phone camera**, scan the QR code and take a photo
  of a diagram. It opens on the computer.
- **English and Bangla.** RapidOCR reads English labels and values. The interface
  switches between English and Bangla, including digits. Bengali text recognition
  is an optional reader.

## Physics covered

| Domain | Figures | Simulation and formulas |
| --- | --- | --- |
| **Electric circuits** | Resistors, DC sources, capacitors, switches, ammeters, voltmeters, galvanometers; series, parallel and mixed networks | Modified nodal analysis: node voltages, branch currents, power balance, equivalent resistance, RC transients, animated current flow, step-by-step reduction |
| **Ray optics** | Convex and concave lenses; concave, convex and plane mirrors; refraction at a plane surface; glass slabs; prisms; total internal reflection | Lens and mirror formula, magnification, Snell's law, lateral shift, prism deviation; real-is-positive and New Cartesian sign conventions; principal rays redrawn on the print |
| **Mechanics** | Pendulums; blocks and rolling bodies on inclines; single, Atwood, table and incline pulleys; spring–mass systems; projectiles; 1-D collisions | Equations of motion integrated in time, force arrows, energy and motion readouts, worked solutions |

## How a figure becomes a simulation

```
page or PDF ─▶ find figures ─▶ route to domain ─▶ detect parts ─▶ read labels ─▶ associate
                                                                                      │
                     live overlay on the page ◀─ simulate + formulas ◀─ segment ◀─────┘
```

1. **Find figures.** A document-layout model (PP-DocLayout-plus-L) separates figure
   and text regions. See [page detection](docs/page-layout.md).
2. **Route.** Circuit, optics and mechanics evidence is scored per figure, so a few
   false detections cannot decide the domain. The student can switch the domain.
3. **Detect parts.** One YOLO detector per domain finds resistors, sources, lenses,
   mirrors, prisms, object and image arrows, blocks, pulleys, bobs and more.
4. **Read labels.** RapidOCR (PP-OCR models) reads labels, numbers and units.
5. **Associate.** Each value is matched to the part it describes (R₁ = 10 Ω,
   f = 15 cm, θ = 15°). Every rejected candidate is kept with its reason.
6. **Segment.** SAM 2.1 cuts out the parts a student can move, so the printed
   drawing moves instead of a cartoon copy. A classical method is used without SAM.
7. **Simulate.** The domain engine solves and animates the scene and shows its
   formulas.

[docs/architecture.md](docs/architecture.md) describes the modules and the scene
format that connects perception to the engines.

## Requirements

- Windows 10 or 11 (Linux and macOS: use [Docker](#docker))
- [Git for Windows](https://git-scm.com/download/win), which includes Git LFS
- [Python 3.12](https://www.python.org/downloads/) with the `py` launcher
- [Node.js 22.12 or newer](https://nodejs.org/)
- About 7 GB of free disk and 8 GB of RAM or more
- Optional: an NVIDIA GPU for faster SAM 2 segmentation
- Optional: [Ollama](https://ollama.com/) for the Ask panel

## Getting started

Clone with Git LFS (the trained models are stored with LFS) into a short path on a
drive with enough space:

```powershell
git lfs install
```

```powershell
git clone https://github.com/rahi-sadat/Physics_Simulation.git D:\lp
```

```powershell
cd D:\lp; powershell -ExecutionPolicy Bypass -File .\run.ps1
```

The first run checks every model, creates the Python environment, installs the
pinned dependencies, builds the frontend and starts the server. Later runs start
straight away. Open <http://127.0.0.1:8000>.

To check that every model file is complete:

```powershell
.\.venv\Scripts\python.exe manage.py doctor
```

### Docker

```bash
docker build -t living-physics .
docker run --rm -p 7860:7860 living-physics
```

Then open <http://127.0.0.1:7860>. GPU use and public sharing are described in
[docs/deploy.md](docs/deploy.md).

### Phone camera

```powershell
powershell -ExecutionPolicy Bypass -File .\run.ps1 -Lan
```

Press **Phone camera** in the app and scan the QR code. The phone and the computer
must be on the same Wi-Fi; allow Python on private networks if Windows asks. In this
mode other devices can reach only the photo upload page.

### Optional: SAM 2 segmentation

```powershell
powershell -ExecutionPolicy Bypass -File .\tools\setup_sam.ps1
```

Add `-Cpu` on a computer without an NVIDIA GPU. Without SAM 2, optics uses classical
segmentation and everything else works the same.

### Optional: Ask panel

Install Ollama, then download the default model:

```powershell
ollama pull qwen2.5:3b
```

The panel uses `http://127.0.0.1:11434` by default. Another local or
OpenAI-compatible server can be set in the `tutor:` section of `config.local.yaml`
or with `TUTOR_PROVIDER`, `TUTOR_URL`, `TUTOR_MODEL` and `TUTOR_API_KEY`. If you
point it at a cloud service, questions and figure values are sent to that service.
The language model is not part of this repository and has its own licence.

## Pages in the app

| Address | What it is |
| --- | --- |
| `/` | Page explorer: upload, live overlays, slot and focus canvas |
| `/lab.html` | Circuit and mechanics workspaces (also used inside the focus canvas) |
| `/optics/` | Augmented optics view with a library of generated figures |
| `/phone.html` | Phone capture page (opened from the QR code) |
| `/lesson.html` | Lesson player (`?id=` a lesson saved in this browser) |

## Project structure

```
backend/
  app/            FastAPI server, analysis jobs, LAN guard
  core/           image decoding, hybrid OCR workers, model leases, shared config
  domains/
    circuit/      detection, wire tracing, label association, MNA solver
    mechanics/    perception, scene understanding, parameters
    optics/       optical elements, axis and prism geometry, ray vectorizer, SAM 2 worker
  page/           page store, multi-figure layout, domain routing, phone hand-off
  tutor/          Ask panel back end (local language model)
  tests/          backend test suites
  tools/          training, evaluation and dataset tools
frontend/
  src/hub/        page explorer (home, explorer, slot, focus canvas, phone modal)
  src/domains/    circuit and mechanics workspaces
  src/tutor/      Ask panel
  src/lesson/     lesson builder and offline player
  src/phone/      phone capture page
  public/optics/  augmented optics view, ray engines, figure library
models/           trained detectors, OCR, layout and SAM 2.1 weights (Git LFS)
fixtures/         test pages, circuits and scenes
data/             class schemas, dataset maps and evaluation records
docs/             design notes and measured results
tools/            setup and dataset scripts
```

## Models

| File | Purpose |
| --- | --- |
| `models/circuit-textbook-hard-negatives.pt` | Default circuit detector (`config.example.yaml`): YOLO26n, seven classes including galvanometer, 960 px |
| `models/circuit-photos-960-20261204.pt` | Circuit detector fine-tuned on phone photos, selected by `config.local.yaml` |
| `models/circuit-cvat-2740033-20261124.pt` | Six-class circuit detector kept as a training baseline |
| `models/v2_original.pt` | Original four-class circuit detector kept as a training baseline |
| `models/mechanics.pt` | Mechanics detector (21 classes, 960 px) |
| `models/optics.pt` | Optics detector (lenses, mirrors, prism, object and image arrows, light source) |
| `models/layout/pp-doclayout-plus-l.onnx` | Page layout (figure and text regions) |
| `models/ocr/rapidocr/*.onnx` | Text detection, orientation and English/number recognition |
| `models/ocr/easyocr/bengali.pth` | Bengali text recognition (optional) |
| `models/sam2/sam2.1_hiera_tiny.pt` | SAM 2.1 segmentation |

`models/manifest.json` records the size and SHA-256 hash of every runtime model;
`manage.py doctor` checks them. Model cards are next to the weights. Upstream
licences are in [models/NOTICE.md](models/NOTICE.md) and `models/licenses/`.

## Configuration

Defaults are in `config.example.yaml`. `config.local.yaml` holds shared local
overrides and contains no credentials. Useful environment variables:

| Variable | Effect |
| --- | --- |
| `CIRCUIT_MODEL`, `OPTICS_MODEL` | Use different detector weights |
| `SAM2_PYTHON`, `SAM2_ROOT`, `SAM2_CHECKPOINT` | Point to another SAM 2 environment |
| `OPTICS_SAM=0` | Turn SAM 2 off |
| `CIRCUIT_OCR_BACKEND` | `hybrid` (default) or `legacy` OCR |
| `TUTOR_ENABLED`, `TUTOR_PROVIDER`, `TUTOR_URL`, `TUTOR_MODEL` | Ask panel settings |

The hybrid OCR pipeline uses only RapidOCR unless `ocr.bangla.enabled` is set to
`true`. `manage.py serve --port 8001` serves on another port. Use the project's
`.venv` Python for every `manage.py` command.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest backend/tests
```

```powershell
cd frontend; npm run test:all
```

Browser tests run against a running server:

```powershell
.\.venv\Scripts\python.exe manage.py browser
```

## Evaluation

`manage.py eval` runs the end-to-end evaluation. The other evaluations are modules
in `backend/tools/`:

| Module | Measures | Recorded results |
| --- | --- | --- |
| `eval_detector.py`, `compare_detectors.py` | Detector precision, recall and mAP | [docs/detector_results.md](docs/detector_results.md), model cards in `models/` |
| `eval_association.py` | Value-to-part matching | [docs/association.md](docs/association.md) |
| `ocr_eval.py`, `ocr_benchmark.py` | Label reading | [docs/ocr_benchmark.md](docs/ocr_benchmark.md) |
| `eval_page_layout.py` | Figure finding on full pages | [docs/page-layout.md](docs/page-layout.md) |
| `mechanics/eval_masks` | SAM 2 vs classical cut-outs | `backend/tests/mechanics/assets/README.md` |
| `leakage.py` | Overlap between training and test images | |

The test sets are small (tens of figures per domain). Treat the numbers as a
description of this version, not as a general accuracy claim.

## Data

The training and evaluation datasets are not stored in git. Images the authors
drew or generated, and all annotations, are published as release assets; with the
[GitHub CLI](https://cli.github.com/) signed in:

```powershell
powershell -ExecutionPolicy Bypass -File .\tools\fetch_datasets.ps1
```

Public datasets used for training keep their own licences and are listed in
[docs/dataset_sources.md](docs/dataset_sources.md). Pages scanned or photographed
from published textbooks are not redistributed; for those, only the labels and the
book and page they came from are shared. [docs/ASSET_SOURCES.md](docs/ASSET_SOURCES.md)
lists the source of every image in the repository.

## Deploying

Share the app from your own computer with a public https link (Cloudflare Tunnel),
or run it anywhere as one Docker image (CPU or NVIDIA GPU). Both use public mode.
See [docs/deploy.md](docs/deploy.md).

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| "Checkpoint is incompatible" or tiny model files | Models were cloned without LFS: run `git lfs install` then `git lfs pull` |
| "Only one usage of each socket address" | Another server uses port 8000: stop it, or `.\.venv\Scripts\python.exe manage.py serve --port 8001` |
| "OpenBLAS error: Memory allocation still failed" | Too little free memory: run only one copy of the app and close heavy programs |
| An old page appears | Press Ctrl + Shift + R |
| Setup fails installing PyTorch | The clone path is too long: clone to a short path such as `D:\lp` |
| The phone cannot connect | Start with `run.ps1 -Lan`, use the same Wi-Fi, allow Python through the firewall |

### Updating an existing clone

Stop the server, then run:

```powershell
git switch main
git pull --ff-only origin main
git lfs pull
powershell -ExecutionPolicy Bypass -File .\setup.ps1
.\.venv\Scripts\python.exe manage.py doctor
powershell -ExecutionPolicy Bypass -File .\run.ps1
```

Doctor must report every runtime model as `OK`.

## Privacy

Uploads live in memory and expire after an hour. Nothing is sent to any service
unless you point the Ask panel at a cloud provider. Saving corrections for
training is off unless the student opts in.

## Limitations

- Recognition can be wrong, especially on small, blurred or handwritten diagrams.
  Values the app could not read with confidence are shown as assumed or inferred,
  and connections can be fixed in the workspace's Edit mode.
- The optics canvas controls one optical element. Figures with coupled lenses are
  shown for review but not simulated as a system.
- Mechanics covers the figure types listed above; other setups are not simulated.
- The printed English labels are read by OCR. Bengali printed labels need the
  optional Bengali reader and are less reliable.
- A simulation is a model of the figure as read. Check it against the problem
  before relying on the result.

## Contributing and support

Report bugs and ask questions in the
[issue tracker](https://github.com/rahi-sadat/Physics_Simulation/issues). Include
the figure (if you are allowed to share it), what you expected and what happened.
Pull requests are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md).

## Authors

- Rahi Sadat Ruhan, Khulna University of Engineering & Technology
- Md. Torikul Islam, Khulna University of Engineering & Technology
- Safin Ahmmed, Khulna University of Engineering & Technology (supervisor)

The project began as a CSE 3200 project at the Department of Computer Science and
Engineering, KUET.

## Licence

Copyright (C) 2026 Rahi Sadat Ruhan and Md. Torikul Islam.

The code is released under the GNU Affero General Public License v3.0
([LICENSE.txt](LICENSE.txt)). The detectors depend on Ultralytics YOLO, which is
also AGPL-3.0. Images and diagrams made by the authors are released under CC BY 4.0.
Model weights, fonts and third-party figures keep their own terms, listed in
[NOTICE.md](NOTICE.md).
