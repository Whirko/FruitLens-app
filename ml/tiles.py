"""Global pixel coordinates and one-to-one matching of boxes from different views."""
from dataclasses import dataclass
from math import ceil

import numpy as np

from .geometry import intersection, iou


def _starts(length, size, overlap):
    if length <= size:
        return [0]
    intervals = ceil((length - size) / max(1, int(size * (1 - overlap))))
    return [round(i * (length - size) / intervals) for i in range(intervals + 1)]


def windows(width, height, size, overlap):
    """The full frame gives context for objects larger than a tile."""
    full = (0, 0, width, height)
    yield full
    if not size or max(width, height) <= size:
        return
    for y in _starts(height, size, overlap):
        for x in _starts(width, size, overlap):
            yield x, y, min(width, x + size), min(height, y + size)


@dataclass
class Candidate:
    detection: dict
    window: tuple
    clipped: bool

    @property
    def box(self):
        return self.detection["bbox"]


def project(row, window, dimensions, mapping):
    """Translate a prediction from original crop pixels, after YOLO removes letterboxing."""
    left, top, right, bottom = window
    x1, y1, x2, y2, score, label = row
    box = [max(left, left + x1), max(top, top + y1),
           min(right, left + x2), min(bottom, top + y2)]
    if box[0] >= box[2] or box[1] >= box[3]:
        return None
    clipped = any((
        left > 0 and box[0] <= left + 1,
        top > 0 and box[1] <= top + 1,
        right < dimensions[0] and box[2] >= right - 1,
        bottom < dimensions[1] and box[3] >= bottom - 1,
    ))
    detection = dict(class_name=mapping[int(label)], confidence=score, bbox=box)
    return Candidate(detection, window, clipped)


def agreement(first, second):
    if first.detection["class_name"] != second.detection["class_name"]:
        return 0.0
    score = iou(first.box, second.box)
    if first.clipped == second.clipped:
        return score
    clipped, whole = (first, second) if first.clipped else (second, first)
    visible = intersection(whole.box, clipped.window)
    if visible is None or visible == whole.box:
        return score
    # When a big fruit spans several tiles, even a small corner can be
    # matched from two orthogonal *object* edges. A narrow, arbitrary interior
    # fragment has no such correspondence and may be a different fruit.
    x_edge = visible[0] == whole.box[0] or visible[2] == whole.box[2]
    y_edge = visible[1] == whole.box[1] or visible[3] == whole.box[3]
    if (x_edge and y_edge) or iou(whole.box, visible) >= 0.5:
        score = max(score, iou(visible, clipped.box))
    return score


def merge_view(previous, fresh, threshold):
    """One view can contribute at most one observation to each earlier fruit."""
    if not previous or not fresh:
        return previous + fresh
    # Check intersection and class in a vectorized pass. No dense NxM matrix is
    # allocated for a crowded frame, and the costly seam comparison is local.
    boxes = np.asarray([c.box for c in previous], dtype=float)
    labels = np.asarray([c.detection["class_name"] for c in previous])
    pairs = []
    for j, new in enumerate(fresh):
        x1, y1, x2, y2 = new.box
        collides = ((boxes[:, 0] < x2) & (boxes[:, 1] < y2) &
                    (boxes[:, 2] > x1) & (boxes[:, 3] > y1))
        for i in np.flatnonzero(collides & (labels == new.detection["class_name"])):
            score = agreement(previous[i], new)
            if score >= threshold:
                pairs.append((score, i, j))
    used_old, used_new = set(), set()
    for _, i, j in sorted(pairs, key=lambda p: -p[0]):
        if i in used_old or j in used_new:
            continue
        used_old.add(i)
        used_new.add(j)
        old, new = previous[i], fresh[j]
        if (not new.clipped, new.detection["confidence"]) > (not old.clipped, old.detection["confidence"]):
            previous[i] = new
    return previous + [box for j, box in enumerate(fresh) if j not in used_new]
