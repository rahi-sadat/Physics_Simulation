# V2 original — preserved local checkpoint

Source: `<prototype-workspace>/circuits_real_v2_20261031/weights/last.pt`

SHA-256: `f301767b07e75c3337a0a6917466302e5d57405334fa66df390cc9c6b14c0cd7`

`v2_original.pt` is distributed through Git LFS in this repository at the owner's
request; see `docs/portable_setup.md`. Historical import details are in
`docs/IMPORT.md`. Architecture is an
Ultralytics DetectionModel, YOLO26 family; detection task, four classes recorded
in `docs/recon.json`, original training input 960. CPU inference here uses 640.

Training history comes from the original handoff: synthetic training followed
by real-diagram fine-tuning that included the original 59 textbook diagrams.
They are seen regression data. Fresh measured results are in
`docs/baseline_v2.md`; they are not independent accuracy estimates.

No new trained candidate is claimed. `backend/tools/train.py` implements a
paired v2 fine-tune and standard pretrained control after reviewed licensed
data and independent frozen evaluation sets exist. Select by per-class recall
on those held-out sets, printed and handwritten separately.

License: review Ultralytics AGPL-3.0 / Enterprise terms before hosting or sharing.
