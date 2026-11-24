# Handoff validation

Checked on the working Windows / Python 3.12 environment before publishing:

- Backend suite: **725 passed, 6 skipped**. One dependency deprecation warning;
  a background OCR worker also logged a shutdown message after the assertions completed.
- Frontend TypeScript suite: **205 passed**.
- Optics engine suite: **65 passed**; augmented view: **119 checks passed**;
  scene adapter tests passed.
- `npm run build`: passed TypeScript checking and the production Vite build.
- `manage.py doctor`: all **9** runtime model sizes and SHA-256 hashes match.
- `git lfs fsck`: passed; the selected model and both dataset ZIPs use LFS.
- Changed Python files: Ruff lint and formatting passed. Repository-wide style
  checks still report 27 existing lint findings in eight unchanged optics/tool
  files and 26 existing files needing formatting.
- Corrected dataset ZIP: CRC passed, 99 image hashes and 99 label hashes verified.
  Its relative `data.yaml` resolved correctly after extraction in a temporary folder.
- Runtime smoke: the configured six-class model loaded at 960 px and detected an
  ammeter through the application's circuit detector. The page router selects
  the same weights and input size.
- Running server: HTTP 200; detector, hybrid OCR and both OCR workers ready.

The imported implementation checks remain in place. The configuration protection
now permits the two owner-requested changes (circuit checkpoint and 960 px input)
while still checking every other original configuration byte. The mechanics
environment test compares circuit settings before and after its override, so it
continues testing isolation without pinning an obsolete circuit checkpoint.
