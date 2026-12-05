# Living Physics

**Your textbook diagrams, moving.**

Upload a textbook page, a PDF chapter or a photo from your phone. Living Physics
finds every diagram on the page, works out whether it is a circuit, an optics setup
or a mechanics problem, reads its printed labels and values, and turns it into a live
simulation drawn right on top of the printed figure. One click opens the figure's
parameters and the worked formula; another opens it on its own canvas to explore.

Everything runs locally on your computer. Uploads stay in memory and are never sent
anywhere.

---

## What students can do

- **Drop a whole page.** Pages with several figures and paragraphs of text work.
  Each figure is found, labelled with its physics domain and brought to life in place.
- **Upload a PDF chapter.** Every page is available from the page rail on the left.
- **Move the physics.** Drag the object in front of a lens, the bob of a pendulum or
  a value slider, and the simulation, the drawing and the numbers update together.
- **Open the slot.** The sliders icon on a live figure opens its parameters, readouts
  and the worked solution step by step.
- **Open the focus canvas.** The focus icon gives the figure the whole screen.
- **Explore the whole relationship.** The Explore tab (circuits) and panel (optics)
  plot any value against any result across its range, with the figure as a point on
  the curve. Drag the point and the figure follows; pin curves to compare; press
  **Predict** to sketch a guess first and get a match score.
- **Build a lesson.** Press **Add to lesson** on any live figure. Each becomes a page
  with your notes and an optional predict-first question. Present it, print it to PDF,
  or **Download** it as one HTML file that runs offline in any browser, with circuits
  and optics still live. Lessons are saved in your browser, never uploaded.
- **Send from a phone.** Press **Phone camera**, scan the QR code, take a photo of a
  diagram, and it opens on the computer.
- **English figures; English and Bangla workspaces.** RapidOCR reads figure labels
  and values. The workspaces switch language and digits; Bengali image recognition
  is an optional reader.

Values that cannot be read are never hidden: they are marked as assumed or inferred,
with their confidence, so the student can confirm or correct them.

## Physics covered

| Domain                | Figures                                                                                                                                       | Simulation and formulas                                                                                                                                                       |
| --------------------- | --------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Electric circuits** | Resistors, DC sources, capacitors, switches; series, parallel and mixed networks                                                              | Modified nodal analysis: node voltages, branch currents, power balance, equivalent resistance, RC transients, animated current flow, step-by-step reduction                   |
| **Ray optics**        | Convex and concave lenses, concave, convex and plane mirrors, refraction at a plane surface, glass slabs, prisms, total internal reflection   | Lens and mirror formula, magnification, Snell's law, lateral shift, prism deviation; real-is-positive and New Cartesian sign conventions; principal rays redrawn on the print |
| **Mechanics**         | Pendulums, blocks and rolling bodies on inclines, single, Atwood, table and incline pulleys, spring–mass systems, projectiles, 1-D collisions | Exact equations of motion integrated in time, force arrows, energy and motion readouts, worked solutions                                                                      |

## How a figure becomes a simulation

```
page or PDF ─▶ find figures ─▶ route to domain ─▶ detect parts ─▶ read labels ─▶ associate
                                                                                      │
                     live overlay on the page ◀─ simulate + formulas ◀─ segment ◀─────┘
```

1. **Find figures.** A local document-layout model separates figure and text regions.
   Drawing structure and component evidence refine the box; nearby values are kept
   whole while paragraph boundaries limit expansion. See [page detection](docs/page-layout.md)
   for the comparison, configuration and offline model installation.
2. **Route.** Compare circuit, optics and mechanics evidence with bounded scores per
   object type, so repeated false detections at focal dots or grid intersections
   cannot dominate. Read the printed labels, preserve heading evidence when crops
   change, and check lens and refracting-boundary geometry. The student can switch
   the domain.
3. **Detect parts.** YOLO detectors trained for each domain locate resistors, sources,
   lenses, mirrors, prisms, object and image arrows, blocks, pulleys, bobs and more.
4. **Read labels.** Cached RapidOCR models read English labels, numbers and units.
   Native tiles preserve small print; label recognition is batched. Focused retries
   share a two-second OCR target. Harder primary passes can finish within a separate
   five-second limit, and unread values remain visible for correction.
