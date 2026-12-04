"""Verify frozen inference releases and inspect the selected deployment."""
import argparse
import os
import sqlite3
from contextlib import closing
from importlib.metadata import version
from pathlib import Path

from .io import read_json
from .detector import CLASSES, DEFAULTS, ROOT, selected_release, sha256

PACKAGES = ["ultralytics", "torch", "torchvision", "opencv-python", "pillow", "numpy"]


def versions():
    return {package: version(package) for package in PACKAGES}


def implementation_hashes():
    return {p: sha256(ROOT / "ml" / p) for p in
            ("detector.py", "tiles.py", "geometry.py", "batch.py", "release.py", "io.py")}


def load_release(path):
    path = Path(path).resolve()
    manifest = read_json(path)
    if manifest.get("version") == 1:
        raise ValueError("Для точного воспроизведения релиза v1 используйте git-тег v0.1.0-baseline.")
    digest = (path.parent / "release.sha256").read_text(encoding="ascii").strip()
    if sha256(path) != digest or manifest.get("version") != 2:
        raise ValueError("Контрольная сумма или формат манифеста отличается")
    if tuple(manifest["class_names"]) != CLASSES or manifest["weights"] != "model.pt":
        raise ValueError("Неверные классы или имя основных весов релиза.")
    if set(manifest["config"]) != DEFAULTS.keys() - {"ensemble_weights"}:
        raise ValueError("Неполная или неизвестная конфигурация релиза.")
    members = manifest["members"]
    if not members or members[0]["sha256"] != manifest["sha256"]:
        raise ValueError("Нарушена контрольная сумма основных весов")
    paths = []
    for i, member in enumerate(members):
        name = "model.pt" if i == 0 else f"ensemble-{i}.pt"
        weights = path.parent / name
        if member["file"] != name or sha256(weights) != member["sha256"]:
            raise ValueError(f"Контрольная сумма весов отличается: {name}")
        paths.append(str(weights))
    if manifest["code"] != implementation_hashes() or manifest["packages"] != versions():
        raise ValueError("Код или зависимости отличаются от зафиксированной версии")
    return dict(**manifest["config"], weights=paths[0], ensemble_weights=paths[1:])


def _database():
    return Path(os.environ.get("FRUITLENS_DATA_DIR", ROOT / "runtime")) / "deployments.sqlite3"


def legacy_manifest():
    path = _database()
    if not path.is_file():
        return None
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=15)) as conn:
        # The DB may have just been created by another process.
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='releases'").fetchone():
            return None
        row = conn.execute("SELECT path, digest FROM releases ORDER BY id DESC LIMIT 1").fetchone()
    if not row:
        return None
    manifest = Path(row[0])
    if sha256(manifest) != row[1]:
        raise ValueError("Опубликованный манифест изменился после подключения.")
    return manifest


def main():
    parser = argparse.ArgumentParser(description="Проверка выбранного релиза")
    sub = parser.add_subparsers(dest="action", required=True)
    status = sub.add_parser("status", help="Показать выбранный источник весов")
    status.add_argument("--legacy", action="store_true", help="Прочитать прежний выбор из deployments.sqlite3")
    args = parser.parse_args()
    if args.legacy:
        print(legacy_manifest() or "Нет прежнего подключения.")
        return
    path = selected_release()
    if path:
        load_release(path)
    print(path or "ml/config.json")


if __name__ == "__main__":
    main()
