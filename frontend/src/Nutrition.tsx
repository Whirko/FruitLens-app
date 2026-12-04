import { useState, type FormEvent } from 'react'
import { Check } from 'lucide-react'
import {
  api,
  errorText,
  fmt,
  jsonBody,
  macros,
  nutrientNames,
  today,
  unitNames,
  type Fruit,
  type Goals,
  type Stats,
} from './api'
import { Alert, Modal, useApi } from './ui'

export function Nutrition({ totals, goals }: { totals: Goals; goals?: Goals }) {
  return (
    <dl className="nutrition-grid">
      {macros.map((key) => {
        const unit = key === 'kcal' ? 'ккал' : 'г'
        const goal = goals?.[key] || 0
        return (
          <div className={'metric metric-' + key} key={key}>
            <dt>
              <i aria-hidden="true" />
              {nutrientNames[key]}
            </dt>
            <dd className="amount">
              {fmt(totals[key])}
              <small>{unit}</small>
            </dd>
            {goal > 0 && (
              <>
                <div className="rail" aria-hidden="true">
                  <i style={{ width: Math.min(100, (totals[key] / goal) * 100) + '%' }} />
                </div>
                <small>
                  Цель {fmt(goal)} {unit}
                </small>
              </>
            )}
          </div>
        )
      })}
    </dl>
  )
}

export function NutrientDetails({
  values,
  units,
}: {
  values: Record<string, number>
  units: Fruit['units']
}) {
  return (
    <details className="nutrient-details">
      <summary>Клетчатка, сахара, витамины и минералы</summary>
      <dl className="nutrient-list">
        {Object.keys(values)
          .filter((k) => !(macros as readonly string[]).includes(k))
          .map((k) => (
            <div key={k}>
              <dt>{nutrientNames[k] || k}</dt>
              <dd>
                {values[k] > 0 && values[k] < 0.001
                  ? '< 0,001'
                  : values[k].toLocaleString('ru-RU', { maximumFractionDigits: 3 })}{' '}
                {unitNames[units[k]]}
              </dd>
            </div>
          ))}
      </dl>
    </details>
  )
}

export function GoalDialog({
  goals,
  onClose,
  onSaved,
}: {
  goals: Goals
  onClose: () => void
  onSaved: () => void
}) {
  const hasGoals = macros.some((k) => goals[k] > 0)
  const week = useApi<Stats>('/stats?days=7&end=' + today())
  const activeDays = week.data?.days.filter((day) => day.kcal > 0) || []
  const [values, setValues] = useState<Partial<Record<keyof Goals, string>>>({})
  const [error, setError] = useState(''),
    [pending, setPending] = useState(false)
  const suggested = !hasGoals && activeDays.length > 0
  function inputValue(k: keyof Goals) {
    if (values[k] !== undefined) return values[k]!
    if (suggested)
      return String(
        Number((activeDays.reduce((sum, d) => sum + d[k], 0) / activeDays.length).toFixed(1)),
      )
    return goals[k] ? String(goals[k]) : ''
  }
  async function submit(e: FormEvent) {
    e.preventDefault()
    if (pending) return
    const next = Object.fromEntries(macros.map((k) => [k, Number(inputValue(k))]))
    setPending(true)
    setError('')
    try {
      await api('/goals', jsonBody(next, 'PUT'))
      onSaved()
      onClose()
    } catch (e) {
      setError(errorText(e))
    } finally {
      setPending(false)
    }
  }
  return (
    <Modal title="Дневные цели" onClose={onClose}>
      <p className="muted">
        {suggested ? 'За основу взято среднее по дням с записями за последнюю неделю. ' : ''}Укажите
        свои цели. Пустое поле или ноль отключает цель.
      </p>
      <form onSubmit={submit}>
        <div className="form-grid">
          {macros.map((k) => (
            <label key={k}>
              {nutrientNames[k]}, {k === 'kcal' ? 'ккал' : 'г'}
              <input
                type="number"
                step="any"
                min="0"
                max={Math.max(
                  goals[k],
                  k === 'kcal' ? 10000 : 2000,
                  ...activeDays.map((day) => day[k]),
                )}
                inputMode="decimal"
                value={inputValue(k)}
                onChange={(e) => setValues({ ...values, [k]: e.target.value })}
              />
            </label>
          ))}
        </div>
        {error && <Alert>{error}</Alert>}
        <button disabled={pending} className="primary">
          <Check size={17} />
          Сохранить цели
        </button>
      </form>
    </Modal>
  )
}
