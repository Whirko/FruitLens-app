"""Local image formats and atomic JSON interchange."""
import json
import tempfile
from pathlib import Path

SUFFIXES = {".png", ".jpg", ".jpeg"}


def write_json(path, value):
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False) as file:
        temporary = Path(file.name)
        try:
            json.dump(value, file, ensure_ascii=False, indent=2, allow_nan=False)
            file.write("\n")
        except Exception:
            file.close()
            temporary.unlink(missing_ok=True)
            raise
    temporary.replace(path)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))
