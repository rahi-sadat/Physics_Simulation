# Living Physics merge record (2026-11-22)

Living Physics combines three working projects into one local lab. Their code was
copied, not rewritten. This note records where each part came from and every
deliberate change to imported files.

## Sources

| Part | Source | Now lives in |
| --- | --- | --- |
| Circuit + mechanics lab, shared OCR, jobs, models | `D:\Physics_Mecha` (Physimu; its circuit domain is circuit-sim refactored into `domains/circuit`) | whole repository base |
| Optics perception (detector, OCR association, axis/prism geometry, ray vectorizer, SAM 2 client) | `D:\optics-simulation\optics-sim\backend` | `backend/domains/optics/` |
| Augmented optics view and ray engines | `optics-sim\web` | `frontend/public/optics/` (served at `/optics/`) |
| Optics textbook library | `optics-sim\textbook_diagrams` | `frontend/public/optics/library/` |
| Optics detector + class list | `optics-sim\models` | `models/optics.pt`, `models/optics_data.yaml` |
| SAM 2.1 tiny checkpoint | `<prototype-workspace>\checkpoints` | `models/sam2/` |
| Optics evaluation outputs | `optics-sim\evaluation` | `data/eval/optics/` |
| Optics engine tests | `optics-sim\tests` | `frontend/tests/optics/` (`npm run test:optics`) |
| CVAT mechanics annotations | `D:\Physics_Mecha\mechanics_annotated_from_cvat_20261120.zip` | `data/datasets/` |

The OCR models (RapidOCR ONNX, Bengali `bengali.pth`) were byte-identical in both
projects and are kept once in `models/ocr/`.

SAM 2 itself (the `sam2` package with CUDA PyTorch) still runs in the earlier prototype
environment as a separate worker process. Set `SAM2_PYTHON` and `SAM2_ROOT` to move it.
Without SAM the optics view falls back to classical segmentation.

## New parts

* `backend/page/`: page store (images and PDFs at up to 3200 px), multi-figure layout
  (ink components, labels joined to their figure, paragraphs never seed a figure),
  domain routing (each crop is scored by all three detectors), figure crops, and the
  phone hand-off API.
* `backend/app/server.py`: the served app. It wraps the imported `backend.app.main`
  (kept byte-identical) with the optics and page routers, the LAN guard and SAM warm-up.
* `backend/app/lan_guard.py`: with `--lan`, other devices reach only the phone page and
  its upload endpoint.
* `backend/domains/circuit/unit_merge.py`: installed in front of circuit association.
  It joins split OCR tokens ("230" + "V") and reads a lone number beside a source as
  volts, at reduced confidence. The pinned association code is unchanged.
* `frontend/src/hub/`: the page explorer at `/` (home, explorer, slot, focus canvas,
  phone QR modal, hero physics plate). `frontend/src/phone/` is the phone capture page.
* `frontend/src/shell/embed.ts` and `embed.css`: the bridge that lets the lab run inside
  the explorer (`?embed=overlay|focus&src=<crop>`), loaded by `lab.html` after `main.ts`.
* Optics embed bridge appended to `frontend/public/optics/aug/app.js`, with matching CSS.

## Deliberate changes to imported files

* `frontend/index.html` is now the hub; the previous page is `frontend/lab.html`.
  Browser specs navigate to `/lab.html`. `layout.spec.ts` is recorded in
  `docs/mechanics/m7-moves.json` `post_m7_updates`; the others are listed in
  `LIVING_PHYSICS_ENTRY_FILES` in `backend/tests/test_independence.py`.
* `frontend/vite.config.ts`: multi-page build (hub, lab, phone).
* `frontend/package.json`: hub dependencies (`qrcode`, Manrope, Geist Mono) and
  `test:optics` / `test:all` scripts.
* `manage.py`: serves `backend.app.server:app` and accepts `--lan` and `--port`.
* `run.ps1`: `-Lan` switch.
* `backend/domains/__init__.py`: registers optics and installs `unit_merge`.
* `backend/tests/mechanics/test_domains.py`: the registry now lists optics.
* `models/manifest.json`: adds the optics detector and the SAM 2.1 checkpoint.
* Optics files: paths made relative for `/optics/`, the repository root moved to
  `parents[3]`, and the SAM worker exits when its server exits.

## Known limits

* Five independence tests need this folder to be a git repository with LFS-tracked
  models. They fail until `git init` and the LFS setup are done.
* Overlay alignment relies on each workspace reporting where its figure image sits.
  The circuit lab may display one region of a crop; the bridge maps it back.
* Circuit wire tracing on small or blurry scans can leave branches disconnected. The
  lab then shows the warnings and lets the student fix connections in Edit.
