"""Install and control a single local FruitLens server."""
import argparse
from contextlib import closing
from http.client import HTTPConnection, HTTPException
import json
import os
from pathlib import Path
import platform
import shutil
import socket
import sqlite3
import subprocess
import sys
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


def install():
    if sys.version_info[:2] != (3, 12):
        raise RuntimeError("Для установки запустите команду с Python 3.12.")
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if npm is None:
        raise RuntimeError("Установите Node.js и npm.")

    venv.EnvBuilder(with_pip=True).create(ENV)
    pip = [str(PYTHON), "-m", "pip", "install"]
    # On Linux and Windows x86-64, a GPU wheel also satisfies an unqualified == pin.
    x86_64 = platform.machine().lower() in {"x86_64", "amd64"}
    cpu = "+cpu" if x86_64 and sys.platform in {"linux", "win32"} else ""
    subprocess.run([*pip, "--no-deps", "--index-url", "https://download.pytorch.org/whl/cpu",
                    f"torch==2.7.1{cpu}", f"torchvision==0.22.1{cpu}"], check=True)
    subprocess.run([*pip, "-r", "requirements.txt", "-c", "constraints.txt"], check=True)
    if not os.environ.get("FRUITLENS_RELEASE"):
        subprocess.run([PYTHON, "-m", "ml.download"], check=True)
    subprocess.run([npm, "--prefix", "frontend", "ci", "--include=dev", "--workspaces=false"], check=True)
    subprocess.run([npm, "--prefix", "frontend", "run", "build"], check=True)
    print("FruitLens установлен. Запуск: python -m scripts.app start")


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


def serving_socket(port):
    listener = socket.socket()
    try:
        if os.name == "nt":
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind((HOST, port))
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
        if (read_state() or {}).get("token") != token or matches(STOP, token):
            return
        with serving_socket(port) as listener:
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

    manifest = selected_release()
    digest = sha256(manifest) if manifest else None
    token = uuid4().hex
    try:
        with server_lock():
            if not (ROOT / "frontend/dist/index.html").is_file():
                raise RuntimeError("Интерфейс не собран. Выполните python -m scripts.app install.")
            # Report a busy port immediately. The child binds the actual server socket.
            with serving_socket(port):
                pass
            STATE.write_text(json.dumps({"port": port, "token": token, "release_sha256": digest}), encoding="utf-8")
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
                if not weights_ready(port):
                    raise RuntimeError("Веса недоступны. Выполните install или проверьте выбранную модель.")
                started = True
                print(f"FruitLens готов: http://{HOST}:{port}")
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


def main():
    os.chdir(ROOT)
    if len(sys.argv) == 4 and sys.argv[1] == "_serve":
        serve(int(sys.argv[2]), sys.argv[3])
        return 0

    parser = argparse.ArgumentParser(description="Локальное приложение FruitLens")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("install", help="подготовить окружение, веса и интерфейс")
    launch = commands.add_parser("start", help="запустить локальный сервер")
    launch.add_argument("--port", type=int, default=os.environ.get("UVICORN_PORT") or "8000")
    commands.add_parser("stop", help="остановить локальный сервер")
    commands.add_parser("reset-db", help="очистить снимки, записи и цели")
    args = parser.parse_args()
    if args.command == "install":
        install()
        return 0
    if args.command == "start" and not 1 <= args.port <= 65535:
        parser.error("--port должен быть числом от 1 до 65535")
    if Path(sys.prefix).resolve() != ENV.resolve():
        if not PYTHON.is_file():
            if args.command == "stop" and not STATE.exists():
                print("FruitLens не запущен.")
                return 0
            raise RuntimeError("Сначала выполните python -m scripts.app install.")
        return subprocess.call([PYTHON, "-m", "scripts.app", *sys.argv[1:]])

    from filelock import FileLock
    RUNTIME.mkdir(exist_ok=True)
    with FileLock(RUNTIME / "app-command.lock", timeout=TIMEOUT):
        if args.command == "start":
            start(args.port)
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
    except (OSError, ValueError, RuntimeError, HTTPException, sqlite3.Error, subprocess.SubprocessError) as error:
        print(f"FruitLens: {error}", file=sys.stderr)
        raise SystemExit(1)
