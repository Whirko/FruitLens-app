import { useState } from 'react'
import {
  ArrowDownToLine,
  BookOpen,
  ChevronLeft,
  ChevronRight,
  Image as Photo,
  Pencil,
  Plus,
  Trash2,
} from 'lucide-react'
import {
  api,
  classes,
  displayDate,
  errorText,
  fmt,
  fruitNames,
  localDate,
  today,
  type Entry,
  type Goals,
  type Scene,
} from './api'
import { Alert, Empty, ExportLinks, Loading, Modal, useApi } from './ui'
import { Nutrition } from './Nutrition'
import { SceneView } from './Scanner'

function dayOffset(date: string, delta: number) {
  const day = new Date(date + 'T12:00:00')
  day.setDate(day.getDate() + delta)
  return localDate(day)
}

function DiaryPhoto({
  id,
  onClose,
  onAdd,
}: {
  id: string
  onClose: () => void
  onAdd: (s: Scene) => void
}) {
  const photo = useApi<Scene>('/history/' + encodeURIComponent(id))
  return (
    <Modal title="Сохранённый снимок" className="scene-dialog" onClose={onClose}>
      {photo.error ? (
        <Alert>{photo.error}</Alert>
      ) : !photo.data ? (
        <Loading />
      ) : (
        <>
          <SceneView scene={photo.data} />
          {photo.data.detections.length === 0 && <p>На снимке фрукты не обнаружены.</p>}
          <div className="dialog-actions">
            <ExportLinks id={id} />
            {photo.data.detections.length > 0 && (
              <button className="secondary" onClick={() => onAdd(photo.data!)}>
                <Plus size={17} />
                Добавить порцию по снимку
              </button>
            )}
          </div>
        </>
      )}
    </Modal>
  )
}

