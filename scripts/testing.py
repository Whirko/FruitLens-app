"""Local test entry points; application data is never used by the test processes."""
from importlib.metadata import PackageNotFoundError, version
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from scripts.app import ENV, PYTHON, ROOT


def install_test_dependencies():
    if Path(sys.prefix).resolve() != ENV.resolve():
        raise RuntimeError("Тестовые зависимости устанавливаются только в .venv-app.")
    from packaging.requirements import Requirement
    requirements = ROOT / "tests/requirements.txt"
    ready = True
    for line in requirements.read_text().splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        req = Requirement(line)
        try:
            ready &= version(req.name) in req.specifier
        except PackageNotFoundError:
            ready = False
    if not ready:
        subprocess.run([PYTHON, "-m", "pip", "install", "-r", requirements,
                        "-c", ROOT / "constraints.txt"], cwd=ROOT, check=True)
    subprocess.run([PYTHON, "-m", "pip", "check"], cwd=ROOT, check=True)


def run_tests(command):
    install_test_dependencies()
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    env.pop("FRUITLENS_APP", None)
    env.pop("PYTEST_ADDOPTS", None)
    env["PYTHONNOUSERSITE"] = "1"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    env["OMP_NUM_THREADS"] = "2"
    # Chromium creates Unix sockets under TMPDIR, with a 108-byte path limit on Linux.
    cache = ROOT / ".cache"
    cache.mkdir(exist_ok=True)
    temp_root = "/tmp" if command == "test-e2e" and sys.platform == "linux" else cache
    with tempfile.TemporaryDirectory(prefix="fruitlens-", dir=temp_root) as directory:
        work = Path(directory)
        env.update(FRUITLENS_DATA_DIR=str(work / "db"), TMPDIR=directory,
                   TEMP=directory, TMP=directory, MPLCONFIGDIR=str(work / "matplotlib"),
                   YOLO_CONFIG_DIR=str(work / "ultralytics"))
        if command == "test":
            args = [str(PYTHON), "-m", "pytest", "-q", "-ra", "-p", "no:cacheprovider", "tests"]
        else:
            node_bin = ROOT / ".local/runtimes/node-v22.23.5-linux-x64/bin"
            env["PATH"] = str(node_bin) + os.pathsep + env.get("PATH", "")
            node = shutil.which("node", path=env["PATH"])
            playwright = ROOT / "frontend/node_modules/@playwright/test/cli.js"
            if not node or not playwright.is_file():
                raise RuntimeError("Playwright не установлен. Выполните ./fruitlens install.")
            browser_cache = ROOT / ".cache/ms-playwright"
            if browser_cache.is_dir() and "PLAYWRIGHT_BROWSERS_PATH" not in env:
                env["PLAYWRIGHT_BROWSERS_PATH"] = str(browser_cache)
            # Resolve the installed Playwright browser without downloading anything.
            probe = subprocess.run([node, "--input-type=module", "-e",
                'import { chromium } from "@playwright/test"; console.log(chromium.executablePath())'],
                cwd=ROOT / "frontend", env=env, capture_output=True, text=True, check=True)
            browser = Path(env.get("FRUITLENS_CHROMIUM") or probe.stdout.strip()).expanduser().resolve()
            if not browser.is_file():
                raise RuntimeError("Браузер Playwright ещё не установлен. Для локальной установки: "
                    'PATH="$PWD/.local/runtimes/node-v22.23.5-linux-x64/bin:$PATH" '
                    'PLAYWRIGHT_BROWSERS_PATH="$PWD/.cache/ms-playwright" '
                    'frontend/node_modules/.bin/playwright install chromium. '
                    "Либо задайте FRUITLENS_CHROMIUM — путь к существующему Chromium.")
            env["FRUITLENS_CHROMIUM"] = str(browser)
            env["FRUITLENS_PYTHON"] = str(PYTHON)
            args = [node, str(playwright), "test", "--output", str(cache / "playwright-results")]
        print(f"{command}: Python {PYTHON}; временная SQLite; полный набор тестов.", flush=True)
        result = subprocess.run(args, cwd=ROOT if command == "test" else ROOT / "frontend", env=env)
        print(f"{command}: {'успешно' if result.returncode == 0 else 'ошибка'} (код {result.returncode}).", flush=True)
        if command == "test-e2e" and result.returncode:
            print(f"Отчёты Playwright: {cache / 'playwright-results'}", flush=True)
        return result.returncode
