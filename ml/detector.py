"""Single inference path shared by the API, annotation tools and batch runner."""
from __future__ import annotations

import hashlib
import json
import math
import os
from functools import lru_cache
from pathlib import Path
from threading import RLock

import numpy as np
from PIL import Image, ImageOps

from .tiles import merge_view, project, windows

ROOT = Path(__file__).resolve().parents[1]
CLASSES = ("apple", "banana", "pear", "orange")
_LOCK = RLock()
DEFAULTS = dict(confidence=0.25, nms_iou=0.70, imgsz=640, device="cpu", max_det=300,
                tile_size=0, tile_overlap=0.25, merge_iou=0.70, tta=False, ensemble_weights=[])


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def weight_hashes(config):
    return [sha256(Path(p)) for p in [config["weights"], *config.get("ensemble_weights", [])]]


def load_config(path):
    path = Path(path).resolve()
    config = json.loads(path.read_text(encoding="utf-8"))
    unknown = config.keys() - DEFAULTS.keys() - {"weights"}
    if unknown:
        raise ValueError(f"Неизвестные настройки детектора: {sorted(unknown)}")
    base = ROOT if path == ROOT / "ml/config.json" else path.parent
    config["weights"] = str((base / config["weights"]).resolve())
    if "ensemble_weights" in config:
        if not isinstance(config["ensemble_weights"], list):
            raise ValueError("ensemble_weights должен быть списком путей")
        config["ensemble_weights"] = [str((base / p).resolve()) for p in config["ensemble_weights"]]
    return {**DEFAULTS, **config}


def selected_release():
    manifest = os.environ.get("FRUITLENS_RELEASE")
    if manifest:
        return Path(manifest).expanduser().resolve()
    if os.environ.get("FRUITLENS_WEIGHTS"):
        raise ValueError("FRUITLENS_WEIGHTS устарел. Укажите стартовые веса в ml/config.json "
                         "или задайте FRUITLENS_RELEASE с путём к release.json.")
    return None


def settings() -> dict:
    from .release import load_release

    manifest = selected_release()
    return load_release(manifest) if manifest else load_config(ROOT / "ml/config.json")


def weights_path(config: dict | None = None) -> Path:
    return Path((settings() if config is None else config)["weights"])


def target_mapping(names: dict[int, str]) -> dict[int, str]:
    mapped = {idx: name.lower() for idx, name in names.items() if name.lower() in CLASSES}
    if set(mapped.values()) != set(CLASSES) or len(mapped) != len(CLASSES):
        raise ValueError("В весах должны присутствовать четыре класса: apple, banana, pear, orange.")
    return mapped


def visible_rgb(image):
    upright = ImageOps.exif_transpose(image)
    if "A" in upright.getbands() or "transparency" in upright.info:
        rgba = upright.convert("RGBA")
        white = Image.new("RGB", rgba.size, "white")
        white.paste(rgba, mask=rgba.getchannel("A"))
        return white
    return upright.convert("RGB")


def load_training_model(weights):
    """Load a trusted local detection checkpoint. The trainer replaces its class head."""
    path = Path(weights).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Файл весов не найден: {path.name}")
    if path.suffix.lower() != ".pt":
        raise ValueError("Поддерживаются доверенные локальные чекпойнты Ultralytics .pt")
    config_dir = os.environ.setdefault("YOLO_CONFIG_DIR", str(ROOT / ".cache/ultralytics"))
    Path(config_dir).mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("YOLO_OFFLINE", "true")
    os.environ.setdefault("YOLO_AUTOINSTALL", "false")
    os.environ.setdefault("MPLCONFIGDIR", str(ROOT / ".cache/matplotlib"))
    from ultralytics import YOLO

    model = YOLO(str(path))
    if model.task != "detect":
        raise ValueError("Нужна модель детекции объектов (detect)")
    return model