export function Diary({
  date,
  setDate,
  refresh,
  goals,
  onAdd,
  onEdit,
  onSaved,
}: {
  date: string
  setDate: (s: string) => void
  refresh: number
  goals?: Goals
  onAdd: (scene?: Scene) => void
  onEdit: (entry: Entry) => void
  onSaved: () => void
}) {
  const meals = useApi<Entry[]>('/diary?date=' + encodeURIComponent(date), refresh)
  const photos = useApi<Scene[]>('/history?date=' + encodeURIComponent(date), refresh)
  const [failure, setFailure] = useState(''),
    [remove, setRemove] = useState<Entry | null>(null)
  const [deleting, setDeleting] = useState(false),
    [photoId, setPhotoId] = useState('')
  const entries = meals.data
  const linked = new Set(entries?.map((e) => e.scene_id))
  const photosOnly = photos.data?.filter((s) => !linked.has(s.id)) || []
  const totals = (entries || []).reduce(
    (sum, e) => ({
      kcal: sum.kcal + e.totals.kcal,
      protein: sum.protein + e.totals.protein,
      fat: sum.fat + e.totals.fat,
      carbs: sum.carbs + e.totals.carbs,
    }),
    { kcal: 0, protein: 0, fat: 0, carbs: 0 },
  )
  async function confirmDelete() {
    if (!remove || deleting) return
    setDeleting(true)
    setFailure('')
    try {
      await api('/diary/' + remove.id, { method: 'DELETE' })
      setRemove(null)
      onSaved()
    } catch (e) {
      setFailure(errorText(e))
      setRemove(null)
    } finally {
      setDeleting(false)
    }
  }
  return (
    <>
      <div className="page-heading">
        <h1>Дневник питания</h1>
        <button className="primary" onClick={() => onAdd()}>
          <Plus size={18} />
          Записать порцию
        </button>
      </div>
      <div className="diary-day">
        <h2>
          {date === today() ? 'Сегодня' : displayDate(date, { weekday: 'long' })}
          <span> · {displayDate(date)}</span>
        </h2>
        <div className="date-nav">
          <button
            className="icon-btn"
            aria-label="Предыдущий день"
            onClick={() => setDate(dayOffset(date, -1))}
          >
            <ChevronLeft size={17} />
          </button>
          <input
            aria-label="Дата дневника"
            type="date"
            value={date}
            onChange={(e) => {
              if (e.target.value) setDate(e.target.value)
            }}
          />
          <button
            className="icon-btn"
            aria-label="Следующий день"
            onClick={() => setDate(dayOffset(date, 1))}
          >
            <ChevronRight size={17} />
          </button>
        </div>
      </div>
      {failure && <Alert>{failure}</Alert>}
      {meals.error ? (
        <Alert>{meals.error}</Alert>
      ) : !entries ? (
        <Loading />
      ) : (
        <>
          <Nutrition totals={totals} goals={goals} />
          <section className="diary-records">
            <div className="section-head">
              <h2>Записи за день</h2>
            </div>
            {photos.error && <Alert>{photos.error}</Alert>}
            {!entries.length &&
              !photosOnly.length &&
              (photos.data ? (
                <Empty icon={BookOpen} title="За этот день записей пока нет">
                  Сохраните порцию из сканера или введите массу фруктов вручную.
                </Empty>
              ) : (
                !photos.error && <Loading />
              ))}
            <div className="entry-list">
              {entries.map((e) => {
                const included = classes.filter((c) => (e.grams[c] || 0) > 0)
                return (
                  <article className="entry" key={e.id}>
                    {e.scene_id ? (
                      <button
                        className="entry-photo"
                        aria-label="Открыть снимок порции"
                        onClick={() => setPhotoId(e.scene_id!)}
                      >
                        <img src={'/api/images/' + e.scene_id} alt="" />
                        <span>
                          <Photo size={13} />
                        </span>
                      </button>
                    ) : (
                      <img
                        alt=""
                        className="entry-photo"
                        src={'/photos/' + included[0] + '.webp'}
                      />
                    )}
                    <div className="entry-info">
                      <h3>{included.map((c) => fruitNames[c]).join(', ')}</h3>
                      <p>
                        {included
                          .map((c) => fruitNames[c] + ' ' + fmt(e.grams[c]!) + ' г')
                          .join(' · ')}
                      </p>
                      <small>{e.scene_id ? 'По снимку' : 'Введено вручную'}</small>
                    </div>
                    <div className="entry-energy">
                      <strong>{fmt(e.totals.kcal)} ккал</strong>
                      <small>
                        Б {fmt(e.totals.protein)} · Ж {fmt(e.totals.fat)} · У {fmt(e.totals.carbs)}{' '}
                        г
                      </small>
                    </div>
                    <div className="entry-actions">
                      <button
                        className="icon-btn"
                        onClick={() => onEdit(e)}
                        aria-label="Изменить порцию"
                      >
                        <Pencil size={16} />
                      </button>
                      <button
                        className="icon-btn"
                        onClick={() => setRemove(e)}
                        aria-label="Удалить порцию"
                      >
                        <Trash2 size={16} />
                      </button>
                    </div>
                  </article>
                )
              })}
              {photosOnly.map((s) => (
                <button key={s.id} className="saved-image-row" onClick={() => setPhotoId(s.id)}>
                  <img className="entry-photo" src={s.image_url} alt="" />
                  <span>
                    <strong>{s.filename}</strong>
                    <small>Сохранённый снимок · {s.detections.length} шт.</small>
                  </span>
                  <ChevronRight size={18} />
                </button>
              ))}
            </div>
          </section>
          <details className="diary-export">
            <summary>
              <ArrowDownToLine size={15} />
              Экспорт снимков
            </summary>
            <div>
              <p>Все сохранённые снимки за все даты с результатами распознавания.</p>
              <ExportLinks />
            </div>
          </details>
        </>
      )}
      {photoId && (
        <DiaryPhoto
          id={photoId}
          onClose={() => setPhotoId('')}
          onAdd={(s) => {
            setPhotoId('')
            onAdd(s)
          }}
        />
      )}
      {remove && (
        <Modal title="Удалить порцию?" onClose={() => setRemove(null)}>
          <p>Запись за {displayDate(remove.date)} будет удалена из дневника и статистики.</p>
          <div className="actions">
            <button className="secondary" onClick={() => setRemove(null)}>
              Отмена
            </button>
            <button className="danger-btn" disabled={deleting} onClick={confirmDelete}>
              Удалить
            </button>
          </div>
        </Modal>
      )}
    </>
  )
}
