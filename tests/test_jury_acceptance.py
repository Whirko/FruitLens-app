"""Public JPEG/PNG through two real server processes and the organizer adapter."""
import csv
import json
import os
import re
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest
from PIL import Image

from ml.detector import CLASSES, ROOT, selected_release, sha256, weights_path


@contextmanager
def server(directory, env):
    log = directory / "uvicorn.log"
    with log.open("w") as stream:
        process = subprocess.Popen([sys.executable, "-m", "uvicorn", "backend.main:app",
                                    "--host", "127.0.0.1", "--port", "0"],
                                   cwd=ROOT, env=env, stdout=stream, stderr=subprocess.STDOUT)
        try:
            deadline = time.monotonic() + 90
            while process.poll() is None and time.monotonic() < deadline:
                match = re.search(r"Uvicorn running on (http://127\.0\.0\.1:\d+)", log.read_text(errors="replace"))
                if match:
                    with httpx.Client(base_url=match[1], trust_env=False, timeout=60) as client:
                        yield client
                    return
                time.sleep(.1)
            pytest.fail(log.read_text(errors="replace"))
        finally:
            process.terminate()
            try:
                process.wait(timeout=20)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def test_scene_restart_and_jury_predictions(tmp_path):
    release = selected_release()
    if not release and not weights_path().is_file():
        pytest.skip("Install the starter or select FRUITLENS_RELEASE for CPU acceptance")
    images = tmp_path / "input"
    images.mkdir()
    (images / "apple.jpg").write_bytes((ROOT / "examples/public/apple.jpg").read_bytes())
    with Image.open(ROOT / "examples/public/banana.jpg") as banana:
        banana.save(images / "banana.png")
    env = {**os.environ, "FRUITLENS_DATA_DIR": str(tmp_path / "db")}
    scenes = {}
    with server(tmp_path, env) as client:
        for path in sorted(images.iterdir()):
            response = client.post("/api/scan", files={"file": (path.name, path.read_bytes())})
            response.raise_for_status()
            scene = response.json()
            scenes[path.name] = scene
            detections = scene["detections"]
            assert scene["counts"] == {c: sum(d["class_name"] == c for d in detections) for c in CLASSES}
            for d in detections:
                x1, y1, x2, y2 = d["bbox"]
                assert 0 <= x1 < x2 <= scene["width"] and 0 <= y1 < y2 <= scene["height"]
                assert 0 <= d["confidence"] <= 1
            client.post("/api/history", json={"scan_id": scene["id"]}).raise_for_status()
    with server(tmp_path, env) as client:
        ids = {s["id"] for s in scenes.values()}
        assert {s["id"] for s in client.get("/api/history").json()} == ids
        assert {s["id"] for s in client.get("/api/export/json").json()} == ids
        for scene in scenes.values():
            download = client.get("/api/export/csv", params={"scene_id": scene["id"]})
            download.raise_for_status()
            assert {row["scene_id"] for row in csv.DictReader(download.text.lstrip("\ufeff").splitlines())} == {scene["id"]}
    output = tmp_path / "output"
    subprocess.run([sys.executable, "-m", "ml.batch", images, output, "--expected-count", "2"],
                   env=env, cwd=ROOT, check=True, timeout=120)
    run = json.loads((output / "run.json").read_text())
    assert run["weights_sha256"] == sha256(weights_path())
    assert run["release_sha256"] == (sha256(release) if release else None)
    export = tmp_path / "jury.json"
    subprocess.run([sys.executable, "-m", "ml.export", output / "predictions.json", export],
                   env=env, cwd=ROOT, check=True)
    records = json.loads(export.read_text())
    assert {row["image"] for row in records} == scenes.keys()
    for row in records:
        assert all(row[k] == scenes[row["image"]][k] for k in ("width", "height", "detections"))
