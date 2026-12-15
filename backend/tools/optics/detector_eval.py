# SPDX-License-Identifier: AGPL-3.0-only
from collections import Counter
from pathlib import Path
import json
import os

import cv2
from scipy.optimize import linear_sum_assignment
import numpy as np

from backend.analysis import detect, detector

root = Path(os.getenv('OPTICS_DATASET_ROOT', 'data/optics_mixed_v1/data'))
metrics = {kind: Counter() for kind in detector().names.values()}
for path in sorted((root/'images/test').glob('*.png')):
    image = cv2.imread(str(path))
    height, width = image.shape[:2]
    truth = []
    for line in (root/'labels/test'/f'{path.stem}.txt').read_text().splitlines():
        cls, x, y, w, h = map(float, line.split())
        truth.append((detector().names[int(cls)], [(x-w/2)*width,(y-h/2)*height,
                                                   (x+w/2)*width,(y+h/2)*height]))
    predictions = detect(image)
    for kind, count in metrics.items():
        boxes = [box for name, box in truth if name == kind]
        predicted = [row['bbox'] for row in predictions if row['kind'] == kind]
        overlap = np.zeros((len(boxes),len(predicted)))
        for i,(x1,y1,x2,y2) in enumerate(boxes):
            for j,(a,b,c,d) in enumerate(predicted):
                inter = max(0,min(x2,c)-max(x1,a))*max(0,min(y2,d)-max(y1,b))
                overlap[i,j] = inter/((x2-x1)*(y2-y1)+(c-a)*(d-b)-inter)
        rows, cols = linear_sum_assignment(np.where(overlap>=.5, 1+overlap, 0), maximize=True)
        matched = sum(bool(overlap[i,j]>=.5) for i,j in zip(rows,cols))
        count.update(tp=int(matched),fp=len(predicted)-matched,fn=len(boxes)-matched)
report = {}
for kind, c in metrics.items():
    tp,fp,fn = c['tp'],c['fp'],c['fn']
    report[kind] = dict(c,precision=tp/(tp+fp) if tp+fp else None,recall=tp/(tp+fn) if tp+fn else None)
Path('evaluation/detector.json').write_text(json.dumps({
    'reference':'synthetic test split only', 'confidence_threshold':.22, 'iou_threshold':.5, 'classes':report
},indent=2))

