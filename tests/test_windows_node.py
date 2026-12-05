"""Portable Node bootstrap invariants, independent of the test host OS."""
import hashlib
import io
import os
import zipfile

import pytest

from scripts import windows_node


def test_reject_bad_checksum_then_retry(tmp_path, monkeypatch):
    target = tmp_path / windows_node.DIRECTORY
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr(f"{target.name}/node.exe", b"fixture")
        archive.writestr(f"{target.name}/npm.cmd", b"fixture")
    payload = stream.getvalue()
    monkeypatch.setattr(windows_node, "SHA256", hashlib.sha256(payload).hexdigest())
    responses = iter([b"incomplete", payload])
    monkeypatch.setattr(windows_node, "urlopen", lambda *a, **k: io.BytesIO(next(responses)))

    with pytest.raises(RuntimeError, match="SHA-256"):
        windows_node.install_portable(target)
    assert not list(tmp_path.iterdir())
    windows_node.install_portable(target)
    assert (target / "node.exe").read_bytes() == b"fixture"


def test_reuse_compatible_system_then_local_node(tmp_path, monkeypatch):
    path = os.environ["PATH"]
    monkeypatch.setattr(windows_node, "install_portable", lambda p: pytest.fail("unexpected download"))
    monkeypatch.setattr(windows_node.shutil, "which", lambda name: name)
    monkeypatch.setattr(windows_node, "node_version", lambda *args: windows_node.VERSION)
    npm, env = windows_node.resolve_npm(tmp_path)
    assert npm == "npm.cmd" and env["PATH"] == path

    monkeypatch.setattr(windows_node, "node_version",
                        lambda node, *args: None if node == "node.exe" else windows_node.VERSION)
    npm, env = windows_node.resolve_npm(tmp_path)
    assert npm.name == "npm.cmd" and npm.parent.name == windows_node.DIRECTORY
    assert env["PATH"] == str(npm.parent) + os.pathsep + path
    assert os.environ["PATH"] == path


def test_download_failure_explains_manual_fallback(tmp_path, monkeypatch):
    monkeypatch.setattr(windows_node, "node_version", lambda *args: None)

    def offline(*args, **kwargs):
        raise OSError("network unavailable")

    monkeypatch.setattr(windows_node, "urlopen", offline)
    with pytest.raises(RuntimeError, match=r"network unavailable\n.*Node.js 22 x64.*fruitlens\.cmd start"):
        windows_node.resolve_npm(tmp_path)
    assert not (tmp_path / ".local/runtimes" / windows_node.DIRECTORY).exists()
