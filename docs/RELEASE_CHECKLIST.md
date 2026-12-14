# Release checklist for the public repository and the SoftwareX submission

✅ done  ☐ to do  ⚠ needs a decision from both authors

## Step 1. Safety and repository basics (no code changes)

- ✅ Backup in `E:\Physics_Simulation_backup`: `repo-mirror.git` (every branch and
  LFS object), `uncommitted-changes.patch`, `untracked-files.tar`, `HEAD-at-backup.txt`.
  The older 23 Nov copy was moved to `old-snapshot-20261123/`.
- ✅ `LICENSE.txt`: GNU AGPL-3.0, required because the detectors use Ultralytics.
- ✅ `NOTICE.md`: copyright line, what the licence covers, and what keeps its own terms.
- ✅ `CITATION.cff`
- ✅ `CONTRIBUTING.md`
- ✅ `README.md` rewritten: purpose and audience, Docker, Ask panel, evaluation,
  data, licence, authors, limitations.
- ✅ `docs/ASSET_SOURCES.md`: the source of every tracked image.
- ✅ `.gitignore` now ignores `output/` and `tmp/`; those folders and the local launch settings (272 files)
  were removed from the index. They are still on disk, and no code or test reads them.
- ⚠ All three authors (Rahi Sadat Ruhan, Md. Torikul Islam, Safin Ahmmed) agree to
  AGPL-3.0 and to the copyright line. The circuit code came
  from THE-FOOL-T/circuit-sim, so its author must agree too.
- ☐ Commit on a branch, review together, merge into `main`.

## Step 2. Copyright

- ✅ Removed the Shutterstock, tuition-site, NCERT and NCTB images (list in
  `docs/ASSET_SOURCES.md`). Samples, test pages and the mechanics menu now use
  figures the project drew or generated; `draw_sample_circuits.py` makes the circuits.
- ✅ Removed imported demo files recorded in `docs/import-revisions.json` (`removed`),
  and `test_independence.py` checks that list.
- ✅ Revision row for `frontend/public/demos/index.json` added with its commit hash.
- ☐ On the exercise page (shrunk to 91%), the drawn parallel circuit is read as
  2, 3 and 2.7 Ω instead of 6, 3 and 2 Ω. The same figure at full size, and the
  series-parallel circuit on the chapter page, are read correctly. Try a larger
  label font in `draw_sample_circuits.py`, or look at the reader's small-text handling.
- ✅ The two mammothmemory.net lens figures are redrawn by
  `backend.tools.optics.draw_regression_figures`; both regression tests pass on them.
- ☐ Optional: draw new figures to bring back the six optics regression cases removed
  with the Shutterstock and tuition-site images.
- ☐ Record where `demos/loaded-bridge.png`, `demos/mixed-network.png` and
  `fixtures/mechanics/textbook/pendulum.png` came from.
- ⚠ Decide which internal documents stay public (for example
  `docs/Circuit_Atelier_Architecture_and_Simulation_Report.docx`,
  `docs/defence-evidence.md`, review notes).
- ✅ `backend/tests/mechanics/assets/README.md` and `body_masks.json` now say the masks
  were measured with an AI coding assistant and are not yet reviewed by a person.
  Reviewing them by eye would make them gold labels. The SoftwareX generative-AI
  declaration must mention this.

## Step 3. Data and models

- ☐ Build the public dataset package: generated images, the authors' own photos and
  all labels under CC BY 4.0. For textbook images, labels plus book and page only.
  Deposit on Zenodo for a DOI. SoftwareX requires either a data link or a statement
  explaining why the data cannot be shared.
- ☐ Move model weights from Git LFS to a GitHub Release or Zenodo, with a download
  script that checks `models/manifest.json`. Free GitHub LFS bandwidth runs out
  quickly on a public repository.

## Step 4. Evidence

- ✅ Release test tooling: `data/release-test/` and `backend.tools.release_eval`
  (`freeze` records hashes and rejects copies of development images; `run` refuses a
  changed set and writes the results table).
- ☐ Collect 30–50 unseen figures with their printed values in `gold.json`, freeze them,
  and run once on the release version. Add the table to the README and the paper.
- ☐ Run `backend/tools/leakage.py` and report the overlap.
- ☐ Classroom use: a short study with students outside the team (consent forms,
  predict-first task, logged results).

## Step 5. Public release

- ✅ GitHub Actions (`.github/workflows/tests.yml`): lint, backend tests without the LFS
  models (model tests skip), frontend unit tests, type check and build.
- ✅ `src/` folder: not needed. Published SoftwareX software keeps its code at the top
  level too (for example OneHealthPlus uses `app/`, `ml_server/`), so `backend/` and
  `frontend/` stay where they are.
- ☐ Remove textbook images, `output/`, `tmp/` and stock images from **all** history
  (`git filter-repo`). Both authors re-clone afterwards. Keep the backup until the
  paper is accepted.
- ☐ Tag `v1.0.0`, make the repository public, connect Zenodo, and add the DOI to
  `CITATION.cff` and the README.
- ☐ Write the paper in the SoftwareX Original Software Publication template (at
  most 4,000 words and 6 figures, code metadata table, highlights, AI declaration).
