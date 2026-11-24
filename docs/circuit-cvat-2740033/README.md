# Circuit detector handoff: CVAT task 2740033

The app uses `models/circuit-cvat-2740033-20261124.pt` at 960 px on CPU.
It is YOLO26 nano fine-tuned from the preserved `models/v2_original.pt`, with
these class IDs: 0 resistor, 1 voltage_source, 2 capacitor, 3 switch,
4 ammeter, 5 voltmeter. Both `config.example.yaml` and the tracked
`config.local.yaml` select this checkpoint. Environment overrides still take priority.

Model SHA-256: `7f1b40e15fbb22c22b0fccaed174bc6820dde05f4ee872b3f0cacbb604aca1af`.
`manage.py doctor` verifies this and the eight other runtime model entries.
The [Windows setup guide](../portable_setup.md) covers installing and pulling the app.
Training data is unnecessary for running it; Git LFS downloads the selected weights.
The [validation record](VALIDATION.md) lists the handoff checks and their results.

## Included training work

- [Model card](../../models/circuit-cvat-2740033-20261124.MODEL_CARD.md) and
  [training summary](../../models/circuit-cvat-2740033-20261124.training.json).
- [Corrected YOLO dataset](../../data/datasets/circuit_cvat_2740033_yolo_20261124.zip):
  99 images, 99 image-specific label files, 916 boxes, original CVAT XML,
  preview, hashes and the exact 79-image train / 20-image validation split.
- [Original CVAT export](../../data/datasets/circuits_cvat_2740033_annotations_20261124.zip),
  unchanged, and [archive checksums](../../data/datasets/circuit_cvat_2740033.sha256).
- [Preparation tool](../../tools/prepare_circuit_cvat.py),
  [training tool](../../tools/train_circuit_cvat.py), and the conversion regression tests.
- [50-epoch history](results.csv), [learning curves](results.png),
  [confusion matrix](confusion_matrix.png), [baseline metrics](baseline_validation.json),
  [candidate metrics](candidate_validation.json), [correction audit](filename_fix_audit.json),
  [historical resume arguments](historical_resume_args.yaml), and the
  [preliminary](training-preliminary.txt) / [corrected](training-corrected.txt) logs.

Published manifests use relative paths. The dataset's image bytes, annotation
geometry, labels and split are unchanged by packaging. Source paths and archive
timestamps were made portable. Intermediate optimizer checkpoints, virtual environments,
node_modules, caches and compiled frontend files are regenerated locally; the
selected best weights and training evidence above are included.

## What was trained and measured

The run completed 50 recorded epochs. A filename-stem collision affected one
training image in the preliminary conversion. The importer was fixed to prefix
every filename with its CVAT frame ID, yielding 99 distinct labels. Recovery used
the epoch-36 checkpoint and continued for 14 epochs on the corrected dataset.
Best-checkpoint selection restarted after the fix; the selected model is epoch 44.
Validation images and labels did not change.

On the same 20 validation images, the repository evaluator measured mAP50
0.4819 for the original model and 0.7906 for this model; mAP50-95 was 0.4081 and
0.5901 respectively. These are validation results used for model selection.
All 99 images overlap the old frozen99 set, so it cannot serve as an independent
test for this model. Capacitors have no validation examples; there is just one
validation ammeter and one voltmeter, and the voltmeter was missed at confidence 0.25.
The model card retains annotation observations for future review.

## Extract and train a new candidate

From the repository root, after setup:

```powershell
git lfs pull
Expand-Archive -LiteralPath data/datasets/circuit_cvat_2740033_yolo_20261124.zip -DestinationPath data/real_pool/circuit_cvat_2740033_20261124_fixed
.\.venv\Scripts\python.exe -m tools.train_circuit_cvat --data data/real_pool/circuit_cvat_2740033_20261124_fixed/data.yaml --weights models/v2_original.pt --project .cache/circuit-cvat-new-run --epochs 50 --imgsz 960 --batch 1 --threads 4 --device cpu
```

Use a new extraction directory if that destination already exists. The trainer
checks the owner-review flag, split isolation, and every image and label hash.
This starts a fresh fine-tuning run on the corrected conversion; it does not replay
the historical conversion error or promise byte-identical weights. It saves a
separate candidate and does not change the app's selected weights. The historical
resume arguments are an audit record, not a command to resume missing cache files.

The archive already contains the owner's confirmed completeness review and exact
split. To prepare another CVAT export, use `python -m tools.prepare_circuit_cvat
--help`; only pass `--reviewed` after actual owner confirmation for that export.
