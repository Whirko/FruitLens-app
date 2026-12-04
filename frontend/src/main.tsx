import React, { lazy, Suspense, useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { BookOpen, ChartNoAxesColumn, Grid2x2, Moon, ScanLine, Sun } from 'lucide-react'
import { type Entry, type Fruit, type Goals, type Scene, displayDate, today } from './api'
import { Diary } from './Diary'
import { Home } from './Home'
import { GoalDialog } from './Nutrition'
import { PortionForm } from './Portion'
import { Scanner } from './Scanner'
import { useScanner } from './PhotoUpload'
import { Alert, Loading, Modal, useApi } from './ui'
import './styles.css'

const Statistics = lazy(() => import('./Statistics'))
const pages = {
  home: { title: 'Главная', icon: Grid2x2 },
  scanner: { title: 'Сканер', icon: ScanLine },
  diary: { title: 'Дневник', icon: BookOpen },
  stats: { title: 'Статистика', icon: ChartNoAxesColumn },
}
type Page = keyof typeof pages
function readRoute(): Page {
  const hash = window.location.hash.slice(1)
  return Object.hasOwn(pages, hash) ? (hash as Page) : 'home'
}

function LinkedPortion({
  entry,
  fruits,
  catalogError,
  onSaved,
}: {
  entry: Entry
  fruits?: Fruit[]
  catalogError?: string
  onSaved: (date: string) => void
}) {
  const photo = useApi<Scene>('/history/' + encodeURIComponent(entry.scene_id!))
  if (photo.error) return <Alert>{photo.error}</Alert>
  if (!photo.data) return <Loading />
  return (
    <PortionForm
      entry={entry}
      scene={photo.data}
      defaultDate={entry.date}
      fruits={fruits}
      catalogError={catalogError}
      onSaved={onSaved}
    />
  )
}

function App() {
  const [page, setPage] = useState(readRoute)
  const [goalEditor, setGoalEditor] = useState(false),
    [portion, setPortion] = useState<{ scene?: Scene; entry?: Entry } | null>(null)
  const [dark, setDark] = useState(() => localStorage.getItem('fruitlens-theme') === 'dark')
  const [refresh, setRefresh] = useState(0),
    [date, setDate] = useState(today)
  const [notice, setNotice] = useState('')
  const main = useRef<HTMLElement>(null)
  const scanner = useScanner()
  const fruits = useApi<Fruit[]>('/fruits'),
    goals = useApi<Goals>('/goals', refresh)
  const update = () => setRefresh((v) => v + 1)
  useEffect(() => {
    function navigate() {
      setPage(readRoute())
      setGoalEditor(false)
      setPortion(null)
      window.scrollTo(0, 0)
      main.current?.focus({ preventScroll: true })
    }
    window.addEventListener('hashchange', navigate)
    return () => window.removeEventListener('hashchange', navigate)
  }, [])
  useEffect(() => {
    document.documentElement.dataset.theme = dark ? 'dark' : 'light'
    localStorage.setItem('fruitlens-theme', dark ? 'dark' : 'light')
  }, [dark])
  useEffect(() => {
    document.title = pages[page].title + ' · FruitLens'
  }, [page])
  useEffect(() => {
    if (!notice) return
    const handle = window.setTimeout(() => setNotice(''), 3500)
    return () => window.clearTimeout(handle)
  }, [notice])
  function mealSaved(day: string) {
    setDate(day)
    update()
    setPortion(null)
    setNotice('Порция сохранена в дневнике')
    if (page === 'scanner') scanner.setState({ phase: 'idle' })
    window.location.hash = 'diary'
  }
  const nav = (
    <nav aria-label="Разделы">
      {(Object.keys(pages) as Page[]).map((key) => {
        const Icon = pages[key].icon
        return (
          <a key={key} href={'#' + key} aria-current={page === key ? 'page' : undefined}>
            <Icon size={17} />
            <span>{pages[key].title}</span>
          </a>
        )
      })}
    </nav>
  )
  return (
    <div className="app">
      <a
        className="skip"
        href="#main"
        onClick={(e) => {
          e.preventDefault()
          main.current?.focus()
        }}
      >
        К содержанию
      </a>
      <header className="masthead">
        <div className="header-inner">
          <a className="brand" href="#home" aria-label="FruitLens, главная">
            <img alt="" src="/fruitlens.svg" />
            <span>FruitLens</span>
          </a>
          {nav}
          <div className="header-tools">
            <time dateTime={today()}>
              {displayDate(today(), { day: 'numeric', month: 'long' })}
            </time>
            <button
              className="icon-btn theme-btn"
              onClick={() => setDark(!dark)}
              aria-label={dark ? 'Включить светлую тему' : 'Включить тёмную тему'}
            >
              {dark ? <Sun size={18} /> : <Moon size={18} />}
            </button>
          </div>
        </div>
      </header>
      {scanner.inputs}
      <main id="main" ref={main} tabIndex={-1} className={'main-content page-' + page}>
        {goals.error && <Alert>{goals.error}</Alert>}
        {page === 'home' && (
          <Home
            fruits={fruits.data}
            catalogError={fruits.error}
            goals={goals.data}
            refresh={refresh}
            onGoals={() => setGoalEditor(true)}
            photos={scanner}
          />
        )}
        {page === 'scanner' && (
          <Scanner
            scanner={scanner}
            fruits={fruits.data}
            catalogError={fruits.error}
            onMealSaved={mealSaved}
            onSaved={update}
          />
        )}
        {page === 'diary' && (
          <Diary
            date={date}
            setDate={setDate}
            refresh={refresh}
            goals={goals.data}
            onAdd={(scene) => setPortion({ scene })}
            onEdit={(entry) => setPortion({ entry })}
            onSaved={update}
          />
        )}
        {page === 'stats' && (
          <Suspense fallback={<Loading />}>
            <Statistics refresh={refresh} goals={goals.data} onGoals={() => setGoalEditor(true)} />
          </Suspense>
        )}
      </main>
      <div className="mobile-tabs">{nav}</div>
      {notice && (
        <div className="toast" role="status">
          {notice}
        </div>
      )}
      {goalEditor && goals.data && (
        <GoalDialog goals={goals.data} onClose={() => setGoalEditor(false)} onSaved={update} />
      )}
      {portion && (
        <Modal
          title={
            portion.entry
              ? 'Изменить порцию'
              : portion.scene
                ? 'Порция по снимку'
                : 'Записать порцию'
          }
          onClose={() => setPortion(null)}
        >
          {portion.entry?.scene_id ? (
            <LinkedPortion
              entry={portion.entry}
              fruits={fruits.data}
              catalogError={fruits.error}
              onSaved={mealSaved}
            />
          ) : (
            <PortionForm
              scene={portion.scene}
              entry={portion.entry}
              defaultDate={date}
              fruits={fruits.data}
              catalogError={fruits.error}
              onSaved={mealSaved}
            />
          )}
        </Modal>
      )}
    </div>
  )
}
createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
)
