"""API-контракт, сохранность данных и обработка ошибок без загрузки модели."""
import csv
import io
import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend.main import create_app
from backend.storage import connection
from scripts.app import reset_db

ROOT = Path(__file__).resolve().parents[1]
OBJECT = {'class_name': 'apple', 'confidence': .91, 'bbox': [3., 2., 18., 15.]}


def photo(fmt='JPEG', orientation=None):
    buf = io.BytesIO()
    exif = Image.Exif()
    if orientation:
        exif[274] = orientation
    Image.new('RGB', (22, 16), 'green').save(buf, fmt, exif=exif)
    return buf.getvalue()


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path, lambda image: [OBJECT])) as client:
        yield client


def upload(client, raw=None, name='Яблоки.jpg'):
    raw = photo() if raw is None else raw
    return client.post('/api/scan', files={'file': (name, raw, 'application/octet-stream')})


@pytest.mark.parametrize('fmt', ['JPEG', 'PNG'])
def test_upload_counts_export_and_filters(client, fmt):
    raw = photo(fmt)
    scene = upload(client, raw, '=fruit.jpg').json()
    assert scene['counts'] == {'apple': 1, 'banana': 0, 'pear': 0, 'orange': 0}
    assert [scene['width'], scene['height']] == [22, 16]
    assert scene['detections'] == [OBJECT]
    assert not scene['saved']
    assert client.get(scene['image_url']).content == raw
    assert client.get('/api/history').json() == []
    assert client.get('/api/history/' + scene['id']).status_code == 404
    saved = client.post('/api/history', json={'scan_id': scene['id'], 'date': '2026-12-03'}).json()
    assert saved['saved'] and saved['date'] == '2026-12-03'
    assert client.post('/api/history', json={'scan_id': scene['id']}).json() == saved
    assert client.get('/api/history', params={'fruit': 'apple', 'q': 'ЯБЛ', 'date': '2026-12-03'}).json() == [saved]
    assert client.get('/api/history', params={'fruit': 'pear'}).json() == []
    for params in ({}, {'scene_id': scene['id']}):
        assert client.get('/api/export/json', params=params).json() == [saved]
        export = client.get('/api/export/csv', params=params)
        row, = csv.DictReader(io.StringIO(export.content.decode('utf-8-sig')))
        assert row['scene_id'] == scene['id'] and row['class_name'] == 'apple'
        assert row['filename'] == "'=fruit.jpg"
        assert float(row['confidence']) == .91
        assert list(map(float, [row[k] for k in ('x1', 'y1', 'x2', 'y2')])) == OBJECT['bbox']


def test_exif_and_empty_scene(tmp_path):
    sizes = []

    def spy(image):
        sizes.append(image.size)
        return []

    with TestClient(create_app(tmp_path, spy)) as client:
        scene = upload(client, photo(orientation=6)).json()
        assert sizes == [(16, 22)]
        assert (scene['width'], scene['height']) == sizes[0]
        assert scene['detections'] == [] and sum(scene['counts'].values()) == 0
        client.post('/api/history', json={'scan_id': scene['id']}).raise_for_status()
        row, = csv.DictReader(io.StringIO(client.get('/api/export/csv').content.decode('utf-8-sig')))
        assert row['class_name'] == '' and row['apple'] == '0'


def test_failed_detection_empty_history(tmp_path):
    def missing(image):
        raise FileNotFoundError('weights.pt')

    with TestClient(create_app(tmp_path, missing)) as client:
        assert upload(client).status_code == 503
        assert client.get('/api/history').json() == []


@pytest.mark.parametrize(('file', 'status'), [(b'', 422), (b'junk', 422), (photo()[:100], 422),
                                              (b'x' * (16 * 1024**2 + 1), 413)])
def test_bad_files(client, file, status):
    assert upload(client, file).status_code == status


def test_wrong_format(client):
    buf = io.BytesIO()
    Image.new('RGB', (4, 4)).save(buf, format='GIF')
    assert upload(client, buf.getvalue()).status_code == 415


