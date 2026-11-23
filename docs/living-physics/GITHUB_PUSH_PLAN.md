# Living Physics: GitHub push plan and master prompt

Part 1 explains why a clone is hard to run elsewhere and what was already fixed.
Part 2 is the prompt to paste into the coding agent (Antigravity) that creates the
repository and pushes it in about 20 commits. Part 3 is what the partner does after
cloning.

---

## Part 1. Why "it works on my PC" breaks on another PC

| # | Problem | What happens on the partner's PC | How this repo handles it |
| --- | --- | --- | --- |
| 1 | Models are large binary files (8 files, about 470 MB) | Plain git rejects files over 100 MB (`bengali.pth` is 206 MB). Cloning without Git LFS gives 130-byte pointer files, and the detectors fail as "incompatible checkpoint". | Every `*.pt`, `*.pth` and `*.onnx` goes through Git LFS (`.gitattributes`). `setup.ps1` runs `git lfs pull`; `manage.py doctor` checks every model's SHA-256 against `models/manifest.json`. |
| 2 | `.venv` is not portable | It hard-codes this PC's Python (`D:\python here`) and project path. Copying it fails. | `.venv/` is ignored. `setup.ps1` builds a fresh one from `requirements-windows.lock` with exact versions. |
| 3 | `node_modules` and `frontend/dist` are machine builds | Copied ones break, and they are huge. | Ignored. `setup.ps1` runs `npm ci` (exact `package-lock.json`) and `npm run build`. |
| 4 | Exact toolchain versions | Other Python or Node versions resolve different PyTorch, OpenCV and Vite builds. | Setup requires Python 3.12 (with the `py` launcher) and Node 22.12+, and stops with a clear message otherwise. |
| 5 | SAM 2 lived in another project's environment (`<prototype-workspace>`) | Those paths don't exist there. | Fixed: the server looks for `$SAM2_PYTHON`, then `.venv-sam` in the repo (`tools/setup_sam.ps1` creates it), then the old path. Without SAM, optics falls back to classical segmentation and everything still runs. The SAM checkpoint is in LFS. |
| 6 | Windows path length | PyTorch installs very deep folders; clones in long paths fail. | `setup.ps1` warns. Clone into a short path on a drive with about 7 GB free, such as `D:\lp`. |
| 7 | Memory (8 GB laptops) | Each process reserved OpenBLAS buffers for every core, so "OpenBLAS error: Memory allocation still failed". | Fixed: `manage.py serve` caps BLAS/OMP/MKL threads at 2. Run only one copy of the lab. |
| 8 | Port 8000 already in use, stale browser cache | "Only one usage of each socket address", or an old page shown. | Pages are served `no-cache`. Stop the other server, or use `python manage.py serve --port 8001`. |
| 9 | Datasets (about 630 MB) and copyrighted textbook scans | Too big for git; real scans should not be public. | Kept out of git and shipped as GitHub Release assets. `tools/fetch_datasets.ps1` downloads them. The app runs without them. Keep the repository **private**. |
| 10 | LFS quota | Every clone downloads about 470 MB of LFS data from GitHub. | Check **GitHub → Settings → Billing and licensing → Git LFS** before pushing. Quotas have changed over time; if bandwidth runs out, clones get pointer files until it resets or you buy data packs. |
| 11 | Firewall (phone camera) | The phone can't reach the PC. | Allow Python on **private** networks when Windows asks. Only the phone upload page is reachable from other devices. |
| 12 | Line endings | CRLF vs LF churn and hash-test failures. | `.gitattributes` forces LF for text and binary for images, PDFs and zips. |

What goes where:

* **In git (normal):** all source, configs, scripts, tests, docs, fixtures, small images
  (samples, optics library, demos, fonts), `config.local.yaml` (portable, no secrets).
