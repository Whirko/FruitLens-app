import { useState } from 'react'
import { ArrowDownToLine, ArrowRight, ArrowUpRight, ChevronRight, Target } from 'lucide-react'
import { fmt, nutrientNames, today, type Fruit, type Goals, type Stats } from './api'
import { Alert, Loading, Modal, useApi } from './ui'
import { Nutrition, NutrientDetails } from './Nutrition'

import { UploadButtons, type PhotoActions } from './PhotoUpload'

export function Home({
  fruits,
  catalogError,
  goals,
  refresh,
  onGoals,
  photos,
}: {
  fruits?: Fruit[]
  catalogError?: string
  goals?: Goals
  refresh: number
  onGoals: () => void
  photos: PhotoActions
}) {
  const [selected, setSelected] = useState<Fruit | null>(null)
  const [drag, setDrag] = useState(false)
  const { data, error } = useApi<Stats>('/stats?days=1&end=' + today(), refresh)
  return (
    <>
      <section
        className={'hero' + (drag ? ' drag' : '')}
        onDragOver={(e) => {
          e.preventDefault()
          setDrag(true)
        }}
        onDragLeave={(e) => {
          if (!(e.relatedTarget instanceof Node) || !e.currentTarget.contains(e.relatedTarget))
            setDrag(false)
        }}
        onDrop={(e) => {
          e.preventDefault()
          setDrag(false)
          photos.scan(e.dataTransfer.files[0])
        }}
      >
        <div className="hero-copy">
          <h1>
            Сканер <em>фруктов</em>
          </h1>
          <p>Сфотографируйте фрукты, уточните массу и запишите порцию в дневник питания.</p>
          <UploadButtons actions={photos} />
          <small>
            <ArrowDownToLine size={14} />
            {drag ? 'Отпустите фото здесь' : 'JPEG или PNG · до 16 МиБ'}
          </small>
        </div>
        <div className="hero-image">
          <img src="/photos/orchard.webp" alt="" fetchPriority="high" />
        </div>
      </section>
      <section className="home-section catalog" aria-labelledby="catalog-title">
        <div className="section-head">
          <h2 id="catalog-title">Справочник фруктов</h2>
          <span className="section-hint">На 100 г съедобной части</span>
        </div>
        {catalogError ? (
          <Alert>{catalogError}</Alert>
        ) : !fruits ? (
          <Loading />
        ) : (
          <div className="fruit-strip">
            {fruits.map((fruit) => (
              <button
                key={fruit.class_name}
                className="fruit-tile"
                onClick={() => setSelected(fruit)}
                aria-label={'Открыть карточку: ' + fruit.name}
              >
                <span className="tile-photo">
                  <img src={'/photos/' + fruit.class_name + '.webp'} alt="" />
                </span>
                <span className="tile-caption">
                  <span>
                    <strong>{fruit.name}</strong>
                    <small>{fmt(fruit.per100.kcal)} ккал</small>
                  </span>
                  <ArrowUpRight size={19} />
                </span>
              </button>
            ))}
          </div>
        )}
      </section>
      <section className="home-section day-summary">
        <div className="section-head">
          <h2>Сегодня в дневнике</h2>
          <a className="text-button" href="#diary">
            Открыть дневник <ArrowRight size={16} />
          </a>
        </div>
        {error ? (
          <Alert>{error}</Alert>
        ) : !data ? (
          <Loading />
        ) : (
          <Nutrition totals={data.totals} goals={goals} />
        )}
        <button className="text-button goal-link" disabled={!goals} onClick={onGoals}>
          <Target size={16} />
          Цели дня <ChevronRight size={15} />
        </button>
      </section>
      {selected && (
        <Modal title={selected.name} onClose={() => setSelected(null)} className="fruit-dialog">
          <div className="fruit-profile">
            <img src={'/photos/' + selected.class_name + '.webp'} alt={selected.name} />
            <div>
              <p>На 100 г съедобной части</p>
              <strong>
                {fmt(selected.per100.kcal)} <small>ккал</small>
              </strong>
              <p>
                Один плод среднего размера — около {selected.typical_edible_g} г съедобной части.
              </p>
            </div>
          </div>
          <dl className="macro-trio">
            {(['protein', 'fat', 'carbs'] as const).map((m) => (
              <div key={m}>
                <dt>{nutrientNames[m]}</dt>
                <dd>{fmt(selected.per100[m])} г</dd>
              </div>
            ))}
          </dl>
          <NutrientDetails values={selected.per100} units={selected.units} />
          <a
            className="text-button source-link"
            href={selected.source_url}
            target="_blank"
            rel="noreferrer"
          >
            Источник · USDA FDC {selected.fdc_id}
            <ArrowUpRight size={15} />
          </a>
        </Modal>
      )}
    </>
  )
}
