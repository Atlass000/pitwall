import '@fontsource-variable/archivo/wdth.css'
import './style.css'
import { StrictMode, useCallback, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { useApi, State } from './ui'
import { RaceView, type RaceItem, type Sel } from './race'
import { StrategyView, TyresView } from './strategy'
import { DriversView, TelemetryView, ChampionshipView } from './drivers'
import { HistoryView, ForecastsView } from './history'
import { SimulatorView } from './sim'
import { CircuitView } from './circuit'
import { WingView } from './wing'
import { StatisticsView, ResearchView } from './science'
import { EngineeringView, ModelsView, DataView } from './lab'

const VIEWS = { race: 'Race replay', circuit: 'Circuit in 3D', strategy: 'Strategy', simulator: 'What if', championship: 'Championship', history: 'History since 1950', drivers: 'Drivers and teams', tyres: 'Tyres and pit stops', telemetry: 'Telemetry', engineering: 'Lap simulation', wing: 'Wing and airflow', models: 'Live win forecast', forecasts: 'Before the start', statistics: 'Statistics', research: 'Research', data: 'Data' } as const
const AREAS: [string, View[]][] = [['Race', ['race', 'circuit', 'strategy', 'simulator']], ['Season', ['championship', 'history']], ['Drivers and tyres', ['drivers', 'tyres', 'telemetry']], ['Engineering', ['engineering', 'wing']], ['Evidence', ['models', 'forecasts', 'statistics', 'research', 'data']]]
type View = keyof typeof VIEWS
const read = (): { view: View; sel: Sel } => {
  const [v, s, r, l, c] = location.hash.slice(1).split('/')
  return { view: v in VIEWS ? (v as View) : 'race', sel: { season: +s || 2026, round: +r || 7, lap: l && Number.isInteger(+l) && +l >= 0 ? +l : 20, code: c || '' } }
}

const bare = !location.hash

function App() {
  const [{ view, sel }, set] = useState(read)
  const races = useApi<RaceItem[]>('/races')
  useEffect(() => {
    const f = () => set(read())
    addEventListener('hashchange', f)
    return () => removeEventListener('hashchange', f)
  }, [])
  // A copy without the private timing data opens on a page that works.
  useEffect(() => { if (bare && races.error?.includes('licence')) set((o) => ({ ...o, view: 'history' })) }, [races.error])
  useEffect(() => { history.replaceState(null, '', `#${view}/${sel.season}/${sel.round}/${sel.lap}/${sel.code}`); document.title = `${VIEWS[view]} | Pitwall` }, [view, sel])
  const go = (v: View) => set((o) => ({ ...o, view: v }))
  const pick = useCallback((p: Partial<Sel>) => set((o) => ({ ...o, sel: { ...o.sel, ...p } })), [])
  const area = AREAS.find(([, views]) => views.includes(view))![1]
  return <>
    <header className="top"><h1 className="brand">Pitwall</h1>
      <nav aria-label="Areas">{AREAS.map(([name, views]) => <button key={name} aria-current={views.includes(view) ? 'true' : undefined} onClick={() => !views.includes(view) && go(views[0])}>{name}</button>)}</nav></header>
    {area.length > 1 && <nav className="sub" aria-label="Pages in this area">{area.map((v) => <button key={v} aria-current={v === view ? 'page' : undefined} onClick={() => go(v)}>{VIEWS[v]}</button>)}</nav>}
    <main>
      {(view === 'race' || view === 'strategy' || view === 'simulator') && (races.data ? view === 'race' ? <RaceView races={races.data} sel={sel} pick={pick} toStrategy={() => go('strategy')} /> : view === 'strategy' ? <StrategyView races={races.data} sel={sel} pick={pick} /> : <SimulatorView races={races.data} sel={sel} pick={pick} /> : <State error={races.error} what="Loading the race list" />)}
      {view === 'circuit' && (races.data || races.error ? <CircuitView races={races.data} error={races.error} sel={sel} pick={pick} /> : <State what="Loading the race list" />)}
      {view === 'tyres' && <TyresView />}{view === 'drivers' && <DriversView />}{view === 'telemetry' && <TelemetryView />}{view === 'championship' && <ChampionshipView />}
      {view === 'history' && <HistoryView />}{view === 'forecasts' && <ForecastsView />}{view === 'statistics' && <StatisticsView />}{view === 'research' && <ResearchView />}
      {view === 'wing' && <WingView />}{view === 'engineering' && <EngineeringView />}{view === 'models' && <ModelsView />}{view === 'data' && <DataView />}
    </main>
    <footer className="note"><span className="tag measured">measured</span> comes from archived timing. <span className="tag estimated">estimated</span> is fitted to it. <span className="tag predicted">predicted</span> comes from a model tested on races it never saw. <span className="tag simulated">simulated</span> depends on stated assumptions. Independent project, not affiliated with Formula 1. <a href="/demo/Dashboard.html">Open the original simulated demo</a></footer>
  </>
}
createRoot(document.getElementById('root')!).render(<StrictMode><App /></StrictMode>)
