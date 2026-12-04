"""Download a chosen official Ultralytics detection checkpoint and verify its SHA-256."""
import argparse
import shutil
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import NamedTuple
from urllib.request import Request, urlopen

from .detector import ROOT, load_config, sha256


class ModelAsset(NamedTuple):
    release: str
    digest: str
    dataset: str


ASSETS = {
    "yolov8s-oiv7": ModelAsset("v8.3.0", "4663086e1b8edbc4202a9ec589b03195ed149ef8aa8beeb4b503e0e35ff1731a", "Open Images V7"),
    "yolov8m-oiv7": ModelAsset("v8.3.0", "21ffa3718c577ac23e708e4c0544c49a20682efa03914d5f816166b54e8fd3fe", "Open Images V7"),
    "yolo26s": ModelAsset("v8.4.0", "646f8bc3fe0a656803d95c294f7852321748cb29d13466a1af8862e2db384a1b", "COCO"),
    "yolo26m": ModelAsset("v8.4.0", "401cea9ab23ad19246ff7744859816bc599f350e93c9dd30367b6f0a0745d0b7", "COCO"),
    "yolov8n-oiv7": ModelAsset("v8.3.0", "3851dfbf39ed2a076b1f39215cc22dba64eb5646f282bf964703785b0bed6a41", "Open Images V7"),
    "yolo11n": ModelAsset("v8.3.0", "0ebbc80d4a7680d14987a577cd21342b65ecfd94632bd9a8da63ae6417644ee1", "COCO"),
}
CATALOG = {name: asset.digest for name, asset in ASSETS.items()}
DEFAULT_MODEL = "yolov8s-oiv7"


def asset_url(model):
    return f"https://github.com/ultralytics/assets/releases/download/{ASSETS[model].release}/{model}.pt"


URL = asset_url(DEFAULT_MODEL)
DIGEST = CATALOG[DEFAULT_MODEL]


def download(path=None, model=DEFAULT_MODEL):
    digest = ASSETS[model].digest
    path = Path(path or ROOT / "models" / (model + ".pt"))
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if sha256(path) != digest:
            raise ValueError(f"Контрольная сумма {path} отличается. Проверьте файл перед заменой.")
        return path
    with NamedTemporaryFile(dir=path.parent, delete=False) as out:
        temporary = Path(out.name)
    try:
        req = Request(asset_url(model), headers={"User-Agent": "FruitLens"})
        with urlopen(req, timeout=120) as response, temporary.open("wb") as stream:
            shutil.copyfileobj(response, stream)
        if sha256(temporary) != digest:
            raise ValueError("Неверная SHA-256 загруженных весов")
        temporary.replace(path)
        return path
    finally:
        temporary.unlink(missing_ok=True)


def prepare_starter(config_file):
    config = load_config(config_file)
    for name in [config["weights"], *config["ensemble_weights"]]:
        path = Path(name)
        if path.suffix.lower() == ".pt" and path.stem in ASSETS:
            download(path, model=path.stem)
        elif not path.is_file() or path.suffix.lower() != ".pt":
            raise ValueError(f"Поместите доверенный локальный .pt по пути из конфигурации: {path}")
        print(path)


def list_models(directory):
    for name, asset in ASSETS.items():
        file = directory / (name + ".pt")
        status = "доступен для загрузки"
        if file.is_file():
            status = "скачан" if sha256(file) == asset.digest else "SHA-256 отличается"
        print(f"{name:16} {status}   {asset.release}  {asset.dataset}  {asset.digest}")
    for file in sorted(directory.glob("*.pt")):
        if file.stem not in ASSETS:
            print(f"{file.name:16} локальный файл   {sha256(file)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--model", choices=ASSETS, help="Скачать конкретную модель из каталога")
    args = parser.parse_args()
    if args.list:
        list_models(ROOT / "models")
    elif args.model:
        print(download(model=args.model))
    else:
        prepare_starter(ROOT / "ml/config.json")
