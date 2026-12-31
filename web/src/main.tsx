import '@fontsource-variable/archivo/wdth.css'
import './style.css'
import { StrictMode, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { ChartsView } from './charts'
import { CircuitView } from './circuit'
import { ChampionshipView, DriversView, TelemetryView } from './drivers'
import { FingerprintView } from './fingerprint'
import { ForecastsView, HistoryView } from './history'
import { CoverageView } from './coverage'
import { DataView, EngineeringView, ModelsView } from './lab'
import { LiveView } from './live'
import { MultiView } from './multi'
import { GONE } from './net'
import { NextView } from './next'
import { PhasesView } from './phases'
import { PlanView } from './plan'
import { RaceView, type RaceItem } from './race'
import { ResearchView, StatisticsView } from './science'
import { SimulatorView } from './sim'
import { address, clock, net, useConnection } from './store'
import { StintView } from './stint'
import { StrategyView, TyresView } from './strategy'
import { TwinView } from './twin'
import { State, useApi } from './ui'
import { WingView } from './wing'

const VIEWS = { race: 'Race replay', live: 'Live', charts: 'Charts by lap', multi: 'Multiview', circuit: 'Circuit in 3D', strategy: 'Strategy', plan: 'Pit plan', simulator: 'What if', whole: 'Whole race', next: 'Next race', championship: 'Championship', history: 'History since 1950', drivers: 'Drivers and teams', fingerprint: 'Driver fingerprint', tyres: 'Tyres and pit stops', telemetry: 'Telemetry', engineering: 'Lap simulation', stint: 'Race simulation', wing: 'Wing and airflow', models: 'Live win forecast', phases: 'Forecast by stage', forecasts: 'Before the start', statistics: 'Statistics', research: 'Research', data: 'Data', coverage: 'Data coverage' } as const
const AREAS: [string, View[]][] = [['Race', ['race', 'live', 'charts', 'multi', 'circuit', 'strategy', 'plan', 'simulator', 'whole']], ['Season', ['next', 'championship', 'history']], ['Drivers and tyres', ['drivers', 'fingerprint', 'tyres', 'telemetry']], ['Engineering', ['engineering', 'stint', 'wing']], ['Evidence', ['models', 'phases', 'forecasts', 'statistics', 'research', 'data', 'coverage']]]
type View = keyof typeof VIEWS
const known = (page: string): View => (page in VIEWS ? (page as View) : 'race')
const bare = !location.hash

// The address follows the page and the clock. While the replay runs it is written once a second, because browsers refuse more.
let page = known(address().page), aim = address().aim, wrote = 0
const link = () => { if (page === 'next' && aim) return `#next/${aim.season}/${aim.round}`; const { season, round, lap, code } = clock.get().sel; return `#${page}/${season}/${round}/${lap}/${code}` }
const note = () => { if (clock.get().playing && performance.now() - wrote < 1000) return; wrote = performance.now(); if (location.hash !== link()) history.replaceState(null, '', link()) }
clock.watch(note)

function App() {
  const [view, show] = useState(page), races = useApi<RaceItem[]>('/races'), up = useConnection(), [, redraw] = useState({}), [season, setSeason] = useState<{ season: number; after: number }>()
  const open = (v: View, push = true) => { if (!AREAS[0][1].includes(v)) clock.pause(); page = v; if (push) { history.pushState(null, '', link()); scrollTo(0, 0) } else note(); show(v) }
  useEffect(() => {
    note()
    const f = () => { const a = address(); page = known(a.page); if (!a.aim) clock.pick(a.sel); aim = a.aim ?? (page === 'next' ? null : aim); open(page, false); redraw({}) } // the reader went back, or changed the address
    addEventListener('popstate', f)
    return () => removeEventListener('popstate', f)
  }, [])
  // A copy without the private timing data opens on a page that works.
  useEffect(() => { if (bare && races.error?.includes('licence')) open('history', false) }, [races.error])
  // Without an address the archive decides which race opens. It may be a small one.
  const { sel } = clock.get(), lost = bare && !!races.data?.length && !races.data.some((r) => r.season === sel.season && r.round === sel.round)
  useEffect(() => { if (lost) { const { season, round } = races.data!.at(-1)!; clock.pick({ season, round }); redraw({}) } }, [lost])
  useEffect(() => { document.title = `${VIEWS[view]} | Pitwall`; for (const e of document.querySelectorAll('nav [aria-current]')) { const n = e.parentElement!; n.scrollLeft = (e as HTMLElement).offsetLeft - n.offsetLeft - (n.clientWidth - (e as HTMLElement).offsetWidth) / 2 } }, [view]) // on a phone the chosen page may lie outside the row
  const area = AREAS.find(([, views]) => views.includes(view))![1], list = lost ? undefined : races.data, standings = (after: number) => { setSeason({ season: clock.get().sel.season, after }); open('championship') }
  return <>
    <header className="top"><h1 className="brand">Pitwall</h1>
      <nav aria-label="Areas">{AREAS.map(([name, views]) => <button key={name} aria-current={views.includes(view) ? 'true' : undefined} onClick={() => !views.includes(view) && open(views[0])}>{name}</button>)}</nav></header>
    {area.length > 1 && <nav className="sub" aria-label="Pages in this area">{area.map((v) => <button key={v} aria-current={v === view ? 'page' : undefined} onClick={() => { if (v === 'championship') setSeason(undefined); if (v !== view) open(v) }}>{VIEWS[v]}</button>)}</nav>}
    <div role="status">{!up && <div className="offline"><b>No connection.</b> {GONE} What you see was loaded before. <button onClick={net.try}>Try now</button></div>}</div>
    <main>
      {AREAS[0][1].includes(view) && view !== 'circuit' && view !== 'live' && (list ? view === 'race' ? <RaceView races={list} toStrategy={() => open('strategy')} toStandings={standings} /> : view === 'charts' ? <ChartsView races={list} /> : view === 'multi' ? <MultiView races={list} /> : view === 'plan' ? <PlanView races={list} /> : view === 'strategy' ? <StrategyView races={list} /> : view === 'whole' ? <TwinView races={list} /> : <SimulatorView races={list} /> : <State error={races.error} what="Loading the race list" again={races.again} />)}
      {view === 'circuit' && (list || races.error ? <CircuitView races={list} error={races.error} /> : <State what="Loading the race list" />)}
      {view === 'live' && <LiveView races={list} />}
      {view === 'tyres' && <TyresView />}{view === 'drivers' && <DriversView />}{view === 'telemetry' && <TelemetryView />}{view === 'championship' && <ChampionshipView key={`${season?.season}/${season?.after}`} start={season} />}
      {view === 'next' && <NextView picked={aim} pick={(r) => { aim = r; history.pushState(null, '', link()); redraw({}) }} />}{view === 'history' && <HistoryView />}{view === 'forecasts' && <ForecastsView />}{view === 'statistics' && <StatisticsView />}{view === 'research' && <ResearchView />}
      {view === 'wing' && <WingView />}{view === 'engineering' && <EngineeringView />}{view === 'models' && <ModelsView />}{view === 'data' && <DataView />}
      {view === 'phases' && <PhasesView />}{view === 'coverage' && <CoverageView />}{view === 'stint' && <StintView />}{view === 'fingerprint' && <FingerprintView />}
    </main>
    <footer className="note"><span className="tag measured">measured</span> comes from archived timing. <span className="tag estimated">estimated</span> is fitted to it. <span className="tag predicted">predicted</span> comes from a model tested on races it never saw. <span className="tag simulated">simulated</span> depends on stated assumptions. Independent project, not affiliated with Formula 1. <a href="/demo/Dashboard.html">Open the original simulated demo</a></footer>
  </>
}
createRoot(document.getElementById('root')!).render(<StrictMode><App /></StrictMode>)
