# Release test set

Figures the system has never seen, used once to measure the release version for the
paper. They must not be used for training, tuning or debugging, before or after the
run. If a figure fails, record it; do not change the code to make it pass and run
again.

## What to collect

30–50 figures, roughly a third from each domain:

- **Circuits:** resistor networks with a cell or battery and printed values.
- **Optics:** one lens or mirror with an object arrow (and its image, if drawn).
- **Mechanics:** pendulum, incline, projectile, pulley or spring diagrams.

Good sources, in order:

1. Figures you draw yourselves, on paper (photographed) or in a drawing tool.
2. Figures from an openly licensed book, such as OpenStax *College Physics*
   (CC BY 4.0). Record the book, chapter and figure number.
3. Photos of HSC textbook pages, to measure real use. These cannot be published: keep
   them local and say so in the paper.

Do not reuse anything from `fixtures/`, `frontend/public/` or `data/`; `freeze`
rejects copies and near-copies of those.

## Steps

1. Put the images in `images/` with short names (`c01.jpg`, `o01.png`, `m01.jpg`, …).
2. For each image, add a row to `gold.json` (copy `gold.example.json`):
   - `domain`: `circuit`, `optics` or `mechanics`;
   - `kind`: the main element, for example `concave_mirror`, `convex_lens`,
     `pendulum`, `incline`, or for circuits a component such as `resistor`;
   - `values`: every number printed on the figure that the simulation needs (in the
     units printed), for example `[6, 3, 2, 12]` for three resistors and a 12 V cell;
   - `source`: where the figure came from.
3. Freeze it before running anything:

   ```powershell
   .venv\Scripts\python.exe -m backend.tools.release_eval freeze
   ```

4. Run it once, on the release version:

   ```powershell
   .venv\Scripts\python.exe -m backend.tools.release_eval run
   ```

   `results.md` holds the table for the paper; `results.json` has every figure.

Commit `gold.json`, `manifest.json` and the results. The `images/` folder is not
committed, because some figures cannot be published; publish your own drawings and
the openly licensed ones on Zenodo with the dataset.
