"""Serialize predictions for submission without editing any model output."""

import argparse
import csv
from pathlib import Path

from .io import read_json, write_json
from .detector import CLASSES, sha256


def export(batch, output, format_):
    if output.exists():
        raise FileExistsError(output)
    log = batch.with_name("run.json")
    if log.exists() and sha256(batch) != read_json(log)["output_sha256"]:
        raise ValueError(
            "Исходные предсказания отличаются от контрольной суммы прогона"
        )
    records = read_json(batch)
    if format_ == "json":
        write_json(output, records)
        return
    with output.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            [
                "image",
                "width",
                "height",
                "class_id",
                "class_name",
                "confidence",
                "x1",
                "y1",
                "x2",
                "y2",
            ]
        )
        for scene in records:
            header = [scene["image"], scene["width"], scene["height"]]
            if not scene["detections"]:
                writer.writerow(header + [""] * 7)
            for box in scene["detections"]:
                cls = box["class_name"]
                writer.writerow(
                    header
                    + [CLASSES.index(cls) + 1, cls, box["confidence"], *box["bbox"]]
                )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("batch", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--format", choices=["json", "csv"], default="json", dest="format_")
    export(**vars(p.parse_args()))
