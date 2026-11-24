# Datasets

The circuit CVAT task 2740033 archives are committed through Git LFS:

- `circuit_cvat_2740033_yolo_20261124.zip`: corrected portable YOLO dataset,
  99 images and 99 label files, plus the split manifest and original annotations.
- `circuits_cvat_2740033_annotations_20261124.zip`: unchanged original CVAT export.

Run `git lfs pull` to download them. See the
[circuit training record](../../docs/circuit-cvat-2740033/README.md) for extraction,
integrity checks and training commands.

Other archives live in the GitHub Release named in `tools/datasets.json`.
Run `tools/fetch_datasets.ps1` to download those and unpack the rest of `data/`.
Datasets are needed only for training and evaluation; the app runs without them.