def test_catalog_provides_edible_mass_per_single_fruit(client):
    catalog = client.get('/api/fruits').json()
    assert {f['class_name']: f['typical_edible_g'] for f in catalog} == {
        'apple': 182, 'banana': 118, 'pear': 178, 'orange': 131,
    }
    assert all(f['basis_g'] == 100 for f in catalog)


def test_mixed_meals_and_period_stats(client):
    by_name = {item['class_name']: item for item in client.get('/api/fruits').json()}
    assert by_name['apple']['fdc_id'] == 171688 and by_name['banana']['units']['vitamin_c'] == 'mg'
    params = {'grams': {'apple': 50, 'banana': 200}, 'date': '2026-12-04'}
    entry = client.post('/api/diary', json=params)
    assert entry.status_code == 201
    assert entry.json()['totals']['kcal'] == 204
    assert entry.json()['totals']['fiber'] == 6.4
    client.post('/api/diary', json={'date': '2026-12-03', 'grams': {'pear': 100}}).raise_for_status()
    days = client.get('/api/stats', params={'days': 2, 'end': '2026-12-04'}).json()
    assert [d['kcal'] for d in days['days']] == [57, 204] and days['totals']['kcal'] == 261
    assert client.get('/api/stats', params={'days': 1, 'end': '2026-12-05'}).json()['totals']['kcal'] == 0
    assert client.get('/api/diary', params={'date': '2026-12-04'}).json() == [entry.json()]
    assert client.delete('/api/diary/' + entry.json()['id']).status_code == 204
    assert client.get('/api/stats', params={'days': 1, 'end': '2026-12-04'}).json()['totals']['kcal'] == 0


@pytest.mark.parametrize('grams', [{}, {'apple': 0}, {'apple': -1}, {'other': 10}, {'apple': 'nan'}])
def test_bad_mass(client, grams):
    assert client.post('/api/diary', json={'grams': grams, 'date': '2026-12-03'}).status_code == 422


def test_diary_scene_link_requires_saved_scene(client):
    scene = upload(client).json()
    meal = {'grams': {'apple': 100}, 'date': '2026-12-03', 'scene_id': scene['id']}
    assert client.post('/api/diary', json=meal).status_code == 404
    client.post('/api/history', json={'scan_id': scene['id']}).raise_for_status()
    assert client.post('/api/diary', json=meal).json()['scene_id'] == scene['id']


def test_real_process_restart(tmp_path):
    raw = photo()
    goals = {'kcal': 1920, 'fat': 40, 'protein': 50, 'carbs': 130}
    with TestClient(create_app(tmp_path, lambda image: [OBJECT])) as client:
        scene = upload(client, raw).json()
        client.post('/api/history', json={'scan_id': scene['id']}).raise_for_status()
        client.put('/api/goals', json=goals).raise_for_status()
        client.post('/api/diary', json={'grams': {'apple': 50}, 'date': '2026-12-04'}).raise_for_status()
    script = """
import json
from fastapi.testclient import TestClient
from backend.main import create_app
with TestClient(create_app(detector=lambda image: [])) as client:
    saved, = client.get('/api/history').json()
    print(json.dumps([saved, client.get(saved['image_url']).content.hex(),
                      client.get('/api/diary').json(), client.get('/api/goals').json()]))
"""
    child = subprocess.run([sys.executable, '-c', script], cwd=ROOT, capture_output=True,
                           env={**os.environ, 'FRUITLENS_DATA_DIR': str(tmp_path)}, check=True, text=True)
    saved, image_hex, entries, stored_goals = json.loads(child.stdout.splitlines()[-1])
    assert saved['id'] == scene['id'] and saved['detections'] == [OBJECT]
    assert bytes.fromhex(image_hex) == raw and stored_goals == goals and entries[0]['totals']['kcal'] == 26


def test_separate_record_export(client):
    ids = []
    for name in ['Первые.jpg', 'Вторые.jpg']:
        scene = upload(client, name=name).json()
        ids.append(scene['id'])
        client.post('/api/history', json={'scan_id': scene['id']}).raise_for_status()
    assert len(client.get('/api/export/json').json()) == 2
    assert [row['id'] for row in client.get('/api/export/json', params={'scene_id': ids[0]}).json()] == ids[:1]


