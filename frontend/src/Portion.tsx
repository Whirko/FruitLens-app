import { useState, type FormEvent } from 'react'
import { ArrowDownToLine, Check, Scale } from 'lucide-react'
import {
  api,
  classes,
  errorText,
  fmt,
  fruitNames,
  jsonBody,
  nutrientNames,
  type ClassName,
  type Entry,
  type Fruit,
  type Scene,
} from './api'
import { NutrientDetails } from './Nutrition'
import { Alert, Loading } from './ui'

type PortionProps = {
  fruits?: Fruit[]
  catalogError?: string
  defaultDate: string
  scene?: Scene
  entry?: Entry
  onSaved: (date: string) => void
}

export function PortionForm(props: PortionProps) {
  if (props.catalogError) return <Alert>Расчёт недоступен. {props.catalogError}</Alert>
  if (!props.fruits) return <Loading />
  if (
    !classes.every((c) => props.fruits!.some((f) => f.class_name === c && f.typical_edible_g > 0))
  )
    return <Alert>В справочнике отсутствуют данные для расчёта порции.</Alert>
  const { scene, entry } = props
  // Older diary entries can contain a manually added fruit absent from the source photo.
  const allowed = props.fruits.filter(
    (f) => !scene || scene.counts[f.class_name] > 0 || (entry?.grams[f.class_name] || 0) > 0,
  )
  return allowed.length ? <PortionEditor {...props} fruits={allowed} /> : null
}

function PortionEditor({
  fruits,
  defaultDate,
  scene,
  entry,
  onSaved,
}: PortionProps & { fruits: Fruit[] }) {
  const [date, setDate] = useState(entry?.date || defaultDate)
  const [grams, setGrams] = useState<Record<string, string>>(() =>
    Object.fromEntries(fruits.map((f) => [f.class_name, String(entry?.grams[f.class_name] ?? '')])),
  )
  const [busy, setBusy] = useState(false),
    [error, setError] = useState('')
  const amounts: Partial<Record<ClassName, number>> = {}
  const errors: Partial<Record<ClassName, string>> = {}
  const totals: Record<string, number> = {}
  let totalMass = 0
  for (const fruit of fruits) {
    const name = fruit.class_name
    const raw = grams[name].trim()
    const value = Number(raw.replace(',', '.'))
    // Allow large photographed groups and valid legacy entries to be reopened.
    const suggestedMass = fruit.typical_edible_g * (scene?.counts[name] || 0)
    const limit = Math.min(1_000_000, Math.max(10000, 2 * suggestedMass, entry?.grams[name] || 0))
    const previousValue = entry?.grams[name]
    if (
      raw &&
      raw !== String(previousValue ?? '') &&
      (!/^(?:\d+(?:[.,]\d{1,2})?|[.,]\d{1,2})$/.test(raw) ||
        !Number.isFinite(value) ||
        value > limit)
    ) {
      errors[name] = 'Введите от 0 до ' + fmt(limit) + ' г, до двух знаков после запятой.'
    } else {
      if (value > 0) amounts[name] = value
      totalMass += value
      for (const [k, n] of Object.entries(fruit.per100))
        totals[k] = (totals[k] || 0) + (value * n) / 100
    }
  }
  const valid = Object.keys(errors).length === 0 && totalMass > 0
  async function save(e: FormEvent) {
    e.preventDefault()
    if (busy || !valid || !date) return
    setBusy(true)
    setError('')
    try {
      if (entry) {
        await api('/diary/' + entry.id, jsonBody({ date, grams: amounts }, 'PUT'))
      } else {
        const link = scene?.saved
          ? { scene_id: scene.id }
          : scene
            ? { save_scene: { scan_id: scene.id, date } }
            : {}
        await api('/diary', jsonBody({ date, grams: amounts, ...link }))
      }
      onSaved(date)
    } catch (e) {
      setError(errorText(e))
    } finally {
      setBusy(false)
    }
  }
  return (
    <form className="portion-form" onSubmit={save}>
      <p className={scene && !entry ? 'mass-note' : 'muted'}>
        {scene && !entry && <Scale size={19} />}
        <span>
          {entry ? (
            'Измените массу съедобной части или дату записи.'
          ) : scene ? (
            <>
              <strong>Масса приблизительная.</strong> Введите фактическую массу съедобной части с весов.
            </>
          ) : (
            'Введите массу съедобной части тех фруктов, которые вы съели.'
          )}
        </span>
      </p>
      <div className="mass-list">
        {fruits.map((f) => {
          const c = f.class_name
          return (
            <div key={c} className="mass-row">
              <img alt="" src={'/photos/' + c + '.webp'} />
              <label htmlFor={'grams-' + c}>
                <strong>{fruitNames[c]}</strong>
                <small>
                  {scene && !entry && scene.counts[c] > 0
                    ? 'Оценка ≈ ' + fmt(scene.counts[c] * f.typical_edible_g) + ' г'
                    : fmt(f.per100.kcal) + ' ккал / 100 г'}
                </small>
                {fruits.length > 1 && (amounts[c] || 0) > 0 && (
                  <small className="ingredient-energy" aria-label={'Энергия: ' + f.name}>
                    {' '}
                    · {fmt(((amounts[c] || 0) * f.per100.kcal) / 100)} ккал
                  </small>
                )}
              </label>
              <div className="mass-field">
                <input
                  id={'grams-' + c}
                  type="text"
                  inputMode="decimal"
                  autoComplete="off"
                  maxLength={24}
                  aria-label={f.name + ', масса в граммах'}
                  aria-invalid={Boolean(errors[c])}
                  aria-describedby={errors[c] ? 'error-' + c : undefined}
                  placeholder="—"
                  value={grams[c]}
                  onChange={(e) => setGrams({ ...grams, [c]: e.target.value })}
                />
                <span aria-hidden="true">г</span>
              </div>
              {errors[c] && (
                <small id={'error-' + c} className="field-error" role="alert">
                  {errors[c]}
                </small>
              )}
            </div>
          )
        })}
      </div>
      <div className="portion-result">
        <div className="calorie-line">
          <div>
            <h3>Состав порции</h3>
            <small>{valid ? fmt(totalMass) + ' г съедобной части' : 'Укажите массу порции'}</small>
          </div>
          <output aria-label="Общая калорийность" aria-live="polite">
            {valid ? fmt(totals.kcal) + ' ккал' : '—'}
          </output>
        </div>
        <dl className="macro-trio">
          {(['protein', 'fat', 'carbs'] as const).map((k) => (
            <div key={k}>
              <dt>{nutrientNames[k]}</dt>
              <dd>{valid ? fmt(totals[k]) + ' г' : '—'}</dd>
            </div>
          ))}
        </dl>
        {valid && <NutrientDetails values={totals} units={fruits[0].units} />}
      </div>
      <div className="portion-save">
        <label>
          Дата порции
          <input required type="date" value={date} onChange={(e) => setDate(e.target.value)} />
        </label>
        <button className="primary" disabled={!valid || !date || busy}>
          {entry ? <Check size={18} /> : <ArrowDownToLine size={17} />}
          {busy ? 'Сохраняем…' : entry ? 'Сохранить изменения' : 'Сохранить порцию'}
        </button>
      </div>
      {error && <Alert>{error}</Alert>}
    </form>
  )
}
