# Textbook circuit recognition and simulation

The changes address three distinct failure points in the supplied screenshots. A detector can find every resistor and still produce the wrong current when a wire is disconnected, an OCR box owns the wrong value, or a source loses its internal resistance.

## What changed

| Screenshot symptom | Recognition or simulation change |
| --- | --- |
| A current arrow became a switch or another component. A printed fraction became a cell. | A continuous shaft with two arrow wings is a direction annotation. An isolated fraction bar with digits above and below has no conducting terminals. |
| The upper and lower paths of a parallel group showed zero current. | Wire tracing keeps connected ink leaving a component and distinguishes joined rails from an unconnected crossing. Rotated body masks preserve nearby branches. |
| A Wheatstone bridge acquired extra sources or switches. | The pipeline checks diagonal zigzags, the leads and face of a meter, a G inside or beside its face, and a separate switch contact. A printed coil resistance enters the galvanometer model. |
| Sources produced kiloampere readings and a visible resistance was marked missing. | OCR splits crowded labels near resistors, assigns explicit units, and reads compound cell ratings such as 10 V, 1 Ω. Separate voltage and resistance labels on opposite sides of a cell can also bind to it. |
| Open switches leaked current. Edits left the printed image unchanged. | An open switch contributes zero conductance. Tapping the switch redraws its blade and solves again. Resistance and voltage edits replace an owned printed label or appear in a badge beside the component. |

## Data and training

The archive contains **119 images**. The 19 diagram crops have 110 component boxes, including seven boxes in an exact duplicate. The 18 distinct crops were split into 12 for training, two for validation and four for diagnostics. All 100 page photographs were inspected. Their 865 boxes include 14 galvanometers and combine screened detections with hand-drawn additions for missed symbols. The seven target classes are resistor, voltage source, capacitor, switch, ammeter, voltmeter and galvanometer. Small, blurred or clipped symbols can still be missing.

The final eight-epoch fine-tune started from the existing checkpoint and added a galvanometer class. Its 191 training images included 79 historical examples, 12 checked textbook crops and one local symbol crop from each of the 100 photographs. Local crops limit the effect of incomplete page labels. The original images, normalized YOLO boxes, split information and source hashes are included in the [labeled archive](../../output/circuit-textbook/circuit-textbook-labeled.zip).

| Detector weights | Four textbook crops, mAP@0.50 | Twenty historical validation images, mAP@0.50 |
| --- | ---: | ---: |
| Six-class CVAT baseline | 0.7351 | 0.7906 |
| First fine-tune | 0.6116 | 0.5312 |
| Fine-tune with provisional photo crops | 0.7291 | 0.7778 |
| Previous fine-tune with checked photo crops | 0.7351 | 0.7406 |
| Active fine-tune with reviewed false detections | 0.7367 | 0.7678 |

The previous app configuration used `models/circuit-textbook-reviewed.pt` for circuit detection and page routing, as selected by the owner on 28 November 2026. Runtime inference uses 960 px, matching these evaluations. The earlier six-class checkpoint achieved the higher historical validation score. The four textbook crops contain one labeled galvanometer. The raw detectors missed it at the evaluated confidence threshold. Meter recognition in the app also uses the face, leads and printed letter. Photographs and diagram crops may reproduce the same textbook figures, so the four-image comparison has limited value for estimating performance on a new book. [Per-class measurements](metrics.json) · [Final trained checkpoint](../../models/circuit-textbook-reviewed.pt)

## Electrical checks

With the six-class baseline and the new symbol, wire and OCR processing, all 18 distinct diagram crops returned the same component counts by class as their checked annotations, totaling 103 components. These recorded electrical results predate activation of the seven-class checkpoint. The electrical checks below additionally test how the terminals are connected and how the values are assigned. The 9 V switched network and the 12 V switched bridge still carry partial-analysis warnings, including dangling ink and uncertain polarity, despite matching the checked branch-current magnitudes.

After activation of the seven-class checkpoint, two live uploads through the page explorer were checked again. The 9 V switched network gives 0 A through the open key and 0.200 A from the source. Closing the key gives 0.383 A through it. The 12 V bridge identifies the 2 Ω galvanometer and gives 0 A through it with the key open and 24.0 mA with the key closed. Both analyses retain topology warnings.

| Input | Calculated result to check |
| --- | --- |
| 15 V feeding three parallel 10 Ω resistors and a series 10 Ω resistor | Equivalent resistance 13⅓ Ω. The ammeter reads 1.125 A and each parallel branch carries 0.375 A. |
| 6 V feeding 3 Ω and 6 Ω in parallel, followed by 10 Ω | The loop carries 0.500 A. The two branches carry approximately 0.333 A and 0.167 A. |
| Three equal 10 V cells, each with 1 Ω internal resistance, feeding three parallel 10 Ω loads | Terminal voltage 9.091 V. Each cell supplies approximately 0.909 A and each load draws approximately 0.909 A. |
| 9 V switched network with 1 Ω source resistance | With the switch open, its branch carries exactly 0 A and the upper branch carries 0.200 A. Closing the switch gives approximately 0.383 A through it and 0.574 A from the source. |
| 12 V bridge with 4, 12, 6 and 20 Ω arms and a 2 Ω galvanometer coil | The galvanometer reads 0 A with the key open and approximately 24.0 mA in magnitude with it closed. |
| 10 V diagram with two printed fractions and five resistors | With the plug key closed, the two 4 Ω branch totals are in parallel. The series 4 Ω resistor carries about 1.666 A and each branch carries about 0.833 A. |
| New schematic drawn after training, with a 9 V source, 5 Ω in series, a 10 Ω branch and a switched 15 Ω branch | Through the page upload path, the source supplied 0.600 A with the switch open. Closing it raised the source current to 0.818 A and the switched branch carried 0.327 A. |