* **In git through LFS:** everything in `models/` (`*.pt`, `*.pth`, `*.onnx`).
* **In a GitHub Release (not git):** `data/generated_mechanics`, `data/real_pool`,
  `data/eval/optics`, `data/datasets/*.zip`, defined in `tools/datasets.json`.
* **Never:** `.venv`, `.venv-sam`, `node_modules`, `frontend/dist`, `.cache`, logs,
  `dist-data`, `__pycache__`, `*.egg-info`, `.env`.

---

## Part 2. Master prompt for Antigravity

Copy everything inside the box.

````text
You are preparing the local project E:\Physics_Simulation ("Living Physics") for
GitHub so that a project partner can clone it on another Windows PC and run it with
setup.ps1. Work in PowerShell. Read docs/living-physics/MERGE.md and
docs/living-physics/GITHUB_PUSH_PLAN.md (Part 1) first.

GOAL
Create a PRIVATE GitHub repository and push the project as about 20 logical commits,
with all models in Git LFS and large datasets as Release assets. The final pushed
tree must equal the current working tree, excluding ignored files.

HARD RULES
1. Do not modify, move or delete any project file except where a step below says so.
   Do not "clean up", reformat or refactor anything.
2. Never commit: .venv/, .venv-sam/, node_modules/, frontend/dist/, .cache/,
   dist-data/, __pycache__/, *.egg-info/, *.log, .env. The existing .gitignore
   already handles these. Do not weaken it.
3. Models MUST go through Git LFS. Before the first commit that contains models, run
   "git lfs install" and confirm .gitattributes routes *.pt, *.pth, *.onnx to LFS.
   After staging models, run "git lfs status" and check that every models/ file shows
   as LFS. No file over 50 MB may be committed as a normal git blob.
