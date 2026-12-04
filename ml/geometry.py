"""Continuous xyxy box geometry used in detector postprocessing."""
def intersection(a, b):
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    return [x1, y1, x2, y2] if x2 > x1 and y2 > y1 else None


def iou(a, b):
    cross = intersection(a, b)
    if cross is None:
        return 0.0
    area = (cross[2] - cross[0]) * (cross[3] - cross[1])
    total = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1])
    return area / (total - area)
