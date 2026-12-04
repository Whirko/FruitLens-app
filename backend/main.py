from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import diary, scenes
from .storage import database_path, initialize, storage_lock

ROOT = Path(__file__).resolve().parents[1]


def local_detection(image):
    from ml.detector import detect
    return detect(image)


def create_app(data_dir=None, detector=local_detection):
    @asynccontextmanager
    async def lifespan(app):
        with storage_lock(app.state.db):
            if detector is local_detection:
                from ml.detector import get_detector, selected_release, settings, weights_path

                try:
                    config = settings()
                    if selected_release():
                        from PIL import Image
                        # Exercise the serialized model, device and inference operators before readiness.
                        get_detector(config).predict(Image.new("RGB", (32, 32)))
                    elif weights_path(config).is_file():
                        get_detector(config)
                except Exception as exc:
                    raise RuntimeError(f"Не удалось загрузить модель FruitLens: {exc}") from exc
            initialize(app.state.db)
            yield

    app = FastAPI(title='FruitLens', version='1.0', lifespan=lifespan)
    app.state.db = database_path(data_dir)
    app.state.detect = detector

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request: Request, error: RequestValidationError):
        return JSONResponse(status_code=422, content={'detail': 'Проверьте поля запроса, формат даты и числа.'})

    @app.get('/api/health')
    def health():
        from ml.detector import weights_path
        try:
            available = weights_path().is_file()
        except (FileNotFoundError, ValueError, KeyError, ImportError):
            available = False
        return {'status': 'ok', 'weights_available': available}

    app.include_router(scenes.router, prefix='/api')
    app.include_router(diary.router, prefix='/api')
    dist = ROOT / 'frontend' / 'dist'
    if (dist / 'index.html').is_file():
        app.mount('/', StaticFiles(directory=dist, html=True), name='frontend')
    return app


app = create_app()
