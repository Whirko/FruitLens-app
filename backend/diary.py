import json
from datetime import date as Date, timedelta
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query, Request, Response

from .nutrition import FRUITS, NUTRIENTS, nutrients_for
from .schemas import Goals, Meal, Portion
from .storage import connection, entry_data, promote_scene, utc_now

router = APIRouter()


@router.get('/fruits')
def fruits():
    return FRUITS


@router.get('/goals')
def goals(request: Request):
    with connection(request.app.state.db) as db:
        row = db.execute("SELECT value FROM settings WHERE key='goals'").fetchone()
        return json.loads(row[0]) if row else Goals().model_dump()


@router.put('/goals')
def save_goals(request: Request, body: Goals):
    with connection(request.app.state.db) as db:
        db.execute("INSERT INTO settings(key,value) VALUES ('goals',?) "
                   "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (body.model_dump_json(),))
    return body


@router.post('/diary', status_code=201)
def add_meal(request: Request, body: Meal):
    scene_id = body.save_scene.scan_id if body.save_scene else body.scene_id
    values = portion_values(body)
    entry_id = uuid4().hex
    with connection(request.app.state.db) as db:
        if body.save_scene:
            promote_scene(db, scene_id, body.save_scene.date)
        if scene_id is not None and not db.execute('SELECT 1 FROM scenes WHERE saved=1 AND id=?',
                                                   (scene_id,)).fetchone():
            raise HTTPException(404, 'Сохранённая сцена не найдена.')
        db.execute('INSERT INTO diary (id,date,created_at,scene_id,grams,totals) '
                   'VALUES (:id,:date,:created_at,:scene_id,:grams,:totals)',
                   {**values, 'id': entry_id, 'created_at': utc_now(), 'scene_id': scene_id})
        return entry_data(db.execute('SELECT * FROM diary WHERE id=?', (entry_id,)).fetchone())


def portion_values(body: Portion):
    grams = {name: mass for name, mass in body.grams.items() if mass > 0}
    return {'date': body.date.isoformat(), 'grams': json.dumps(grams),
            'totals': json.dumps(nutrients_for(grams))}


@router.put('/diary/{entry_id}')
def update_meal(request: Request, entry_id: str, body: Portion):
    with connection(request.app.state.db) as db:
        changed = db.execute('UPDATE diary SET date=:date, grams=:grams, totals=:totals WHERE id=:id',
                             {**portion_values(body), 'id': entry_id})
        if not changed.rowcount:
            raise HTTPException(404, 'Запись дневника не найдена.')
        return entry_data(db.execute('SELECT * FROM diary WHERE id=?', (entry_id,)).fetchone())


@router.get('/diary')
def diary(request: Request, date: Date | None = None):
    query = 'SELECT * FROM diary'
    args = ()
    if date:
        query += ' WHERE date=?'
        args = (date.isoformat(),)
    with connection(request.app.state.db) as db:
        return [entry_data(row) for row in db.execute(query + ' ORDER BY date DESC, created_at DESC', args)]


@router.delete('/diary/{entry_id}', status_code=204)
def remove_meal(request: Request, entry_id: str):
    with connection(request.app.state.db) as db:
        if db.execute('DELETE FROM diary WHERE id=?', (entry_id,)).rowcount == 0:
            raise HTTPException(404, 'Запись дневника не найдена.')
    return Response(status_code=204)


@router.get('/stats')
def stats(request: Request, days: int = Query(7, ge=1, le=366), end: Date | None = None):
    end = end or Date.today()
    if end.toordinal() < days:
        raise HTTPException(422, 'Период выходит за пределы календаря.')
    start = end - timedelta(days=days - 1)
    by_day = {(start + timedelta(days=i)).isoformat(): dict.fromkeys(NUTRIENTS, 0.0) for i in range(days)}
    with connection(request.app.state.db) as db:
        rows = db.execute('SELECT date,grams,totals FROM diary WHERE date BETWEEN ? AND ?',
                          (start.isoformat(), end.isoformat()))
        for row in rows:
            for name, value in entry_data(row)['totals'].items():
                by_day[row['date']][name] += value
    return {'days': [{'date': day, **{name: round(value, 6) for name, value in info.items()}}
                     for day, info in by_day.items()],
            'totals': {name: round(sum(d[name] for d in by_day.values()), 6) for name in NUTRIENTS}}
