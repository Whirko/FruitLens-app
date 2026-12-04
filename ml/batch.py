"""Run an image directory through one frozen model and retain empty frames."""

import argparse
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from PIL import Image

from .hardware import hardware_report

from .io import SUFFIXES, write_json
from .detector import Detector, load_config, selected_release, settings, sha256, visible_rgb, weight_hashes
from .release import load_release, versions


def run(folder, output, release=None, expected_count=None, config_file=None):
    if output.exists():
        raise FileExistsError(output)
    selected = selected_release()
    if release and selected and Path(release).resolve() != selected:
        raise ValueError("Указанный --release отличается от релиза приложения.")
    release = Path(release).resolve() if release else selected
    if config_file and release:
        raise ValueError("Выберите либо замороженный релиз, либо настройки эксперимента.")
    release_digest = sha256(release) if release else None
    if release:
        config = load_release(release)
    elif config_file:
        config = load_config(config_file)
    else:
        config = settings()
    folder = folder.resolve()
    paths = sorted(
        p for p in folder.rglob("*") if p.is_file() and p.suffix.lower() in SUFFIXES
    )
    if not paths:
        raise ValueError("В папке нет JPEG/PNG")
    if expected_count is not None and len(paths) != expected_count:
        raise ValueError(f"Ожидалось {expected_count} кадров, найдено {len(paths)}")
    hashes = weight_hashes(config)
    detector = Detector(**config)
    start = perf_counter()
    records = []
    fingerprints = []
    diagnostics = {}
    for path in paths:
        with Image.open(path) as raw:
            image = visible_rgb(raw)
            records.append(
                dict(
                    image=path.relative_to(folder).as_posix(),
                    width=image.width,
                    height=image.height,
                    detections=detector.predict(image),
                )
            )
        diagnostics[records[-1]["image"]] = detector.last_diagnostics.copy()
        fingerprints.append(dict(image=records[-1]["image"], sha256=sha256(path)))
    seconds = perf_counter() - start
    if release and sha256(release) != release_digest:
        raise ValueError("Релиз изменился во время прогона.")
    if hashes != weight_hashes(config):
        raise ValueError("Весовой файл изменился во время пакетного прогона.")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp) / "result"
        stage.mkdir()
        write_json(stage / "predictions.json", records)
        write_json(
            stage / "run.json",
            dict(
                config=config,
                release_sha256=release_digest,
                weights_sha256=hashes[0],
                weight_hashes=hashes,
                diagnostics=diagnostics,
                packages=versions(),
                images=len(records),
                seconds=seconds,
                hardware=hardware_report(),
                finished_utc=datetime.now(timezone.utc).isoformat(),
                input=fingerprints,
                output_sha256=sha256(stage / "predictions.json"),
            ),
        )
        stage.rename(output)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument(
        "--release", type=Path, help="Путь к release.json, по умолчанию выбранный релиз приложения"
    )
    p.add_argument(
        "--expected-count", type=int, help="Проверить количество файлов перед прогоном"
    )
    p.add_argument("--config", type=Path, dest="config_file", help="JSON параметров экспериментального детектора")
    run(**vars(p.parse_args()))
