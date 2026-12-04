import hashlib
import io
from unittest.mock import Mock

import pytest

from ml import download as catalog


@pytest.mark.parametrize("name, release, dataset", [
    ("yolov8s-oiv7", "v8.3.0", "Open Images V7"),
    ("yolov8m-oiv7", "v8.3.0", "Open Images V7"),
    ("yolo26s", "v8.4.0", "COCO"),
    ("yolo26m", "v8.4.0", "COCO"),
])
def test_catalog_official_four(name, release, dataset):
    asset = catalog.ASSETS[name]
    assert asset.dataset == dataset
    assert catalog.asset_url(name) == f"https://github.com/ultralytics/assets/releases/download/{release}/{name}.pt"
    assert len(bytes.fromhex(asset.digest)) == 32
    assert catalog.CATALOG[name] == asset.digest


def test_checked_download_and_offline_reuse(tmp_path, monkeypatch):
    payload = b"checkpoint fixture"
    checksum = hashlib.sha256(payload).hexdigest()
    model = "yolo26s"
    original = catalog.ASSETS[model]
    monkeypatch.setitem(catalog.ASSETS, model, original._replace(digest=checksum))
    request = Mock(return_value=io.BytesIO(payload))
    monkeypatch.setattr(catalog, "urlopen", request)
    path = tmp_path / (model + ".pt")
    assert catalog.download(path, model) == path
    assert request.call_args.args[0].full_url == catalog.asset_url(model)
    assert catalog.download(path, model).read_bytes() == payload
    assert request.call_count == 1
    path.write_bytes(b"my existing file")
    with pytest.raises(ValueError, match="сумма"):
        catalog.download(path, model)
    assert path.read_bytes() == b"my existing file"
    assert request.call_count == 1


def test_bad_transport_checksum_removes_partial(tmp_path, monkeypatch):
    monkeypatch.setattr(catalog, "urlopen", lambda *a, **k: io.BytesIO(b"truncated"))
    with pytest.raises(ValueError, match="SHA-256"):
        catalog.download(tmp_path / "yolo26m.pt", "yolo26m")
    assert list(tmp_path.iterdir()) == []


def test_catalog_list_distinguishes_local_mismatch(tmp_path, capsys):
    (tmp_path / "yolo26s.pt").write_bytes(b"different file")
    (tmp_path / "my-best.pt").write_bytes(b"local")
    catalog.list_models(tmp_path)
    listing = capsys.readouterr().out.splitlines()
    assert any("yolo26s" in line and "SHA-256 отличается" in line for line in listing)
    assert any("my-best.pt" in line and "локальный файл" in line for line in listing)


def test_custom_local_starter_needs_no_download(tmp_path, monkeypatch):
    weights = tmp_path / "custom.pt"
    config = tmp_path / "config.json"
    config.write_text('{"weights":"custom.pt"}')
    monkeypatch.setattr(catalog, "urlopen", lambda *args: pytest.fail("unexpected download"))
    with pytest.raises(ValueError, match="custom.pt"):
        catalog.prepare_starter(config)
    weights.write_bytes(b"supplied locally")
    catalog.prepare_starter(config)
    assert weights.read_bytes() == b"supplied locally"
