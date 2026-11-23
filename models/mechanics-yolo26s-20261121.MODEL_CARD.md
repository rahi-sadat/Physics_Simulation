# Mechanics detector — yolo26s, 2026-11-21

Installed as `models/mechanics.pt` (copy: `models/mechanics-yolo26s-20261121.pt`).
SHA-256: `a9b8e818e3ae78ac24c3e7d8456a43c693aad161f2120ec300f060eb46509dd7` · 20.4 MB.
Replaces the owner600 model (SHA-256 `4b1fab05…`, removed 2026-11-21; in git history).

- Architecture: YOLO26s (9.5M parameters, 20.8 GFLOPs), from `models/yolo26s.pt`; Ultralytics 8.4.193.
- Classes: the 21-class schema in `data/mechanics_class_schema.yaml`.
- Inference: `input_size: 960`, confidence 0.25 (see `config.example.yaml`).
- Scope: pendulum, inclined plane, projectile motion.

## Training data

- 760 synthetic pages from `backend/tools/mechanics/synth` (v2 re-boxed + v3; 40 more held for validation).
- 41 real CVAT-annotated images (`data/real_pool/mechanics_cvat60`, train split) repeated ×5.
- Validation: 8 real + 40 synthetic. Test: 11 real images never trained on (`split.json`).
- 100 epochs at 960 px, batch 6, AdamW lr0 0.001 cosine, augmentation on (no flips).
  Best checkpoint = epoch 75 (highest validation mAP50-95, 0.791).
- Launch: `tools/train_mechanics_gpu.ps1` (lists from `tools/build_mixed_training.py`).

## Results on the 11 held-out real images

| model | mAP50 | mAP50-95 | objects found (conf 0.25, IoU 0.5) |
|---|---:|---:|---:|
| owner600 (previous) | 0.157 | – | ~13% |
| this model | 0.756 | 0.519 | 81% |

Weak classes: floor (0.18), ground_hatch (0.21), axis (0.33), dimension_line (0.50) — mostly
thin boxes a few pixels off the annotation, plus inconsistent real hatch annotations.
Real labels were AI-assisted in CVAT and not independently reviewed; 11 images is a small test.