5. **Associate.** Each value is matched to the part it describes (R₁ = 10 Ω,
   f = 15 cm, θ = 15°), with explicit reasons for every rejected candidate.
6. **Segment.** SAM 2.1 cuts out the parts a student can move (optics), so the
   printed drawing itself moves instead of a cartoon replacement.
7. **Simulate.** The domain engine solves and animates the scene and shows its formulas.

The augmented optics canvas currently controls one optical element. Drawings of
coupled lenses remain available for review rather than being simulated as a single lens.

## Requirements

- Windows 10 or 11
- [Git for Windows](https://git-scm.com/download/win) (includes Git LFS)
- [Python 3.12](https://www.python.org/downloads/) with the `py` launcher
- [Node.js 22.12 or newer](https://nodejs.org/)
- About 7 GB of free disk on the drive you clone to, and 8 GB of RAM or more
- Optional: an NVIDIA GPU for faster SAM 2 segmentation

## Getting started

Clone with Git LFS (the trained models are stored with LFS), into a short path on a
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

### Phone camera

```powershell
powershell -ExecutionPolicy Bypass -File .\run.ps1 -Lan
```

Then press **Phone camera** in the app and scan the QR code. Phone and computer must
be on the same Wi-Fi; allow Python on private networks if Windows asks. In this mode
other devices can reach only the photo upload page, nothing else.

### Optional: SAM 2 segmentation

```powershell
powershell -ExecutionPolicy Bypass -File .\tools\setup_sam.ps1
```

Add `-Cpu` on a computer without an NVIDIA GPU. Without SAM 2, optics uses classical
segmentation and everything else works the same.

### Optional: training and evaluation data

The datasets are published as a GitHub Release, not in git. With the
[GitHub CLI](https://cli.github.com/) signed in:

```powershell
powershell -ExecutionPolicy Bypass -File .\tools\fetch_datasets.ps1
```

## Pages in the app

| Address       | What it is                                                           |
| ------------- | -------------------------------------------------------------------- |
| `/`           | Page explorer: upload, live overlays, slot and focus canvas          |
| `/lab.html`   | Circuit and mechanics workspaces (also used inside the focus canvas) |
| `/optics/`    | Augmented optics view with a library of textbook figures             |
| `/phone.html` | Phone capture page (opened from the QR code)                         |
| `/lesson.html` | Lesson player (`?id=` a lesson saved in this browser)               |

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
  tests/          backend test suites
  tools/          training, evaluation and dataset tools
frontend/
  src/hub/        page explorer (home, explorer, slot, focus canvas, phone modal)
  src/phone/      phone capture page
  src/domains/    circuit and mechanics workspaces
  src/shell/      shared workspace shell and the embed bridge
  public/optics/  augmented optics view, ray engines, textbook library
models/           trained detectors, OCR models, SAM 2.1 checkpoint (Git LFS)
fixtures/         test pages and circuits
docs/             design notes and measured results
tools/            setup and dataset scripts
```

## Models

| File                                      | Purpose                                                                         |
| ----------------------------------------- | ------------------------------------------------------------------------------- |
| `models/circuit-textbook-hard-negatives.pt`    | Active circuit detector: YOLO26n, seven classes including galvanometer, 960 px |
| `models/circuit-cvat-2740033-20261124.pt` | Six-class CVAT circuit detector retained as the training baseline             |
| `models/v2_original.pt`                   | Original four-class circuit detector, retained as the training baseline         |
| `models/mechanics.pt`                     | Mechanics detector (21 classes, 960 px)                                         |
| `models/optics.pt`                        | Optics detector (lenses, mirrors, prism, object and image arrows, light source) |
| `models/ocr/rapidocr/*.onnx`              | Text detection, orientation and English/number recognition                      |
| `models/ocr/easyocr/bengali.pth`          | Bengali text recognition                                                        |
| `models/sam2/sam2.1_hiera_tiny.pt`        | SAM 2.1 segmentation                                                            |

`.\.venv\Scripts\python.exe manage.py doctor` checks every model against the sizes and SHA-256 hashes in
`models/manifest.json`. Licenses and notices are in `models/NOTICE.md` and
`models/licenses/`.

The active circuit checkpoint detects resistor, voltage source, capacitor, switch,
ammeter and voltmeter. Both configuration files select it at 960 px. The
[circuit training record](docs/circuit-cvat-2740033/README.md) includes the dataset,
split, metrics, correction audit and commands for further training.

### Pull this version on another computer

Inside an existing clone, stop the server, then run:

```powershell
git switch main
git pull --ff-only origin main
git lfs pull
powershell -ExecutionPolicy Bypass -File .\setup.ps1
.\.venv\Scripts\python.exe manage.py doctor
powershell -ExecutionPolicy Bypass -File .\run.ps1
```

Setup rebuilds the frontend and uses the committed dependency lock. Doctor must
report all nine runtime model entries as `OK`. Remove any old `CIRCUIT_MODEL`
environment override when comparing computers. For a new clone, follow
[Getting started](#getting-started). To verify that both computers have the same
source, compare `git rev-parse HEAD`.

## Configuration

Defaults live in `config.example.yaml`; `config.local.yaml` holds shared local
overrides (no credentials). Useful environment variables:

| Variable                                      | Effect                             |
| --------------------------------------------- | ---------------------------------- |
| `CIRCUIT_MODEL`, `OPTICS_MODEL`               | Use different detector weights     |
| `SAM2_PYTHON`, `SAM2_ROOT`, `SAM2_CHECKPOINT` | Point to another SAM 2 environment |
| `OPTICS_SAM=0`                                | Turn SAM 2 off                     |
| `CIRCUIT_OCR_BACKEND`                         | `hybrid` (default) or `legacy` OCR |

The `hybrid` worker pipeline uses only RapidOCR by default. It does not load or run
EasyOCR unless `ocr.bangla.enabled` is explicitly set to `true` in configuration.
`ocr.rapidocr.mode: batched` keeps native tile geometry and rotation evidence;
`mode: tiled` restores individual label calls. The OCR target does not include
component detection, wire tracing or simulation. Bengali interface translations
work independently of the optional Bengali image reader.

`.\.venv\Scripts\python.exe manage.py serve --port 8001` serves on another port.
Use the project's `.venv` Python for every `manage.py` command: it runs its steps with
the interpreter that started it, and the system Python lacks the project's packages.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest backend/tests
```

```powershell
cd frontend; npm run test:all
```

Browser tests run against a running server: `.\.venv\Scripts\python.exe manage.py browser`.

## Deploying

Share the app from your own computer with a public https link (Cloudflare Tunnel, free),
or run it anywhere as one Docker image (`Dockerfile`, CPU or NVIDIA GPU). Both use public
mode. See [docs/deploy.md](docs/deploy.md).

## Troubleshooting

| Symptom                                          | Fix                                                                                                 |
| ------------------------------------------------ | --------------------------------------------------------------------------------------------------- |
| "Checkpoint is incompatible" or tiny model files | Models were cloned without LFS: run `git lfs install` then `git lfs pull`                           |
| "Only one usage of each socket address"          | Another server uses port 8000: stop it, or `.\.venv\Scripts\python.exe manage.py serve --port 8001` |
| "OpenBLAS error: Memory allocation still failed" | Too little free memory: run only one copy of the app and close heavy programs                       |
| An old page appears                              | Press Ctrl + Shift + R                                                                              |
| Setup fails installing PyTorch                   | The clone path is too long: clone to a short path such as `D:\lp`                                   |
| The phone cannot connect                         | Start with `run.ps1 -Lan`, use the same Wi-Fi, allow Python through the firewall                    |

## Privacy

Uploads live in memory and expire after an hour. Nothing is uploaded to any service.
Saving corrections for training is off unless the student opts in.

## Notes

Recognition can be wrong, especially on small, blurred or handwritten diagrams.
Every value the app could not read with confidence is shown as assumed or inferred,
and connections can be fixed in the workspace's Edit mode. A simulation is a model of
the figure as read, so check it against the problem before relying on the result.