4. Do not commit data/generated_mechanics, data/real_pool images, data/eval/optics
   outputs or data/datasets/*.zip. They are ignored on purpose and go to a Release.
5. Before ANY git operation, make a safety copy:
     robocopy E:\Physics_Simulation E:\Physics_Simulation_backup /E /XD .venv .venv-sam node_modules dist .cache __pycache__
   (robocopy exit codes below 8 mean success.)
6. Ask me before: creating the GitHub repository, the first push, and creating the
   Release. Show me the exact command first.
7. Commit messages: Conventional Commits (feat:, fix:, chore:, docs:, test:), with a
   short body saying what and why. No tool or AI names in messages.
8. If any check below fails, stop and report. Do not work around it.
9. DRIVE C IS ALMOST FULL (about 8 GB free). Write nothing to C:. All copies, test
   clones, caches and temporary files go on E:. At the start of EVERY PowerShell
   session you open, run:
     New-Item -ItemType Directory -Force E:\lp-cache\pip, E:\lp-cache\npm, E:\lp-cache\tmp | Out-Null
     $env:PIP_CACHE_DIR = 'E:\lp-cache\pip'
     $env:npm_config_cache = 'E:\lp-cache\npm'
     $env:TEMP = 'E:\lp-cache\tmp'; $env:TMP = 'E:\lp-cache\tmp'
   Before any step that downloads or installs, check C: still has at least 5 GB free:
     "{0:N1} GB free on C" -f ((Get-PSDrive C).Free/1GB)
   and stop if it does not.

STEP 0: Preflight
- git --version; git lfs version; gh --version (install the GitHub CLI if missing:
  winget install GitHub.cli, then gh auth login).
- cd E:\Physics_Simulation; confirm there is no .git folder yet.
- Make the safety copy (rule 5).
- .\.venv\Scripts\python.exe manage.py doctor  -> must say "All 8 bundled models match".

STEP 1: Initialise
- git init -b main
- git lfs install --local
- git config core.autocrlf false
- git status --short | Measure-Object   (sanity: no .venv or node_modules entries)

STEP 2: Commits. Stage only the listed paths with
"git add -- <paths>". Before each commit, run "git status --short" and make sure
nothing unexpected is staged. Paths that a later commit owns must not be added
early. Files whose final version contains later work are committed once, in the
commit that owns them; intermediate commits are history snapshots, and only the
final commit is guaranteed to run.

 1  chore: repository hygiene and LFS rules
    .gitignore .gitattributes
 2  chore(models): bundle runtime models through Git LFS
    models/   (all files, including models/sam2 and models/optics_data.yaml)
    -> run "git lfs ls-files" and confirm 12 LFS files (8 runtime models plus
       4 training bases or duplicates).
 3  feat(core): shared backend core, configuration and packaging
    backend/__init__.py backend/config.py backend/inference.py backend/core/
    bootstrap.py __init__.py analyze.py pyproject.toml requirements.txt
    requirements-windows.lock requirements-ocr-hybrid.txt Makefile
    config.example.yaml config.local.yaml
 4  feat(app): local API, analysis jobs and limits
    backend/app/__init__.py backend/app/main.py backend/app/analysis.py
    backend/app/jobs.py backend/app/limits.py backend/app/warmup.py
 5  feat(circuit): circuit recognition, netlist and MNA solver
    backend/domains/circuit/   EXCEPT backend/domains/circuit/unit_merge.py
    backend/pipeline/ backend/solver/
 6  feat(mechanics): mechanics perception domain
    backend/domains/mechanics/
 7  feat(optics): optics perception domain with SAM 2 worker
    backend/domains/optics/
    backend/domains/__init__.py      (registers circuit, mechanics, optics)
 8  feat(circuit): read split and context-implied source values
    backend/domains/circuit/unit_merge.py
 9  feat(page): multi-figure page store, layout and domain routing
    backend/page/
10  feat(server): extended server with optics, page and phone routes
    backend/app/server.py backend/app/lan_guard.py backend/app/network.py
    manage.py run.ps1 setup.ps1
11  feat(lab): circuit and mechanics workspace frontend
    frontend/package.json frontend/package-lock.json frontend/tsconfig.json
    frontend/vite.config.ts frontend/playwright.config.ts frontend/lab.html
    frontend/mechanics-dev.html frontend/mechanics-dev.config.mjs
    frontend/src/main.ts frontend/src/env.d.ts frontend/src/types.ts
    frontend/src/domains/ frontend/src/shell/  EXCEPT embed.ts and embed.css
    frontend/src/i18n/ frontend/src/overlay/ frontend/src/solver/ frontend/src/ui/
    frontend/src/shared/ frontend/public/demos/ frontend/public/fonts/
    frontend/scripts/mechanics-evaluate.ts frontend/scripts/mechanics-simulate.ts
12  feat(optics-ui): augmented optics view, ray engines and textbook library
    frontend/public/optics/
13  feat(embed): run lab and optics inside the page explorer
    frontend/src/shell/embed.ts frontend/src/shell/embed.css
14  feat(hub): page explorer with live overlays, slot and focus canvas
    frontend/index.html frontend/src/hub/ frontend/public/samples/
15  feat(phone): phone capture page and QR hand-off
    frontend/phone.html frontend/src/phone/
16  test(backend): backend test suites and fixtures
    backend/tests/ fixtures/
17  test(frontend): unit, optics engine and browser tests
    frontend/tests/ frontend/browser-tests/
    frontend/scripts/shoot.mjs frontend/scripts/shoot-full.mjs
    frontend/scripts/shoot-qr.mjs frontend/scripts/explore-run.mjs
    frontend/scripts/probe-overlay.mjs
18  chore(tools): training, evaluation and dataset tooling
    tools/ backend/tools/
    data/class_schema.yaml data/mechanics_class_schema.yaml data/maps/
    data/eval/ data/datasets/README.md data/real_pool/README.md
    (only non-ignored files will stage; that is expected)
19  docs: architecture, results and merge record
    docs/
20  docs: Living Physics README and onboarding
    README.md
 - Finally: git status --short must print nothing. If anything is left, list it and
   ask me which commit it belongs to. Do not add it on your own.

STEP 3: Verify before pushing
- git lfs ls-files | Measure-Object  -> 12
- git count-objects -vH   (the pack must be small; models live in LFS)
- Largest normal blobs:
    git rev-list --objects --all | git cat-file --batch-check="%(objecttype) %(objectsize) %(rest)" | Where-Object { $_ -like "blob *" } | Sort-Object { [long]($_.Split(" ")[1]) } -Descending | Select-Object -First 10
  -> nothing over 10 MB.
- Fresh-clone test on this PC (proves the partner experience). Everything on E:;
  needs about 7 GB there. Set the rule 9 cache variables first, in the same session:
    git clone E:\Physics_Simulation E:\lp-test
    cd E:\lp-test; git lfs pull
    .\.venv does not exist here, which is expected.
    powershell -ExecutionPolicy Bypass -File .\setup.ps1
    .\.venv\Scripts\python.exe -m pytest backend/tests -q
  -> everything passes. Report the count. With a real .git present, the five
     test_independence checks that need git must now pass too.
  Then delete E:\lp-test and E:\lp-cache (ask me first), and report the free space
  on C: and E: before and after.

STEP 4: GitHub (ask me first)
- gh repo create living-physics --private --source . --remote origin
- git push -u origin main     (LFS objects upload first; about 470 MB)
- gh repo edit --add-topic physics-simulation --add-topic education
- Invite the partner: gh api -X PUT repos/<owner>/living-physics/collaborators/<partner-login> -f permission=push

STEP 5: Datasets release (ask me first)
- powershell -ExecutionPolicy Bypass -File .\tools\pack_datasets.ps1
- gh release create data-2026-11-23 dist-data\*.zip --title "Datasets 2026-11-23" --notes "Training and evaluation data. Not needed to run the app."
- Confirm the release tag equals "release" in tools/datasets.json.

STEP 6: Report
- Repository URL, commit list (git log --oneline), LFS file count and size, Release
  URL, fresh-clone test results, and anything you skipped and why.
````

---

## Part 3. What the partner does

Prerequisites: Windows 10/11, Git for Windows (includes Git LFS), Python 3.12 from
python.org with the `py` launcher, Node.js 22.12+, about 6 GB of free disk, and
8 GB of RAM or more. Use any short path on a drive with about 7 GB free (`D:\lp` below).

```powershell
git lfs install
```

```powershell
git clone https://github.com/<owner>/living-physics.git D:\lp
```

```powershell
cd D:\lp; powershell -ExecutionPolicy Bypass -File .\run.ps1
```

The first run downloads the LFS models, builds `.venv`, installs dependencies, builds
the frontend and starts the server. Open <http://127.0.0.1:8000>.

Optional:

* SAM 2 for optics: `powershell -ExecutionPolicy Bypass -File .\tools\setup_sam.ps1`
  (add `-Cpu` without an NVIDIA GPU).
* Datasets for training or evaluation: `gh auth login`, then
  `powershell -ExecutionPolicy Bypass -File .\tools\fetch_datasets.ps1`.
* Phone camera: `run.ps1 -Lan`.

Working together:

* Branch per change: `git switch -c feat/<topic>`, push, open a pull request.
* After pulling changes to `requirements-windows.lock`, `package-lock.json`,
  `setup.ps1` or `pyproject.toml`, `run.ps1` reruns setup on its own (it fingerprints
  those files).
* A new or retrained model goes in `models/` (LFS picks it up). Add its SHA-256 to
  `models/manifest.json` so `manage.py doctor` verifies it.
* Imported circuit algorithm files are hash-pinned by
  `backend/tests/test_independence.py`. Put improvements in new modules (see
  `backend/domains/circuit/unit_merge.py`) or record a deliberate change as in
  `docs/living-physics/MERGE.md`.
