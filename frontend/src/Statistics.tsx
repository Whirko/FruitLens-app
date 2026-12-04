import { useState } from 'react'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Printer, Target } from 'lucide-react'
import {
  displayDate,
  fmt,
  macros,
  nutrientNames,
  today,
  type Goals,
  type Macro,
  type Stats,
} from './api'
import { Alert, Loading, useApi } from './ui'
import { Nutrition } from './Nutrition'

export default function Statistics({
  refresh,
  goals,
  onGoals,
}: {
  refresh: number
  goals?: Goals
  onGoals: () => void
}) {
  const [days, setDays] = useState(7),
    [end, setEnd] = useState(today),
    [metric, setMetric] = useState<Macro>('kcal')
  const { data, error } = useApi<Stats>('/stats?end=' + end + '&days=' + days, refresh)
  const unit = metric === 'kcal' ? 'ккал' : 'г'
  return (
    <>
      <div className="page-heading">
        <h1>Статистика</h1>
        <button className="secondary" disabled={!data} onClick={() => window.print()}>
          <Printer size={17} />
          Печать / PDF
        </button>
      </div>
      <div className="toolbar">
        <div className="segmented">
          {[
            [1, 'День'],
            [7, 'Неделя'],
          ].map(([n, name]) => (
            <button key={n} aria-pressed={days === n} onClick={() => setDays(Number(n))}>
              {name}
            </button>
          ))}
        </div>
        <label>
          {days === 1 ? 'Дата' : 'Неделя по'}
          <input type="date" value={end} onChange={(e) => setEnd(e.target.value || today())} />
        </label>
        <button className="secondary" disabled={!goals} onClick={onGoals}>
          <Target size={17} />
          Цели дня
        </button>
      </div>
      {error ? (
        <Alert>{error}</Alert>
      ) : !data ? (
        <Loading />
      ) : (
        <>
          <section className="print-report" aria-label="Отчёт для печати">
            <h1>FruitLens · Питание за период</h1>
            <p>
              {data.days[0]?.date} — {end}
            </p>
            <table>
              <thead>
                <tr>
                  <th>Дата</th>
                  {macros.map((m) => (
                    <th key={m}>
                      {nutrientNames[m]}, {m === 'kcal' ? 'ккал' : 'г'}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {data.days.map((d) => (
                  <tr key={d.date}>
                    <td>{d.date}</td>
                    {macros.map((m) => (
                      <td key={m}>{fmt(d[m])}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr>
                  <th>Всего</th>
                  {macros.map((m) => (
                    <td key={m}>{fmt(data.totals[m])}</td>
                  ))}
                </tr>
              </tfoot>
            </table>
            <p>
              Пищевая ценность рассчитана по введённой массе съедобной части и справочнику USDA
              FoodData Central на 100 г.
            </p>
          </section>
          <Nutrition totals={data.totals} goals={days === 1 ? goals : undefined} />
          <section className="panel chart">
            <div className="heading-row wrap">
              <div>
                <p className="section-meta">
                  {displayDate(data.days[0]?.date || end)}
                  {days > 1 ? ' – ' + displayDate(end) : ''}
                </p>
                <h2>Питание по дням</h2>
              </div>
              <select
                aria-label="Показатель графика"
                value={metric}
                onChange={(e) => setMetric(e.target.value as Macro)}
              >
                {macros.map((m) => (
                  <option key={m} value={m}>
                    {nutrientNames[m]}
                  </option>
                ))}
              </select>
            </div>
            {data.days.some((day) => day.kcal > 0) ? (
              <ResponsiveContainer width="100%" height={240}>
                <BarChart data={data.days} margin={{ top: 15, right: 10, bottom: 3, left: 0 }}>
                  <CartesianGrid vertical={false} stroke="var(--line)" strokeDasharray="3 4" />
                  <XAxis
                    dataKey="date"
                    tickFormatter={(d) => displayDate(d, { day: '2-digit', month: '2-digit' })}
                    tick={{ fontSize: 12, fill: 'var(--muted)' }}
                    tickLine={false}
                    axisLine={false}
                  />
                  <YAxis
                    width={48}
                    tick={{ fontSize: 12, fill: 'var(--muted)' }}
                    tickLine={false}
                    axisLine={false}
                    domain={[0, 'auto']}
                  />
                  <Tooltip
                    cursor={{ fill: 'var(--subtle)' }}
                    labelFormatter={(d) => displayDate(String(d))}
                    formatter={(v) => [fmt(Number(v)) + ' ' + unit, nutrientNames[metric]]}
                    contentStyle={{
                      background: 'var(--panel)',
                      borderColor: 'var(--line)',
                      borderRadius: 8,
                    }}
                  />
                  <Bar
                    dataKey={metric}
                    fill="var(--accent)"
                    radius={[5, 5, 0, 0]}
                    maxBarSize={50}
                    isAnimationActive={false}
                  />
                </BarChart>
              </ResponsiveContainer>
            ) : (
              <div className="chart-empty">
                <h3>За этот период записей пока нет</h3>
                <p>График появится после первой сохранённой порции.</p>
                <a className="text-button" href="#diary">
                  Открыть дневник
                </a>
              </div>
            )}
            <details>
              <summary>Числа по дням</summary>
              <ul className="objects">
                {data.days.map((d) => (
                  <li key={d.date}>
                    {displayDate(d.date)}
                    <strong>
                      {fmt(d[metric])} {unit}
                    </strong>
                  </li>
                ))}
              </ul>
            </details>
          </section>
        </>
      )}
    </>
  )
}
