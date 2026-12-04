"""Run the production FastAPI app against an isolated, temporary SQLite database."""
import os
import sys
import tempfile
from pathlib import Path

import uvicorn

if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(root))
    with tempfile.TemporaryDirectory(prefix="fruitlens-e2e-") as directory:
        os.environ["FRUITLENS_DATA_DIR"] = directory
        uvicorn.run("backend.main:app", host="127.0.0.1", port=18761)
