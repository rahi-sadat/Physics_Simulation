# SPDX-License-Identifier: AGPL-3.0-only
"""Printed zigzag evidence using repeated turns and two exterior leads."""

import cv2
import numpy as np

from .printed_symbols import _ink


# Smallest resistor accepted, as a share of the image's shorter side.
MIN_SHARE = 0.018


def printed_zigzags(image):
    ink = _ink(image)
    h, w = ink.shape
    contours, _ = cv2.findContours(ink, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    candidates = []
    for contour in contours:
        if len(contour) < 8:
            continue
        points = cv2.approxPolyDP(contour, 1.85, True).reshape(-1, 2).astype(float)
        if len(points) < 6:
            continue
        # A contour can start in the middle of a resistor.
        wrapped = np.vstack((points, points[:12]))
        for count in (9, 8, 7, 6, 5):
            if len(points) < count:
                continue
            chunks = np.lib.stride_tricks.sliding_window_view(wrapped, (count, 2))[: len(points), 0]
            steps = chunks[:, 1:] - chunks[:, :-1]
            period = chunks[:, 2:] - chunks[:, :-2]
            axis = period.mean(axis=1)
            scale = np.linalg.norm(axis, axis=1)
            axis = axis / np.maximum(1e-6, scale[:, None])
            normal = np.stack((-axis[:, 1], axis[:, 0]), axis=1)
            forward = (steps * axis[:, None]).sum(axis=2)
            side = (steps * normal[:, None]).sum(axis=2)
            swing = np.abs(side)
            regular = np.linalg.norm(period - np.expand_dims(axis * scale[:, None], 1), axis=2)
            valid = (
                (np.abs(axis).min(axis=1) > 0.29)
                & (scale > 3)
                & (forward.min(axis=1) > -scale * 0.19)
                & ((side[:, 1:] * side[:, :-1]).max(axis=1) < 0)
                & (swing.min(axis=1) > np.maximum(2.0, scale * 0.53))
                & (swing.min(axis=1) > swing.max(axis=1) * 0.43)
                & (regular.max(axis=1) < scale * 0.73)
            )
            for index in np.flatnonzero(valid):
                pts = chunks[index]
                u, n = axis[index], normal[index]
                along = pts @ u
                across = pts @ n
                mid = (across.max() + across.min()) / 2
                pitch = scale[index]
                # Beyond the last bend at both ends, verify a straight lead.
                support = []
                for tip, sign in ((along.min(), -1), (along.max(), 1)):
                    probe = np.linspace(0.38, 1.05, 7) * pitch * sign + tip
                    band = max(1.4, pitch * 0.16)
                    xy = (
                        probe[:, None, None] * u
                        + (mid + np.linspace(-band, band, 5))[None, :, None] * n
                    )
                    x, y = np.rint(xy).astype(int).transpose(2, 0, 1)
                    ok = (x >= 0) & (x < w) & (y >= 0) & (y < h)
                    support.append(
                        np.any(ok & (ink[y.clip(0, h - 1), x.clip(0, w - 1)] > 0), axis=1).mean()
                    )
                if min(support) < 0.69:
                    continue
                ends = np.stack(
                    (
                        u * (along.min() - 0.29 * pitch) + n * mid,
                        u * (along.max() + 0.29 * pitch) + n * mid,
                    )
                )
                allpts = np.vstack((pts, ends))
                lo = np.maximum(0, allpts.min(axis=0) - 1)
                hi = np.minimum((w - 1, h - 1), allpts.max(axis=0) + 1)
                candidates.append((count + min(support), [float(v) for v in (*lo, *hi)], ends))
    kept = []
    for score, box, ends in sorted(candidates, key=lambda c: -c[0]):
        mid = ends.mean(axis=0)

        def same_stroke(prev):
            vec = prev[1] - prev[0]
            unit = vec / np.linalg.norm(vec)
            delta = mid - prev.mean(axis=0)
            direction = ends[1] - ends[0]
            return (
                abs(direction @ unit) > 0.83 * np.linalg.norm(direction)
                and abs(delta @ np.array([-unit[1], unit[0]]))
                < max(4.3, np.linalg.norm(vec) * 0.13)
                and abs(delta @ unit) < 0.5 * (np.linalg.norm(vec) + np.linalg.norm(direction))
            )

        if any(same_stroke(prev) for _, prev in kept):
            continue
        # Paper grain and shadows in a large phone photo form tiny "zigzags" (a few
        # pixels); a printed resistor spans a visible share of the figure.
        if max(box[2] - box[0], box[3] - box[1]) < MIN_SHARE * min(h, w):
            continue
        kept.append((box, ends))
    return kept
