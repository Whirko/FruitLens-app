"""Serve the real API and UI with deterministic detections for browser tests."""
import argparse
import sys
import tempfile
from pathlib import Path

import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend.main import create_app


def fixture_detector(image):
    # Dimensions after EXIF orientation identify each known browser fixture.
    scenes = {
        (2418, 2192): [('apple', [160, 120, 2090, 1980])],
        (1000, 881): [('banana', [40, 60, 930, 800])],
        (960, 440): [('apple', [10, 80, 280, 350]), ('apple', [310, 80, 580, 350]),
                     ('banana', [620, 100, 940, 330])],
        (240, 120): [],
        (160, 240): [('pear', [20, 40, 120, 160])],
    }
    return [dict(class_name=name, confidence=0.91, bbox=box) for name, box in scenes[image.size]]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", type=Path)
    parser.add_argument("--port", type=int, default=18761)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="fruitlens-e2e-") as directory:
        uvicorn.run(create_app(args.data_dir or directory, fixture_detector),
                    host="127.0.0.1", port=args.port)