class Detector:
    def __init__(self, weights, confidence=0.25, nms_iou=0.70, imgsz=640, device="cpu",
                 max_det=300, tile_size=0, tile_overlap=0.25, merge_iou=0.70,
                 tta=False, ensemble_weights=None):
        if not (0 < confidence <= 1 and 0 < nms_iou <= 1 and 0 < merge_iou <= 1):
            raise ValueError("Пороги confidence, nms_iou и merge_iou должны лежать в (0,1].")
        if type(imgsz) is not int or imgsz < 32 or imgsz > 7680 or imgsz % 32:
            raise ValueError("imgsz должен быть кратным 32, от 32 до 7680.")
        if type(max_det) is not int or not 1 <= max_det <= 30000:
            raise ValueError("max_det должен быть целым числом от 1 до 30000.")
        if type(tile_size) is not int or tile_size < 0 or not 0 <= tile_overlap < 1:
            raise ValueError("Недопустимый размер участка или перекрытие.")
        if type(tta) is not bool or not isinstance(ensemble_weights, (list, tuple, type(None))):
            raise ValueError("tta должен быть true/false, ensemble_weights — список путей.")
        paths = [Path(p).resolve() for p in [weights, *(ensemble_weights or [])]]
        if len(set(paths)) != len(paths):
            raise ValueError("У ансамбля повторяются пути к весам.")
        self.models = [load_training_model(p) for p in paths]
        if len(paths) > 1 and len({sha256(p) for p in paths}) < len(paths):
            raise ValueError("У ансамбля повторяется содержимое весов.")
        self.mappings = [target_mapping(m.names) for m in self.models]
        self.model, self.mapping = self.models[0], self.mappings[0]
        self.head_limits = []
        for model in self.models:
            end_to_end = getattr(model.model, "end2end", False)
            if end_to_end and nms_iou != DEFAULTS["nms_iou"]:
                raise ValueError("Этот end-to-end детектор не поддерживает настройку NMS IoU.")
            if tta and (end_to_end or type(model.model).__name__ != "DetectionModel"):
                raise ValueError("Этот детектор не поддерживает TTA Ultralytics.")
            self.head_limits.append(getattr(model.model.model[-1], "max_det", None) if end_to_end else None)
        self.confidence = confidence
        self.tile_size = tile_size
        self.tile_overlap = tile_overlap
        self.merge_iou = merge_iou
        self.options = dict(iou=nms_iou, imgsz=imgsz, device=device, max_det=max_det,
                            agnostic_nms=False, augment=tta, half=False, save=False, verbose=False)
        self.last_diagnostics = {}

    def predict(self, image: Image.Image, confidence=None) -> list[dict]:
        image = visible_rgb(image)
        threshold = self.confidence if confidence is None else confidence
        if not 0 < threshold <= 1:
            raise ValueError("Порог уверенности должен быть в интервале (0, 1].")
        # Ultralytics uses a strict threshold. Request one float32 step below
        # the boundary and apply our inclusive working threshold to the output.
        floor = float(np.nextafter(np.float32(threshold), np.float32(0)))
        merged = []
        hits = passes = 0
        limit = self.options["max_det"]
        with _LOCK:
            for window in windows(*image.size, self.tile_size, self.tile_overlap):
                crop = image if window == (0, 0, *image.size) else image.crop(window)
                for model, mapping, head_limit in zip(self.models, self.mappings, self.head_limits):
                    result = model.predict(crop, conf=floor, classes=list(mapping), **self.options)[0]
                    rows = result.boxes.data.cpu().tolist()
                    passes += 1
                    hits += len(rows) >= min(limit, head_limit or limit)
                    view = []
                    for row in rows:
                        if not all(math.isfinite(v) for v in row) or row[4] < threshold or int(row[5]) not in mapping:
                            continue
                        candidate = project(row, window, image.size, mapping)
                        if candidate is not None:
                            view.append(candidate)
                    merged = merge_view(merged, view, self.merge_iou)
            detections = sorted((c.detection for c in merged), key=lambda d: -d["confidence"])
            self.last_diagnostics = dict(passes=passes, passes_at_limit=hits,
                                         head_limits=self.head_limits, before_final_cap=len(detections),
                                         dropped_by_final_cap=max(0, len(detections)-limit), max_det=limit)
            return detections[:limit]


@lru_cache(maxsize=1)
def _load(config_json, hashes):
    return Detector(**json.loads(config_json))


def get_detector(config=None):
    with _LOCK:
        config = settings() if config is None else config
        return _load(json.dumps(config, sort_keys=True), tuple(weight_hashes(config)))


def detect(image: Image.Image) -> list[dict]:
    with _LOCK:
        return get_detector().predict(image)
