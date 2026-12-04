"""Fresh CPU process with the network disabled and the distributed candidate installed."""
import os
from pathlib import Path
import subprocess
import sys
import textwrap

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_real_cpu_inference_offline(tmp_path):
    weights = ROOT / "models/yolov8s-oiv7.pt"
    if not weights.exists():
        pytest.skip("Install the candidate with python -m ml.download to run the offline smoke test.")
    program = textwrap.dedent("""
        import socket
        from pathlib import Path
        from unittest.mock import patch

        def offline(*args, **kwargs):
            raise AssertionError("Unexpected network access in local inference")

        with patch.object(socket.socket, "connect", side_effect=offline) as connect, \
             patch.object(socket, "getaddrinfo", side_effect=offline) as dns:
            from PIL import Image
            from ml.detector import detect
            with Image.open(Path("examples/public/apple.jpg")) as image:
                boxes = detect(image)
            assert any(o["class_name"] == "apple" for o in boxes), boxes
            connect.assert_not_called()
            dns.assert_not_called()
    """)
    env = {**os.environ, "OMP_NUM_THREADS": "2",
           "MPLCONFIGDIR": str(tmp_path / "matplotlib"), "YOLO_CONFIG_DIR": str(tmp_path / "ultralytics")}
    env.pop("FRUITLENS_RELEASE", None)
    env.pop("FRUITLENS_WEIGHTS", None)
    subprocess.run([sys.executable, "-c", program], cwd=ROOT, env=env, timeout=90, check=True)
