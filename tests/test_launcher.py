"""Regression checks for offline startup, old installations and stale server records."""
import json
from types import SimpleNamespace

import pytest

from scripts import app


def test_prepared_adopts_old_build_and_detects_interruption(tmp_path, monkeypatch):
    frontend = tmp_path / "frontend"
    assets = frontend / "dist/assets"
    assets.mkdir(parents=True)
    (assets / "app.js").write_text("ok")
    (frontend / "dist/index.html").write_text('<script src="/assets/app.js"></script>')
    (tmp_path / "backend").mkdir()
    (tmp_path / "backend/requirements.txt").write_text("")
    (tmp_path / "requirements.txt").write_text("")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests/requirements.txt").write_text("")
    stamp = tmp_path / "ready"
    installing = tmp_path / "installing"
    monkeypatch.setattr(app, "ROOT", tmp_path)
    monkeypatch.setattr(app, "STAMP", stamp)
    monkeypatch.setattr(app, "INSTALLING", installing)
    monkeypatch.setattr(app, "install_fingerprint", lambda: "current")
    monkeypatch.setattr(app.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=0))
    assert app.prepared() and stamp.read_text() == "current"
    installing.touch()
    assert not app.prepared()
    installing.unlink()
    stamp.write_text("old")
    assert not app.prepared()
    stamp.write_text("current")
    (assets / "app.js").unlink()
    assert not app.prepared()


def test_stale_record_ignores_ready_token_and_foreign_address(tmp_path, monkeypatch, capsys):
    for name in ("RUNTIME", "READY", "STATE", "LOG"):
        path = getattr(app, name)
        monkeypatch.setattr(app, name, tmp_path if name == "RUNTIME" else tmp_path / path.name)
    app.READY.write_text("stale")
    app.STATE.write_text(json.dumps({"port": 8000, "token": "stale"}))
    monkeypatch.setattr(app, "weights_ready", lambda port: pytest.fail("contacted another listener"))
    app.status()
    message = capsys.readouterr().out
    assert "предыдущего запуска" in message and str(app.LOG) in message
    assert "http://" not in message
    app.stop()
    assert not app.STATE.exists()


def test_occupied_port_is_strict_except_for_default_start():
    with app.serving_socket(0) as other:
        port = other.getsockname()[1]
        with pytest.raises(RuntimeError, match="Не удалось занять"):
            app.serving_socket(port)
        with app.serving_socket(port, allow_fallback=True) as alternate:
            assert alternate.getsockname()[1] != port


def test_pytest_runner_isolates_database_and_preserves_failure(tmp_path, monkeypatch):
    from scripts import testing
    monkeypatch.setattr(testing, "ROOT", tmp_path)
    monkeypatch.setattr(testing, "install_test_dependencies", lambda: None)
    monkeypatch.setenv("FRUITLENS_DATA_DIR", "/must-not-use-user-db")
    monkeypatch.setenv("FRUITLENS_APP", "/must-not-use-training")
    monkeypatch.setenv("PYTEST_ADDOPTS", "--ignore=tests")
    calls = []

    def run(args, **kwargs):
        calls.append((args, kwargs))
        assert kwargs["cwd"] == tmp_path
        assert kwargs["env"]["FRUITLENS_DATA_DIR"].startswith(str(tmp_path / ".cache"))
        assert "FRUITLENS_APP" not in kwargs["env"]
        assert "PYTEST_ADDOPTS" not in kwargs["env"]
        return SimpleNamespace(returncode=1)

    monkeypatch.setattr(testing.subprocess, "run", run)
    assert testing.run_tests("test") == 1
    assert calls[0][0][:3] == [str(app.PYTHON), "-m", "pytest"]
    assert calls[0][0][-1] == "tests"
    assert not list((tmp_path / ".cache").iterdir())


def test_test_dependencies_refuse_system_python(tmp_path, monkeypatch):
    from scripts import testing
    monkeypatch.setattr(testing, "ENV", tmp_path / ".venv-app")
    monkeypatch.setattr(testing.subprocess, "run", lambda *a, **k: pytest.fail("must not install"))
    with pytest.raises(RuntimeError, match="только в .venv-app"):
        testing.install_test_dependencies()
