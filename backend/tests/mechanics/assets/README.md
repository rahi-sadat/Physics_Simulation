# Mechanics raster regressions

`user-pendulum.png` is the exact source raster recovered from the user's failed
Mechanics upload, retained in the local app's in-memory analysis job. It is used
with the user's request to diagnose and fix this pipeline. It is not an authored
scene, generated reconstruction, independent real-world test partition, human
gold annotation, or model-training input. External redistribution/licensing has
not been independently reviewed.

`user-projectile-dashed.png` is the exact PNG supplied for the projectile-path
bug: a 15 m/s, 60 degree launch, a dashed trajectory, and a solid hatched ground
line. Its regression checks that rejecting a floor-like fit does not discard the
valid printed arc, and that the arc remains registered to the launch ball.

`ncert-pendulum.png` is the NCERT Fig. 13.17(a) crop that was the textbook pendulum
example before the owner's Bengali diagram replaced it (see
`fixtures/mechanics/textbook/README.md` for its source).

`body_masks.json` holds masks of the bodies that move in 8 real figures. The
figures are these assets, the textbook examples and the homepage samples. It is
used by `test_sam_cutouts.py` and `backend.tools.mechanics.eval_masks` to compare
the SAM 2 and classical cut-outs. Each mask is a circle or rotated rectangle. It
was measured from the body's fill and outline, including the printed outline,
and checked by eye on overlays. Arrows, strings, support lines and labels outside
the body are not part of it. Claude measured these masks; they are not
human-reviewed gold. The stored detections are the output of
`models/mechanics.pt` on 2026-12-05, kept so that the comparison does not depend
on retraining.

Geometry and OCR must derive results from pixels. Production code must never
branch on this filename, its hash, its coordinates or its expected parameter values.