The closed-switch model uses 1 mΩ contact resistance. Current signs in the [per-image replay](simulation-results.json) follow each component's terminal order. Values printed only as symbols, including R, X and r, require a numerical input or an explicit modeling assumption. A balanced bridge gives a zero galvanometer reading even when current is flowing in its arms.

### Full-page photographs and a new drawing

Two original camera pages were uploaded whole. The page reader isolates connected wiring inside an exercise frame, retains nearby value labels and suppresses the printed dot pattern before tracing. The original page and its native-resolution crop remain available.

| Input | Measured current magnitudes |
| --- | --- |
| Shaded 12 V exercise with 6 Ω and 3 Ω in parallel and 1 Ω in series | 4.000 A through the source, 1.333 A through 6 Ω and 2.667 A through 3 Ω. |
| Photographed 12 V Wheatstone bridge with a key and a 2 Ω galvanometer | With the key open, the galvanometer reads 0 A. The two outer paths carry 0.750 A and 0.462 A. With it closed, the galvanometer reads 24.0 mA. The clean diagram gives the same readings. |
| 9 V switched parallel circuit drawn after training | Source current changes from 0.600 A to 0.818 A when the switch closes. The switched branch changes from 0 A to 0.327 A. |

Only these two full-page photographs received this electrical comparison. The bridge still flags uncertain wire fragments. The remaining 98 photographs were reviewed for component annotations. Their complete circuit solutions were not verified. [Recorded page-upload results and switch states](page-upload-results.json)

## Reproduce locally

Run from the project root in PowerShell using the project environment.

```powershell
$archive = 'C:\Users\saher\Downloads\circuit textbook diagram.zip'
.venv\Scripts\python.exe tools\export_textbook_labels.py $archive output\circuit-textbook\circuit-textbook-labeled.zip
.venv\Scripts\python.exe tools\train_textbook_detector.py $archive .cache\textbook-retrain --epochs 8 --batch 2
.venv\Scripts\python.exe tools\check_textbook_simulation.py $archive .cache\textbook-simulation-results.json
```

### Follow-up detector and end-to-end checks

The active seven-class checkpoint is `models/circuit-textbook-hard-negatives.pt`. Both page routing and component recognition use it at 960 px. The follow-up trained for four epochs on reviewed training diagrams, historical replay and 13 inspected false detections with empty labels. The negative examples include node letters, arrows, a dot, printed fractions and a caption. Their locations are recorded for training only. Reproduce this run with the training command above, a fresh output folder, and `--weights models/circuit-textbook-reviewed.pt --review-update --epochs 4`.

On the same four held-out diagram crops, detector mAP50 changed from 0.7351 to 0.7367. On the 20 historical validation images it changed from 0.7406 to 0.7678. At confidence 0.25, textbook resistor recall rose from 0.89 to 0.94 and precision fell from 0.94 to 0.89. The raw detector found one of two ammeters and missed the single galvanometer. The app combines the detector with visual evidence from meter faces and their leads. Related textbook pages may repeat diagrams across the original training and evaluation sets.

The upload replay covered all 18 distinct textbook PNGs in the archive and the photographed bridge on page image 55. Across the replay and targeted reruns, all 18 crops routed as circuits and matched the reviewed counts by component type. This comparison measures the inventory. Wiring and numerical behaviour were also checked against hand calculations on selected examples.

| Uploaded example | Verified output |
| --- | --- |
| 15 V ammeter with three parallel 10 Ω branches and a series 10 Ω resistor | Ammeter 1.125 A, each parallel branch 0.375 A |
| 6 V source, 3 Ω and 6 Ω in parallel, followed by a vertical 10 Ω resistor | The 10 Ω marking is read from the image. Total current 0.500 A |
| 12 V photographed bridge with an open key | One circuit figure. Galvanometer 0 A, outer paths 0.750 A and 0.462 A |
| Three parallel 10 V cells, each with 1 Ω internal resistance, across three parallel 10 Ω loads | Each cell supplies 0.909 A and each load carries 0.909 A |
| Newly drawn passive 12 Ω and 6 Ω parallel network | No source added. Equivalent resistance 4 Ω, changing 12 Ω to 6 Ω gives 3 Ω |
| Newly composed pages containing text and zero, one or two archive diagrams | Returned zero, one and two circuit figures respectively |

The per-image replay records the assumed values, inferred terminals and the result of toggling each detected switch. The 100 full-page photographs were not all rerun through the simulator in this follow-up.
