# Clone and run Physimu

This repository includes the runtime circuit and mechanics detectors, English
and Bengali OCR models, portable configuration, and dependency manifests. No
separate model transfer or training dataset is needed to use the application.
Large model files are stored with Git LFS.

## First run on a friend's Windows laptop

Install these once:

- Git for Windows with **Git LFS** enabled (the installer includes it).
- Python **3.12**, including the Windows **py launcher**. The working laptop
  uses Python 3.12.10.
- Node.js **22.12 or newer**, including npm.

Reopen PowerShell after installation. With access to this private repository:

```powershell
cd $env:USERPROFILE
git clone https://github.com/THE-FOOL-T/physimu.git
cd physimu
powershell -ExecutionPolicy Bypass -File .\run.ps1
```

If the repository is already cloned, run `git pull` inside it, then the same
`run.ps1` command. Keep the terminal open and visit <http://127.0.0.1:8000>.
Press Ctrl+C in that terminal to stop the server.

On the first run, `run.ps1` automatically calls `setup.ps1`. Setup downloads any
Git LFS models not hydrated during clone, creates an isolated `.venv`, checks the
six required model hashes, installs the Python dependencies constrained by
`requirements-windows.lock`, runs `npm ci`, and builds the frontend. Internet is
required for setup; the first install can take several minutes. Later runs reuse
installed dependencies. Changes to the setup scripts or dependency manifests
trigger setup again automatically.

Use a short clone path, such as `$env:USERPROFILE\physimu`. PyTorch has deeply
nested license files; setup checks for an unsuitable checkout path before
installing packages. A short path needs no Windows settings changes.

You can also run setup separately, including after pulling frontend source changes:

```powershell
powershell -ExecutionPolicy Bypass -File .\setup.ps1
```

Installed `.venv` and `node_modules` folders are created on each computer. Build
outputs, caches, uploads, corrections, and training data remain local; none is
needed for a fresh install. A GPU, database, Docker, and Tesseract installation
are unnecessary for the default CPU/hybrid OCR configuration.

## Runtime models and configuration

| File | Purpose |
| --- | --- |
| `models/v2_original.pt` | Circuit symbol detector. |
| `models/mechanics.pt` | Mechanics detector (yolo26s, 2026-11-21; run at `input_size: 960`). |
| `models/ocr/rapidocr/PP-OCRv6_det_small.onnx` | Text detector. |
| `models/ocr/rapidocr/ch_ppocr_mobile_v2.0_cls_mobile.onnx` | Text orientation. |
| `models/ocr/rapidocr/PP-OCRv6_rec_small.onnx` | Numbers and Latin text recognition. |
| `models/ocr/easyocr/bengali.pth` | Bengali text recognition. |

The other local detector checkpoints are included for reproducibility. Required
runtime hashes are in `models/manifest.json`. The Bengali hybrid path uses
recognition only; CRAFT and English EasyOCR weights are unnecessary.

The tracked `config.local.yaml` matches the owner's current mechanics settings:

```yaml
mechanics:
  weights: models/mechanics.pt
  validation_status: synthetic_only
```

Paths resolve from the project root, so the clone can have any folder name.
Other defaults are in `config.example.yaml`: hybrid OCR, CPU, and two inference
threads. `CIRCUIT_*` and `MECHANICS_MODEL` environment variables can override those
paths. Remove stale overrides when comparing two computers.

No `.env` file or API key is required for normal use. There was no project `.env`
file on the working laptop when this bundle was prepared. Optional external
label-reading services remain off by default; see [label reader](label_reader.md)
and [mechanics handwriting](mechanics/handwriting.md) for their separate setup.
Use each developer's own environment variables for credentials.

## Check that it matches the working laptop

```powershell
.\.venv\Scripts\python.exe manage.py doctor
```

All six manifest entries must report `OK`. Initial model loading can take tens
of seconds after starting the server. At <http://127.0.0.1:8000/api/health>, expect
`ocr_backend: hybrid`, `detector: ready`, `ocr: ready`, and both OCR workers ready
before comparing circuit uploads. This endpoint reports circuit/OCR readiness;
also select Mechanics and analyze the same image when checking mechanics.

| Symptom | Action |
| --- | --- |
| A model is missing or contains an LFS pointer | Run `git lfs install`, `git lfs pull`, then rerun setup. |
| LFS download is denied | Sign into Git with an account that has access to this private repository. Check the repository owner's LFS storage/bandwidth availability. |
| Wrong model size/hash | Restore the tracked model with `git lfs pull`; inspect local changes if it remains modified. |
| `py -3.12` is unavailable | Install Python 3.12 with its launcher and reopen PowerShell. |
| Node/npm is unavailable or too old | Install Node.js 22.12 or newer and reopen PowerShell. |
| A Python/npm installation fails | Fix the first displayed error, then rerun `run.ps1`; failed setup is not marked complete. |
| Port 8000 is already in use | Stop the previous Physimu server before starting another. |
| Source changed after `git pull`, but the UI looks old | Rerun `setup.ps1` to rebuild the frontend. |
| Health is ready, but a diagram is wrong | Compare the same original image, review warnings, and use Edit. Ready models do not guarantee correct recognition. |

Use the same Git commit, bundled models, and settings when comparing computers.
CPU/OS differences can affect speed and the work completed within the 25-second
analysis budget. The mechanics checkpoint is synthetic-only; cloning the bundle
does not improve its documented real-image limitations.

Linux/macOS manual commands are in the [README](../README.md). The Windows
dependency lock is for Python 3.12 on Windows x64; other platforms remain
unverified. Model notices and upstream license texts are retained under `models/`.

## Historical setup record

Earlier source-only and model-bundled import details are preserved in
[IMPORT.md](IMPORT.md). Its no-weights policy describes the original import,
before the owner authorized distributing runtime models in this repository.
