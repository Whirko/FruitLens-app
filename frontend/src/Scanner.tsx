import { useRef, useState, type CSSProperties } from 'react'
import {
  Aperture,
  ArrowDown,
  Bookmark,
  Camera,
  Check,
  Focus,
  ImagePlus,
  LoaderCircle,
  RotateCcw,
  ScanLine,
} from 'lucide-react'
import { api, classes, errorText, fmt, fruitNames, jsonBody, type Fruit, type Scene } from './api'
import { UploadButtons, type useScanner } from './PhotoUpload'
import { PortionForm } from './Portion'
import { Alert, ExportLinks } from './ui'

export function SceneView({ scene }: { scene: Scene }) {
  const [boxes, setBoxes] = useState(true),
    [selected, setSelected] = useState<number | null>(null)
  const list = useRef<HTMLUListElement>(null)
  function select(index: number) {
    setBoxes(true)
    setSelected(selected === index ? null : index)
    const container = list.current
    const row = container?.children[index] as HTMLElement | undefined
    if (container && row && container.scrollHeight > container.clientHeight) {
      if (row.offsetTop < container.scrollTop) container.scrollTop = row.offsetTop
      if (row.offsetTop + row.offsetHeight > container.scrollTop + container.clientHeight)
        container.scrollTop = row.offsetTop + row.offsetHeight - container.clientHeight
    }
  }
  return (
    <div className="scene-view">
      <div className="photo-tools">
        <h3 title={scene.filename}>{scene.filename}</h3>
        {scene.detections.length > 0 && (
          <div className="segmented" aria-label="Отображение снимка">
            <button aria-pressed={boxes} onClick={() => setBoxes(true)}>
              С рамками
            </button>
            <button
              aria-pressed={!boxes}
              onClick={() => {
                setBoxes(false)
                setSelected(null)
              }}
            >
              Оригинал
            </button>
          </div>
        )}
      </div>
      <div className="preview-stage">
        <div
          className="overlay-photo"
          style={
            {
              '--ratio': scene.width / scene.height,
              aspectRatio: scene.width + '/' + scene.height,
            } as CSSProperties
          }
        >
          <img src={scene.image_url} alt={'Снимок ' + scene.filename} />
          {boxes &&
            scene.detections.map((d, i) => {
              const [x1, y1, x2, y2] = d.bbox
              return (
                <button
                  key={i}
                  tabIndex={-1}
                  aria-label={'Рамка ' + (i + 1) + ', ' + fruitNames[d.class_name]}
                  className={'box box-' + d.class_name}
                  data-active={selected === null ? undefined : selected === i}
                  onClick={() => select(i)}
                  style={{
                    left: (x1 / scene.width) * 100 + '%',
                    top: (y1 / scene.height) * 100 + '%',
                    width: ((x2 - x1) / scene.width) * 100 + '%',
                    height: ((y2 - y1) / scene.height) * 100 + '%',
                  }}
                >
                  <span>{i + 1}</span>
                </button>
              )
            })}
        </div>
      </div>
      {scene.detections.length > 0 && (
        <div className="scene-objects">
          <div className="objects-head">
            <div>
              <h3>
                На снимке <span>· {scene.detections.length} шт.</span>
              </h3>
              {scene.detections.length > 1 && (
                <small>
                  {classes
                    .filter((c) => scene.counts[c] > 0)
                    .map((c) => fruitNames[c] + ' × ' + scene.counts[c])
                    .join(' · ')}
                </small>
              )}
            </div>
            <span>Уверенность</span>
          </div>
          <ul className="object-list" ref={list}>
            {scene.detections.map((d, i) => (
              <li key={i}>
                <button
                  className={'object-row ink-' + d.class_name}
                  aria-label={'Выделить объект ' + (i + 1) + ', ' + fruitNames[d.class_name]}
                  aria-pressed={selected === i}
                  onClick={() => select(i)}
                >
                  <span className="object-number">{i + 1}</span>
                  <strong>{fruitNames[d.class_name]}</strong>
                  <span className="confidence">
                    <i aria-hidden="true">
                      <b style={{ width: d.confidence * 100 + '%' }} />
                    </i>
                    {fmt(Number((d.confidence * 100).toFixed(1)))}%
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}

function ScanResult({
  scene,
  fruits,
  catalogError,
  onMealSaved,
  onSceneSaved,
  onReset,
}: {
  scene: Scene
  fruits?: Fruit[]
  catalogError?: string
  onMealSaved: (day: string) => void
  onSceneSaved: (scene: Scene) => void
  onReset: () => void
}) {
  const [saving, setSaving] = useState(false),
    [error, setError] = useState('')
  const [photoDate, setPhotoDate] = useState(scene.date)
  const portionTitle = useRef<HTMLHeadingElement>(null)
  async function saveScene() {
    if (saving || scene.saved) return
    setSaving(true)
    setError('')
    try {
      onSceneSaved(await api<Scene>('/history', jsonBody({ scan_id: scene.id, date: photoDate })))
    } catch (e) {
      setError(errorText(e))
    } finally {
      setSaving(false)
    }
  }
  return (
    <>
      <div className="page-heading result-heading">
        <h1>Результат сканирования</h1>
        <div className="actions">
          {scene.detections.length > 0 && (
            <button
              className="text-button jump-portion"
              onClick={() => portionTitle.current?.focus()}
            >
              <ArrowDown size={16} />К порции
            </button>
          )}
          <button className="secondary" disabled={saving} onClick={onReset}>
            <RotateCcw size={17} />
            Новый снимок
          </button>
        </div>
      </div>
      <div className="scan-results">
        <section className="scan-image-col" aria-label="Фотография и найденные объекты">
          <SceneView scene={scene} />
          <div className="scene-save">
            {scene.saved ? (
              <>
                <span className="success">
                  <Check size={16} />
                  Снимок сохранён
                </span>
                <ExportLinks id={scene.id} />
              </>
            ) : (
              <details className="save-photo-details">
                <summary>
                  <Bookmark size={16} />
                  Сохранить только снимок
                </summary>
                <form
                  onSubmit={(e) => {
                    e.preventDefault()
                    void saveScene()
                  }}
                >
                  <label>
                    Дата снимка
                    <input
                      required
                      type="date"
                      value={photoDate}
                      onChange={(e) => setPhotoDate(e.target.value)}
                    />
                  </label>
                  <button className="secondary" disabled={saving || !photoDate}>
                    {saving ? 'Сохраняем…' : 'Сохранить снимок'}
                  </button>
                </form>
              </details>
            )}
          </div>
          {error && <Alert>{error}</Alert>}
        </section>
        {scene.detections.length > 0 ? (
          <section className="portion-panel">
            <h2 ref={portionTitle} tabIndex={-1}>
              Ваша порция
            </h2>
            <PortionForm
              key={scene.id}
              scene={scene}
              fruits={fruits}
              catalogError={catalogError}
              defaultDate={scene.date}
              onSaved={onMealSaved}
            />
          </section>
        ) : (
          <section role="status" className="no-results">
            <ScanLine size={30} />
            <h2>Фрукты не найдены</h2>
            <p>Попробуйте снять фрукты целиком при хорошем освещении.</p>
            <button className="primary" onClick={onReset}>
              <Camera size={18} />
              Попробовать ещё раз
            </button>
          </section>
        )}
      </div>
    </>
  )
}

export function Scanner({
  scanner,
  fruits,
  catalogError,
  onMealSaved,
  onSaved,
}: {
  scanner: ReturnType<typeof useScanner>
  fruits?: Fruit[]
  catalogError?: string
  onMealSaved: (day: string) => void
  onSaved: () => void
}) {
  const [drag, setDrag] = useState(false)
  const { state, setState } = scanner
  if (state.phase === 'result')
    return (
      <ScanResult
        key={state.scene.id}
        scene={state.scene}
        fruits={fruits}
        catalogError={catalogError}
        onMealSaved={onMealSaved}
        onSceneSaved={(scene) => {
          setState((current) =>
            current.phase === 'result' && current.scene.id === scene.id
              ? { phase: 'result', scene }
              : current,
          )
          onSaved()
        }}
        onReset={() => {
          setState({ phase: 'idle' })
          window.scrollTo(0, 0)
        }}
      />
    )
  return (
    <>
      <div className="page-heading">
        <h1>Сканер</h1>
      </div>
      {state.phase === 'error' && <Alert>{state.message}</Alert>}
      <div className="scan-workspace">
        <section
          className={'upload-panel' + (drag ? ' drag' : '')}
          aria-busy={scanner.busy}
          onDragOver={(e) => {
            e.preventDefault()
            setDrag(true)
          }}
          onDragLeave={() => setDrag(false)}
          onDrop={(e) => {
            e.preventDefault()
            setDrag(false)
            scanner.scan(e.dataTransfer.files[0])
          }}
        >
          {state.phase === 'scanning' ? (
            <div className="analyzing" role="status">
              <img
                alt={'Исходный снимок ' + state.name}
                src={state.url}
                onError={(e) => {
                  e.currentTarget.hidden = true
                }}
              />
              <div>
                <LoaderCircle size={25} className="spin" />
                <h2>Распознаём фрукты…</h2>
              </div>
            </div>
          ) : (
            <div className="drop-area">
              <span className="upload-symbol">
                <ImagePlus size={35} strokeWidth={1.4} />
              </span>
              <h2>{drag ? 'Отпустите фотографию' : 'Добавьте снимок'}</h2>
              <p>Перетащите фото сюда или выберите его на устройстве.</p>
              <UploadButtons actions={scanner} />
              <small>JPEG или PNG · до 16 МиБ и 25 Мп</small>
            </div>
          )}
        </section>
        <aside className="photo-tips">
          <img src="/photos/how-to.webp" alt="Целые фрукты лежат по отдельности на светлом фоне" />
          <div>
            <h2>Как снять</h2>
            <p>
              <Focus size={19} />
              Оставьте в кадре каждый плод целиком.
            </p>
            <p>
              <Aperture size={19} />
              Выберите ровный свет и простой фон.
            </p>
          </div>
        </aside>
      </div>
    </>
  )
}
