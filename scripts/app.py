"""Install and control a single local FruitLens server."""
import argparse
from contextlib import closing
from http.client import HTTPConnection, HTTPException
import errno
import hashlib
from importlib.metadata import PackageNotFoundError, version
import json
import os
from pathlib import Path
import platform
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import sysconfig
import time
from uuid import uuid4
import venv

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / ".venv-app"
PYTHON = ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
RUNTIME = ROOT / "runtime"
STATE = RUNTIME / "app-server.json"
READY = RUNTIME / "app-ready"
STOP = RUNTIME / "app-stop"
LOG = RUNTIME / "app.log"
HOST = "127.0.0.1"
TIMEOUT = 60


STAMP = ENV / ".fruitlens-install"
INSTALLING = ENV / ".fruitlens-installing"


def install_fingerprint():
    files = [ROOT / path for path in ("requirements.txt", "backend/requirements.txt", "constraints.txt", "tests/requirements.txt")]
    frontend = ROOT / "frontend"
    files.extend(path for path in frontend.iterdir() if path.is_file())
    files.append(frontend / "tests/package.json")
    for folder in ("public", "src"):
        files.extend(path for path in (frontend / folder).rglob("*") if path.is_file())
    digest = hashlib.sha256()
    for path in sorted(files):
        digest.update(str(path.relative_to(ROOT)).encode() + b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def prepared():
    dist = ROOT / "frontend/dist"
    index = dist / "index.html"
    if INSTALLING.exists() or not index.is_file():
        return False
    assets = re.findall(r'(?:src|href)="/(assets/[^"]+)"', index.read_text())
    if not assets or not all((dist / asset).is_file() for asset in assets):
        return False
    try:
        from packaging.requirements import Requirement
        for path in ("requirements.txt", "backend/requirements.txt", "tests/requirements.txt"):
            for line in (ROOT / path).read_text().splitlines():
                if not line or line.startswith(("#", "-r ")):
                    continue
                req = Requirement(line)
                if version(req.name) not in req.specifier:
                    return False
    except (ImportError, PackageNotFoundError):
        return False
    fingerprint = install_fingerprint()
    if STAMP.is_file():
        return STAMP.read_text().strip() == fingerprint
    # Adopt a working installation from the previous launcher without running an installer.
    if subprocess.run([PYTHON, "-m", "pip", "check"], stdout=subprocess.DEVNULL).returncode:
        return False
    STAMP.write_text(fingerprint)
    return True


def prepare_model():
    from ml.detector import selected_release
    if not selected_release():
        from ml.download import prepare_starter
        prepare_starter(ROOT / "ml/config.json")
    from backend.main import warm_detector
    warm_detector()


def install_environment():
    if sys.version_info[:2] != (3, 12):
        raise RuntimeError("Для установки запустите команду с Python 3.12.")
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if npm is None or shutil.which("node") is None:
        raise RuntimeError("Установите Node.js 22 x64 с npm, добавьте его в PATH и откройте новую консоль.")

    if os.name == "nt":
        node_ok = subprocess.call(["node", "-e",
            "process.exit(process.arch === 'x64' && parseInt(process.versions.node) >= 22 ? 0 : 1)"])
        if node_ok:
            raise RuntimeError("Установите Node.js 22 x64 с npm и откройте новую консоль.")
    if not PYTHON.is_file() or subprocess.call(
        [PYTHON, "-m", "pip", "--version"], stdout=subprocess.DEVNULL
    ):
        venv.EnvBuilder(with_pip=True).create(ENV)
    INSTALLING.touch()
    pip = [str(PYTHON), "-m", "pip", "install"]
    # On Linux and Windows x86-64, a GPU wheel also satisfies an unqualified == pin.
    x86_64 = platform.machine().lower() in {"x86_64", "amd64"}
    cpu = "+cpu" if x86_64 and sys.platform in {"linux", "win32"} else ""
    subprocess.run([*pip, "--no-deps", "--index-url", "https://download.pytorch.org/whl/cpu",
                    f"torch==2.7.1{cpu}", f"torchvision==0.22.1{cpu}"], check=True)
    subprocess.run([*pip, "-r", "requirements.txt", "-c", "constraints.txt"], check=True)
    subprocess.run([PYTHON, "-c", "from scripts.testing import install_test_dependencies; install_test_dependencies()"], check=True)
    subprocess.run([npm, "--prefix", "frontend", "ci", "--include=dev", "--workspaces=true", "--include-workspace-root"], check=True)
    subprocess.run([npm, "--prefix", "frontend", "run", "build"], check=True)
    STAMP.write_text(install_fingerprint())
    INSTALLING.unlink()


def read_state():
    try:
        state = json.loads(STATE.read_text(encoding="utf-8"))
        port, token = state["port"], state["token"]
        if type(port) is int and 1 <= port <= 65535 and isinstance(token, str):
            return state
    except (ValueError, KeyError, TypeError, FileNotFoundError):
        pass
    return None


def matches(path, token):
    try:
        return path.read_text(encoding="ascii") == token
    except FileNotFoundError:
        return False


def server_lock():
    from filelock import FileLock

    return FileLock(RUNTIME / "app-server.lock", timeout=0)


def serving_socket(port, *, allow_fallback=False):
    listener = socket.socket()
    try:
        if os.name == "nt":
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            listener.bind((HOST, port))
        except OSError as error:
            busy = error.errno == errno.EADDRINUSE or getattr(error, "winerror", None) in (10013, 10048)
            if not allow_fallback or not busy:
                raise
            listener.bind((HOST, 0))
        listener.listen()
    except OSError as error:
        listener.close()
        raise RuntimeError(f"Не удалось занять {HOST}:{port}: {error}") from error
    return listener


def serve(port, token):
    import uvicorn

    if os.environ.get("FRUITLENS_DATA_DIR"):
        os.environ["FRUITLENS_DATA_DIR"] = str(Path(os.environ["FRUITLENS_DATA_DIR"]).expanduser().resolve())

    class LocalServer(uvicorn.Server):
        async def startup(self, sockets=None):
            await super().startup(sockets=sockets)
            if self.started:
                READY.write_text(token, encoding="ascii")

        async def on_tick(self, counter):
            if matches(STOP, token):
                self.should_exit = True
            return await super().on_tick(counter)

    with server_lock():
        # A caller that timed out may already have abandoned this launch.
        state = read_state()
        if not state or state["token"] != token or matches(STOP, token):
            return
        with serving_socket(port, allow_fallback=state.get("auto_port", False)) as listener:
            actual_port = listener.getsockname()[1]
            if actual_port != port:
                state["port"] = actual_port
                STATE.write_text(json.dumps(state), encoding="utf-8")
            server = LocalServer(uvicorn.Config(
                "backend.main:app", host=HOST, port=port, workers=1, timeout_graceful_shutdown=15,
            ))
            server.run(sockets=[listener])


def weights_ready(port):
    with closing(HTTPConnection(HOST, port, timeout=5)) as connection:
        connection.request("GET", "/api/health")
        response = connection.getresponse()
        health = json.loads(response.read())
    if response.status != 200 or health.get("status") != "ok":
        raise RuntimeError("Сервер не подтвердил готовность.")
    return health.get("weights_available") is True


def start(port):
    from filelock import Timeout

    from ml.detector import selected_release, sha256

    auto_port = port is None
    port = 8000 if auto_port else port
    manifest = selected_release()
    digest = sha256(manifest) if manifest else None
    token = uuid4().hex
    try:
        with server_lock():
            if not (ROOT / "frontend/dist/index.html").is_file():
                raise RuntimeError("Интерфейс не собран. Выполните python -m scripts.app install.")
            # Report a busy port immediately. The child binds the actual server socket.
            if not auto_port:
                with serving_socket(port):
                    pass
            if not manifest:
                from ml.download import prepare_starter
                prepare_starter(ROOT / "ml/config.json")
            STATE.write_text(json.dumps({"port": port, "auto_port": auto_port, "token": token, "release_sha256": digest}), encoding="utf-8")
    except Timeout:
        state = read_state()
        if state is None or not matches(READY, state["token"]):
            raise RuntimeError(f"Запущенный FruitLens ещё не готов. Журнал: {LOG}") from None
        if state.get("release_sha256") != digest:
            raise RuntimeError("У работающего сервера другой релиз. Выполните stop и затем start.")
        if not weights_ready(state["port"]):
            raise RuntimeError(f"FruitLens уже запущен, но веса недоступны. Журнал: {LOG}") from None
        print(f"FruitLens уже запущен: http://{HOST}:{state['port']}")
        return

    options = ({"creationflags": subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP}
               if os.name == "nt" else {"start_new_session": True})
    with LOG.open("w", encoding="utf-8") as log:
        process = subprocess.Popen(
            [PYTHON, "-m", "scripts.app", "_serve", str(port), token],
            stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, **options,
        )
    started = False
    try:
        deadline = time.monotonic() + TIMEOUT
        while process.poll() is None and time.monotonic() < deadline:
            if matches(READY, token):
                state = read_state()
                if not state or state["token"] != token:
                    raise RuntimeError("Не удалось подтвердить адрес управляемого сервера.")
                actual_port = state["port"]
                if not weights_ready(actual_port):
                    raise RuntimeError("Веса недоступны. Выполните install или проверьте выбранную модель.")
                started = True
                if actual_port != port:
                    print(f"Порт {port} занят. Выбран свободный порт {actual_port}.")
                print(f"FruitLens готов: http://{HOST}:{actual_port}")
                return
            time.sleep(0.1)
        errors = LOG.read_text(encoding="utf-8", errors="replace").splitlines()
        reason = next((line for line in reversed(errors) if "Не удалось загрузить модель FruitLens" in line), "")
        raise RuntimeError(f"Сервер не запустился. {reason} Журнал: {LOG}")
    finally:
        if not started:
            STOP.write_text(token, encoding="ascii")
            process.terminate()
            try:
                process.wait(timeout=20)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            STATE.unlink(missing_ok=True)


def status():
    from filelock import Timeout

    print(f"Журнал: {LOG}")
    try:
        with server_lock():
            if STATE.exists():
                print("FruitLens остановлен. Сохранилась запись предыдущего запуска.")
            else:
                print("FruitLens не запущен.")
            return
    except Timeout:
        pass
    state = read_state()
    if not state or not matches(READY, state["token"]):
        print("Процесс FruitLens запущен, готовность ещё не подтверждена.")
        return
    if not weights_ready(state["port"]):
        raise RuntimeError("У работающего сервера недоступны веса.")
    print(f"FruitLens готов: http://{HOST}:{state['port']}")


def stop():
    from filelock import Timeout

    try:
        with server_lock():
            STATE.unlink(missing_ok=True)
            print("FruitLens не запущен.")
            return
    except Timeout:
        pass
    state = read_state()
    if state is None:
        raise RuntimeError(f"Не удалось прочитать запись управляемого сервера: {STATE}")
    # Only the server with this launch token observes this stop request.
    STOP.write_text(state["token"], encoding="ascii")
    try:
        with server_lock().acquire(timeout=TIMEOUT):
            STATE.unlink(missing_ok=True)
    except Timeout as error:
        raise RuntimeError(f"Сервер ещё завершает работу. Журнал: {LOG}") from error
    print("FruitLens остановлен.")


def reset_db():
    from filelock import Timeout
    from backend.storage import clear_user_storage, database_path, storage_lock

    path = database_path()
    print(f"Хранилище FruitLens: {path}")
    try:
        with server_lock():
            pass
    except Timeout as error:
        raise RuntimeError("FruitLens запущен. Сначала остановите сервер.") from error
    if not path.is_file():
        print("Пользовательская база ещё не создана.")
        return
    # Hold the same lock as the FastAPI lifespan, including direct Uvicorn starts.
    try:
        with storage_lock(path):
            if input("Удалить снимки, записи и цели? Введите RESET: ").strip() != "RESET":
                print("Сброс отменён.")
                return
            clear_user_storage(path)
    except Timeout as error:
        raise RuntimeError("Хранилище используется. Сначала остановите сервер.") from error
    print("Пользовательское хранилище очищено.")


def windows_command(command):
    import msvcrt

    if sys.version_info[:2] != (3, 12) or sysconfig.get_platform() != "win-amd64":
        raise RuntimeError("Установите Python 3.12 x64.")
    RUNTIME.mkdir(exist_ok=True)
    # Serialize setup even before the project has pip or filelock installed.
    with (RUNTIME / "windows-launch.lock").open("a+b") as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        app = [PYTHON, "-m", "scripts.app"]
        dispatch = [*app, "_managed", *sys.argv[1:]]
        if command in ("start", "install"):
            if STATE.exists() and PYTHON.is_file():
                running = subprocess.run([*app, "_running"])
                if running.returncode == 0:
                    if command == "start":
                        return subprocess.call(dispatch)
                    raise RuntimeError("Перед установкой выполните fruitlens.cmd stop.")
                if running.returncode != 3:
                    running.check_returncode()
            if not PYTHON.is_file() or subprocess.call([*app, "_prepared"]) != 0:
                install_environment()
            if command == "install":
                return subprocess.call([*app, "_prepare_model"])
        elif not PYTHON.is_file() and not STATE.exists():
            print(f"FruitLens не запущен. Журнал: {LOG}")
            return 0
        return subprocess.call(dispatch)


def main():
    os.chdir(ROOT)
    if len(sys.argv) == 4 and sys.argv[1] == "_serve":
        serve(int(sys.argv[2]), sys.argv[3])
        return 0

    if sys.argv[1:] == ["_running"]:
        from filelock import Timeout
        try:
            with server_lock():
                return 3
        except Timeout:
            return 0
    if sys.argv[1:] == ["_prepared"]:
        return 0 if prepared() else 1
    if sys.argv[1:] == ["_prepare_model"]:
        prepare_model()
        return 0
    if sys.argv[1:] == ["_install_environment"]:
        install_environment()
        return 0

    parser = argparse.ArgumentParser(description="Локальное приложение FruitLens")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("install", help="подготовить окружение, веса и интерфейс")
    launch = commands.add_parser("start", help="запустить локальный сервер")
    launch.add_argument("--port", type=int, default=os.environ.get("UVICORN_PORT") or None)
    commands.add_parser("stop", help="остановить локальный сервер")
    commands.add_parser("status", help="показать состояние и адрес")
    commands.add_parser("test", help="установить тестовые зависимости и запустить pytest")
    commands.add_parser("test-e2e", help="запустить Playwright с установленным браузером")
    commands.add_parser("clear_bd", help="очистить снимки, записи и цели")
    managed = sys.argv[1:2] == ["_managed"]
    if managed:
        del sys.argv[1]
    args = parser.parse_args()
    if args.command == "start" and args.port is not None and not 1 <= args.port <= 65535:
        parser.error("--port должен быть числом от 1 до 65535")
    if os.name == "nt" and not managed and args.command in ("start", "install", "status", "stop"):
        return windows_command(args.command)
    if args.command == "install":
        if sys.platform.startswith("linux"):
            return subprocess.call([ROOT / "fruitlens", "install"])
        install_environment()
        subprocess.run([PYTHON, "-m", "scripts.app", "_prepare_model"], check=True)
        return 0
    if Path(sys.prefix).resolve() != ENV.resolve():
        if not PYTHON.is_file():
            if args.command == "stop" and not STATE.exists():
                print("FruitLens не запущен.")
                return 0
            raise RuntimeError("Сначала выполните python -m scripts.app install.")
        return subprocess.call([PYTHON, "-m", "scripts.app", *sys.argv[1:]])

    if args.command in ("test", "test-e2e"):
        from scripts.testing import run_tests
        return run_tests(args.command)

    from filelock import FileLock
    RUNTIME.mkdir(exist_ok=True)
    with FileLock(RUNTIME / "app-command.lock", timeout=TIMEOUT):
        if args.command == "start":
            start(args.port)
        elif args.command == "status":
            status()
        elif args.command == "stop":
            stop()
        else:
            reset_db()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(130)
    except EOFError:
        print("Сброс отменён.")
    except (OSError, ValueError, RuntimeError, HTTPException, sqlite3.Error, subprocess.SubprocessError, KeyError) as error:
        message = f"FruitLens: {error}"
        print(message, file=sys.stderr)
        if RUNTIME.is_dir() and sys.argv[1:2] in (["start"], ["stop"], ["status"], ["clear_bd"]):
            with LOG.open("a", encoding="utf-8") as stream:
                print(message, file=stream)
        raise SystemExit(1)
