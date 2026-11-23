# Evaluation

The checkpoint is the copied best.pt from the earlier prototype's optics_mixed_v1_20261113 run. Ultralytics 8.4.193 loaded it as a detection model and reported the same nine IDs as the training YAML. Training and runtime inference use 960-pixel input. No retraining was performed.

The dataset audit found 325 train, 60 validation and 60 test images, with one annotation file per image. Six train labels are blank. No malformed nonblank annotation rows or exact byte-identical images across splits were found. The test set used here is synthetic. The local textbook diagrams were used for qualitative checks and have no reviewed reference geometry in this evaluation.

Seven local images and four synthetic test images were submitted to the localhost application. Each case has JSON observations, stage timing and solver output plus a six-panel image report. The browser screenshot captures the real convex-lens test. The browser test changed focal length, dragged the object, checked changed readouts and reset to the initial solution.

- Local 5.png detected the convex lens and both arrows, matched F and 2F labels, and retained the printed 15 cm as physical evidence. The diagram distances drove the calculation in pixels.
- Local 6.png detected a concave mirror and produced a real-image simulation using the F marker.
- Local 7.png recovered a plane interface and incident ray. Both indices remained open because the source names the media without giving numeric indices.
- Local 8.png detected the prism. Ray placement and indices remained open.
- Three additional textbook-style lens examples produced a simulation, including a concave lens.
- The synthetic interface had both printed indices and an estimated incidence angle of about 30 degrees. The solver calculated about 17.8 degrees of refraction.
- The synthetic prism had a readable interior index of 1.742 and required additional ray and medium inputs.

The reused engine suite passed 65 assertions. The scene adapter tests also passed the five textbook lens positions for both incident sides, lateral displacement in a slab and total internal reflection.

The source revisions used were Physimu beedfb4d7c58a66acb1b793d9d9ab0c616daf869, portable Circuit-Sim 97702f2bbfd42f15f434b0acffdc1fc4bc678400 and our earlier prototype 20f29e067021af90ad9c94c8f6fd2b3edf130337.

Per-class detector precision and recall are in detector.json for all 60 synthetic test images at confidence 0.22 and IoU 0.50. The detector misses one labeled convex lens and produces eight convex-lens false positives at this threshold. These counts describe this synthetic split.

The independent Python 3.13 environment uses CPU PyTorch 2.15.0, Ultralytics 8.4.193, RapidOCR 3.10.0, OpenCV 5.0.0.93 and ONNX Runtime 1.32.0. The running process observed a peak working set of approximately 526 MiB in the browser and image checks. Bengali recognition was exercised on one local image and returned reading alternatives.