def test_missing_weights_on_default_detector(tmp_path, monkeypatch):
    # Import before patching: release captures detector.ROOT on its first import.
    # Patch both modules so the temporary path is restored after this test.
    from ml import detector, release
    monkeypatch.setattr(detector, 'ROOT', tmp_path)
    monkeypatch.setattr(release, 'ROOT', tmp_path)
    (tmp_path / 'ml').mkdir()
    (tmp_path / 'ml/config.json').write_text('{"weights":"absent.pt"}')
    monkeypatch.delenv('FRUITLENS_RELEASE', raising=False)
    with TestClient(create_app(tmp_path)) as client:
        assert client.get('/api/health').json() == {'status': 'ok', 'weights_available': False}
        assert upload(client).status_code == 503
        assert client.get('/api/history').json() == []


def test_bad_scene_id_for_meal(client):
    assert client.post('/api/diary', json={'date': '2026-12-03', 'grams': {'apple': 1},
                                           'scene_id': ''}).status_code == 404


def test_scan_portion_edit_preserves_automatic_output(client):
    raw = photo()
    draft = upload(client, raw).json()
    scene_id = draft['id']
    date = '2026-12-03'
    new = client.post('/api/diary', json={
        'date': date, 'grams': {'apple': 50, 'banana': 200},
        'save_scene': {'scan_id': scene_id, 'date': date},
    })
    new.raise_for_status()
    entry = new.json()
    assert entry['scene_id'] == scene_id
    assert entry['totals']['kcal'] == 204
    assert entry['totals']['potassium'] == 769.5
    assert entry['totals']['iron'] == .58
    saved = client.post('/api/history', json={'scan_id': scene_id, 'date': '2026-12-10'}).json()
    assert saved['date'] == date
    exports = client.get('/api/export/json', params={'scene_id': scene_id}).content
    assert client.get(draft['image_url']).content == raw
    url = '/api/diary/' + entry['id']
    payload = {'date': '2026-12-04', 'grams': {'pear': 100}}
    assert client.put(url, json={**payload, 'scene_id': None}).status_code == 422
    assert client.put(url, json={**payload, 'grams': {'pear': -5}}).status_code == 422
    assert client.get('/api/diary').json() == [entry]
    revised = client.put(url, json=payload).json()
    assert revised['scene_id'] == scene_id and revised['id'] == entry['id']
    assert revised['grams'] == {'pear': 100} and revised['totals']['kcal'] == 57
    assert revised['created_at'] == entry['created_at']
    assert client.put(url, json=payload).json() == revised
    assert client.put('/api/diary/missing', json=payload).status_code == 404
    assert client.get('/api/stats', params={'days': 2, 'end': '2026-12-04'}).json()['totals']['kcal'] == 57
    assert client.get('/api/export/json', params={'scene_id': scene_id}).content == exports
    assert client.get(draft['image_url']).content == raw


def test_invalid_portion_leaves_draft_unsaved(client):
    scene = upload(client).json()
    meal = {'date': '2026-12-04', 'grams': {'pear': 0}, 'save_scene': {'scan_id': scene['id']}}
    assert client.post('/api/diary', json=meal).status_code == 422
    meal.update(grams={'pear': 1}, scene_id=scene['id'])
    assert client.post('/api/diary', json=meal).status_code == 422
    assert client.get('/api/history').json() == client.get('/api/diary').json() == []


def test_entries_from_previous_version_keep_snapshots_and_gain_minerals(client):
    meal = client.post('/api/diary', json={'date': '2026-12-03', 'grams': {'banana': 100}}).json()
    with connection(client.app.state.db) as db:
        db.execute('UPDATE diary SET totals=? WHERE id=?', (json.dumps({'kcal': 88.9}), meal['id']))
    saved = client.get('/api/diary').json()[0]
    assert saved['totals']['kcal'] == 88.9
    assert saved['totals']['potassium'] == 358
    stats = client.get('/api/stats', params={'days': 1, 'end': '2026-12-03'}).json()
    assert stats['totals']['kcal'] == 88.9 and stats['days'][0]['potassium'] == 358


