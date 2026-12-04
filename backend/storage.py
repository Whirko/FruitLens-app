"""Одна транзакция на изменение. Фото и протокол сохраняются вместе."""
import json
import os
import sqlite3
from contextlib import contextmanager, closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from filelock import FileLock

from .nutrition import NUTRIENTS, nutrients_for


def database_path(data_dir=None):
    base = data_dir or os.environ.get('FRUITLENS_DATA_DIR', Path(__file__).resolve().parents[1] / 'runtime')
    return Path(base).expanduser().resolve() / 'fruitlens.sqlite3'


def storage_lock(path: Path):
    # The lease belongs to the database, even across different worktrees.
    return FileLock(path.resolve().with_suffix('.sqlite3.app.lock'), timeout=0)


@contextmanager
def connection(path: Path, *, existing=False):
    target = path.as_uri() + '?mode=rw' if existing else path
    with closing(sqlite3.connect(target, timeout=15, uri=existing)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        with db:
            yield db


def clear_user_storage(path: Path):
    # A logical reset keeps SQLite's database and WAL files under its own control.
    with connection(path, existing=True) as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("DELETE FROM diary")
        db.execute("DELETE FROM scenes")
        db.execute("DELETE FROM settings")


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def promote_scene(db, scene_id, date=None):
    db.execute('UPDATE scenes SET saved=1,date=COALESCE(?,date) WHERE id=? AND saved=0',
               (date.isoformat() if date is not None else None, scene_id))


def expire_previews(db):
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
    db.execute("DELETE FROM scenes WHERE saved=0 AND created_at < ?", (cutoff,))


def initialize(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with connection(path) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript("""
            CREATE TABLE IF NOT EXISTS scenes (
                id TEXT PRIMARY KEY, created_at TEXT NOT NULL, date TEXT NOT NULL,
                filename TEXT NOT NULL, media_type TEXT NOT NULL, image BLOB NOT NULL,
                width INTEGER NOT NULL, height INTEGER NOT NULL,
                detections TEXT NOT NULL, saved INTEGER NOT NULL DEFAULT 0
            );
            CREATE INDEX IF NOT EXISTS history_date ON scenes(saved, date DESC, created_at DESC);
            CREATE TABLE IF NOT EXISTS diary (
                id TEXT PRIMARY KEY, date TEXT NOT NULL, created_at TEXT NOT NULL,
                scene_id TEXT REFERENCES scenes(id), grams TEXT NOT NULL, totals TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS diary_date ON diary(date DESC, created_at DESC);
            CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        """)
        expire_previews(db)


SCENE_FIELDS = "id, created_at, date, filename, width, height, detections, saved"


def scene_data(row, classes):
    data = dict(row)
    data['saved'] = bool(data['saved'])
    data['detections'] = json.loads(data['detections'])
    data['counts'] = dict.fromkeys(classes, 0)
    for detection in data['detections']:
        data['counts'][detection['class_name']] += 1
    data['image_url'] = f"/api/images/{data['id']}"
    return data


def entry_data(row):
    grams = json.loads(row['grams'])
    totals = json.loads(row['totals'])
    # Older diary entries predate the mineral fields. Keep their recorded nutrient values.
    if any(n not in totals for n in NUTRIENTS):
        totals = {**nutrients_for(grams), **totals}
    return {**dict(row), 'grams': grams, 'totals': totals}
