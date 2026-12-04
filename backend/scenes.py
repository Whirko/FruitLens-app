import csv
import io
import json
import logging
import pickle
from datetime import date as Date
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request, UploadFile
from fastapi.responses import Response
from PIL import Image, UnidentifiedImageError

from ml.detector import visible_rgb

from .nutrition import BY_CLASS
from .schemas import FruitName, SaveScene
from .storage import SCENE_FIELDS, connection, expire_previews, promote_scene, scene_data, utc_now

router = APIRouter()
logger = logging.getLogger(__name__)
MAX_FILE = 16 * 1024 * 1024
MAX_PIXELS = 25_000_000


def decode(raw):
    if not raw:
        raise HTTPException(422, 'Файл пуст. Выберите фотографию JPEG или PNG.')
    try:
        with Image.open(io.BytesIO(raw)) as probe:
            fmt = probe.format
            if fmt not in {'JPEG', 'PNG'}:
                raise HTTPException(415, 'Поддерживаются только фотографии JPEG и PNG.')
            if probe.width * probe.height > MAX_PIXELS:
                raise HTTPException(413, 'Разрешение превышает 25 мегапикселей.')
            if getattr(probe, 'n_frames', 1) != 1:
                raise HTTPException(415, 'Выберите один неподвижный кадр.')
            probe.verify()
        with Image.open(io.BytesIO(raw)) as image:
            return visible_rgb(image), Image.MIME[fmt]
    except Image.DecompressionBombError as error:
        raise HTTPException(413, 'Слишком большое разрешение фотографии.') from error
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError) as error:
        raise HTTPException(422, 'Не удалось прочитать изображение. Проверьте файл.') from error


def find_scene(db, scene_id, saved_only=True):
    query = f'SELECT {SCENE_FIELDS} FROM scenes WHERE id=?'
    if saved_only:
        query += ' AND saved=1'
    row = db.execute(query, (scene_id,)).fetchone()
    if row is None:
        raise HTTPException(404, 'Сцена не найдена. Для нового анализа загрузите фото снова.')
    return scene_data(row, BY_CLASS)


def saved_scenes(db):
    rows = db.execute(f'SELECT {SCENE_FIELDS} FROM scenes WHERE saved=1 ORDER BY date DESC, created_at DESC')
    return [scene_data(row, BY_CLASS) for row in rows]


@router.post('/scan')
def scan(request: Request, file: UploadFile):
    raw = file.file.read(MAX_FILE + 1)
    if len(raw) > MAX_FILE:
        raise HTTPException(413, 'Размер файла превышает 16 МиБ.')
    image, media_type = decode(raw)
    width, height = image.size
    with image:
        try:
            detections = request.app.state.detect(image)
        except FileNotFoundError as error:
            raise HTTPException(503, 'Веса модели отсутствуют. Установите их по инструкции в README.') from error
        except (ImportError, RuntimeError, OSError, ValueError, EOFError, KeyError, pickle.UnpicklingError) as error:
            logger.exception('Ошибка локального детектора')
            raise HTTPException(503, 'Ошибка детектора. Проверьте файл весов и установку PyTorch.') from error

    filename = (file.filename or 'photo').replace('\\', '/').rsplit('/', 1)[-1][:255]
    scene_id = uuid4().hex
    with connection(request.app.state.db) as db:
        expire_previews(db)
        db.execute("""INSERT INTO scenes
            (id, created_at, date, filename, media_type, image, width, height, detections)
            VALUES(?,?,?,?,?,?,?,?,?)""",
            (scene_id, utc_now(), Date.today().isoformat(), filename, media_type, raw, width, height,
             json.dumps(detections, allow_nan=False)))
        return find_scene(db, scene_id, saved_only=False)


@router.get('/images/{scene_id}')
def get_image(request: Request, scene_id: str):
    with connection(request.app.state.db) as db:
        row = db.execute('SELECT image,media_type FROM scenes WHERE id=?', (scene_id,)).fetchone()
        if row is None:
            raise HTTPException(404, 'Изображение не найдено.')
        return Response(row['image'], media_type=row['media_type'],
                        headers={'X-Content-Type-Options': 'nosniff', 'Cache-Control': 'private'})


@router.post('/history')
def save_scene(request: Request, body: SaveScene):
    with connection(request.app.state.db) as db:
        promote_scene(db, body.scan_id, body.date)
        return find_scene(db, body.scan_id)


@router.get('/history')
def history(request: Request, q: str = '', fruit: FruitName | None = None, date: Date | None = None):
    with connection(request.app.state.db) as db:
        items = saved_scenes(db)
    search = q.strip().casefold()
    return [item for item in items
            if (not date or item['date'] == date.isoformat())
            and (not fruit or item['counts'][fruit])
            and (search in item['filename'].casefold() or search in item['date']
                 or any(count and (search in key or search in BY_CLASS[key]['name'].casefold())
                        for key, count in item['counts'].items()))]


@router.get('/history/{scene_id}')
def get_scene(request: Request, scene_id: str):
    with connection(request.app.state.db) as db:
        return find_scene(db, scene_id)


@router.get('/export/{fmt}')
def export_scenes(request: Request, fmt: Literal['json', 'csv'], scene_id: str | None = None):
    with connection(request.app.state.db) as db:
        scenes = [find_scene(db, scene_id)] if scene_id is not None else saved_scenes(db)
    headers = {'Content-Disposition': f'attachment; filename="fruitlens-{scene_id or "history"}.{fmt}"'}
    if fmt == 'json':
        return Response(json.dumps(scenes, ensure_ascii=False, indent=2), media_type='application/json',
                        headers=headers)
    output = io.StringIO(newline='')
    writer = csv.writer(output)
    writer.writerow(['scene_id', 'date', 'filename', 'width', 'height', *BY_CLASS, 'class_name',
                     'confidence', 'x1', 'y1', 'x2', 'y2'])
    for scene in scenes:
        filename = scene['filename']
        if filename.lstrip().startswith(('=', '+', '-', '@')) or filename.startswith(('\t', '\r', '\n')):
            filename = "'" + filename
        base = [scene['id'], scene['date'], filename, scene['width'], scene['height'],
                *scene['counts'].values()]
        if not scene['detections']:
            writer.writerow([*base, *[''] * 6])
        for obj in scene['detections']:
            writer.writerow([*base, obj['class_name'], obj['confidence'], *obj['bbox']])
    return Response(output.getvalue().encode('utf-8-sig'), media_type='text/csv', headers=headers)