def test_scan_composites_transparency_and_retains_original(tmp_path):
    pixels = []
    def detector(image):
        pixels.extend([image.getpixel((0, 0)), image.getpixel((1, 0))])
        return []
    image = Image.new('RGBA', (2, 1))
    image.putdata([(197, 8, 24, 0), (0, 0, 255, 128)])
    buf = io.BytesIO()
    image.save(buf, format='PNG')
    with TestClient(create_app(tmp_path, detector)) as client:
        scene = upload(client, buf.getvalue(), 'alpha.png').json()
        assert pixels == [(255, 255, 255), (127, 127, 255)]
        assert client.get(scene['image_url']).content == buf.getvalue()


def test_failed_diary_insert_rolls_back_scene_promotion(client):
    draft = upload(client).json()
    with connection(client.app.state.db) as db:
        db.execute("""CREATE TRIGGER reject_meal BEFORE INSERT ON diary
                      BEGIN SELECT RAISE(ABORT, 'rejected meal'); END""")

    with pytest.raises(sqlite3.IntegrityError, match='rejected meal'):
        client.post('/api/diary', json={
            'date': '2026-12-04', 'grams': {'apple': 50},
            'save_scene': {'scan_id': draft['id'], 'date': '2026-12-04'},
        })

    assert client.get('/api/history').json() == client.get('/api/diary').json() == []
    with connection(client.app.state.db) as db:
        row = db.execute('SELECT saved,date FROM scenes WHERE id=?', (draft['id'],)).fetchone()
        assert tuple(row) == (0, draft['date'])


def test_reset_only_clears_user_data_with_confirmation(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("scripts.app.RUNTIME", tmp_path)
    monkeypatch.setenv('FRUITLENS_DATA_DIR', str(tmp_path))
    deployment = tmp_path / 'deployments.sqlite3'
    with closing(sqlite3.connect(deployment)) as db, db:
        db.execute('CREATE TABLE releases (id INTEGER PRIMARY KEY)')
        db.execute('INSERT INTO releases VALUES (1)')
    deployment_bytes = deployment.read_bytes()

    monkeypatch.setattr('builtins.input', lambda _: pytest.fail('active database must not prompt'))
    with TestClient(create_app(detector=lambda image: [OBJECT])) as client:
        scene = upload(client).json()
        client.post('/api/diary', json={
            'date': '2026-12-04', 'grams': {'apple': 100}, 'save_scene': {'scan_id': scene['id']},
        }).raise_for_status()
        client.put('/api/goals', json={'kcal': 1920}).raise_for_status()
        with pytest.raises(RuntimeError, match='Сначала остановите'):
            reset_db()
        assert client.get('/api/history').json()[0]['id'] == scene['id']

    path = tmp_path / 'fruitlens.sqlite3'
    monkeypatch.setattr('builtins.input', lambda _: 'cancel')
    reset_db()
    assert str(path) in capsys.readouterr().out
    with connection(path) as db:
        assert db.execute('SELECT COUNT(*) FROM diary').fetchone()[0] == 1
        assert db.execute('PRAGMA journal_mode').fetchone()[0] == 'wal'

    # Keep a reader open to ensure SQLite controls the WAL throughout the reset.
    with closing(sqlite3.connect(path)) as reader:
        reader.execute('BEGIN')
        assert reader.execute('SELECT COUNT(*) FROM scenes').fetchone()[0] == 1
        assert path.with_name(path.name + '-wal').exists()
        monkeypatch.setattr('builtins.input', lambda _: 'RESET')
        reset_db()
        assert reader.execute('SELECT COUNT(*) FROM scenes').fetchone()[0] == 1
        reader.rollback()
        assert reader.execute('SELECT COUNT(*) FROM scenes').fetchone()[0] == 0

    with TestClient(create_app()) as client:
        assert client.get('/api/history').json() == client.get('/api/diary').json() == []
        assert client.get('/api/goals').json()['kcal'] == 0
    assert deployment.read_bytes() == deployment_bytes
