# circuit-photos-960-20261204

Seven-class circuit symbol detector (resistor, voltage source, capacitor, switch, ammeter,
voltmeter, galvanometer). YOLO26 nano, fine-tuned at 960 px from
`circuit-cvat-2740033-20261124.pt`; the galvanometer class was added, so that head layer
was retrained.

## Data

Built by `tools/prepare_circuit_960.py`:

- 99 historical CVAT 2740033 images (79 train, 20 validation);
- 119 textbook images with full CVAT annotations: 19 diagram crops (reviewed split) and
  100 phone photos, split 70/15/15 by near-duplicate group;
- 13 verified hard negatives as empty backgrounds, cut from training images only.

Training: `tools/train_circuit_960.py`, GPU (RTX 3050 6 GB), batch 4, AdamW, lr 0.0005,
60 epochs, best checkpoint by validation.

## Results (repository evaluator, 960 px, confidence 0.25)

| Model | Held-out photos + crops, mAP50 | 20 historical validation, mAP50 |
| --- | ---: | ---: |
| circuit-cvat-2740033-20261124 | 0.423 | 0.791 |
| circuit-textbook-hard-negatives | 0.440 | 0.768 |
| same recipe, from hard-negatives | 0.777 | 0.750 |
| **this model** | **0.835** | **0.755** |

The held-out split is 15 photos and 3 crops (162 boxes, 4 galvanometers); no candidate
trained on it. The hard-negatives and textbook-reviewed models saw small crops of these
photos earlier, so their held-out scores are, if anything, optimistic. The historical 20
were used to pick the 2740033 checkpoint, which flatters its score there. Galvanometer
recall on the held-out split is 3 of 4; the earlier models found none.
