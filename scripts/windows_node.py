"""Resolve npm for a Windows frontend build, using only the standard library."""
import hashlib
from http.client import HTTPException
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from urllib.request import urlopen
import zipfile


VERSION = "22.23.5"
DIRECTORY = f"node-v{VERSION}-win-x64"
URL = f"https://nodejs.org/dist/v{VERSION}/{DIRECTORY}.zip"
# https://nodejs.org/dist/v22.23.5/SHASUMS256.txt
SHA256 = "4a191082e9706866830379d577d2cc8a50c776fcd9436a8d061b063ed0d9a0e3"


def node_version(node, npm, env):
    if not node or not npm:
        return None
    try:
        version = subprocess.check_output(
            [node, "-p", "process.arch + ' ' + process.versions.node"], env=env,
            text=True, stderr=subprocess.DEVNULL, timeout=15,
        ).strip()
        arch, number = version.split()
        if arch != "x64" or int(number.split(".")[0]) < 22:
            return None
        npm_version = subprocess.check_output(
            [npm, "--version"], env=env, text=True, stderr=subprocess.DEVNULL, timeout=15,
        ).strip()
        if int(npm_version.split(".")[0]) >= 7:  # workspace support for npm ci
            return number
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return None


def install_portable(target):
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".node-", dir=target.parent) as temp:
        stage = Path(temp)
        archive = stage / "node.zip"
        print(f"Загрузка {URL}", flush=True)
        with urlopen(URL, timeout=120) as response, archive.open("wb") as stream:
            shutil.copyfileobj(response, stream)
        with archive.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != SHA256:
                raise RuntimeError("SHA-256 архива Node.js отличается от официальной.")
        with zipfile.ZipFile(archive) as package:
            package.extractall(stage)
        # windows_command holds the launcher lock. Publish only a complete extraction.
        if target.exists():
            target.rename(stage / "previous")
        (stage / DIRECTORY).rename(target)


def resolve_npm(root):
    env = os.environ.copy()
    npm = shutil.which("npm.cmd")
    version = node_version(shutil.which("node.exe"), npm, env)
    if version:
        print(f"Node.js {version} x64 из PATH, npm: {npm}", flush=True)
        return npm, env

    target = root / ".local" / "runtimes" / DIRECTORY
    env["PATH"] = str(target) + os.pathsep + env.get("PATH", "")
    node, npm = target / "node.exe", target / "npm.cmd"
    try:
        if node_version(node, npm, env) != VERSION:
            install_portable(target)
            if node_version(node, npm, env) != VERSION:
                raise RuntimeError("Не удалось запустить node.exe или npm.cmd из архива.")
    except (OSError, HTTPException, zipfile.BadZipFile, RuntimeError) as error:
        raise RuntimeError(
            f"Не удалось подготовить Node.js: {error}\n"
            "Установите Node.js 22 x64 с npm, откройте новую PowerShell и повторите .\\fruitlens.cmd start."
        ) from error
    print(f"Node.js {VERSION} x64 из папки проекта: {target}", flush=True)
    return npm, env
