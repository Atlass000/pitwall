import '@fontsource-variable/archivo/wdth.css'
import './style.css'
import { StrictMode, useCallback, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { useApi, State } from './ui'
import { RaceView, type RaceItem, type Sel } from './race'
import { StrategyView, TyresView } from './strategy'
import { DriversView, TelemetryView, ChampionshipView } from './drivers'
import { EngineeringView, ModelsView, DataView } from './lab'

const VIEWS = { race: 'Race', strategy: 'Strategy', tyres: 'Tyres and pit stops', drivers: 'Drivers', telemetry: 'Telemetry', championship: 'Championship', engineering: 'Lap simulation', models: 'Model results', data: 'Data' } as const
type View = keyof typeof VIEWS
const read = (): { view: View; sel: Sel } => {
  const [v, s, r, l, c] = location.hash.slice(1).split('/')
  return { view: v in VIEWS ? (v as View) : 'race', sel: { season: +s || 2026, round: +r || 7, lap: +l || 20, code: c || '' } }
}

function App() {
  const [{ view, sel }, set] = useState(read)
  const races = useApi<RaceItem[]>('/races')
  useEffect(() => {
    const f = () => set(read())
    addEventListener('hashchange', f)
    return () => removeEventListener('hashchange', f)
  }, [])
  useEffect(() => { history.replaceState(null, '', `#${view}/${sel.season}/${sel.round}/${sel.lap}/${sel.code}`); document.title = `${VIEWS[view]} | Pitwall` }, [view, sel])
  const go = (v: View) => set((o) => ({ ...o, view: v }))
  const pick = useCallback((p: Partial<Sel>) => set((o) => ({ ...o, sel: { ...o.sel, ...p } })), [])
  return <>
    <header className="top"><h1 className="brand">Pitwall</h1><nav aria-label="Sections">{(Object.keys(VIEWS) as View[]).map((v) => <button key={v} aria-current={v === view ? 'page' : undefined} onClick={() => go(v)}>{VIEWS[v]}</button>)}</nav></header>
    <main>
      {(view === 'race' || view === 'strategy') && (races.data ? view === 'race' ? <RaceView races={races.data} sel={sel} pick={pick} toStrategy={() => go('strategy')} /> : <StrategyView races={races.data} sel={sel} pick={pick} /> : <State error={races.error} what="Loading the race list" />)}
      {view === 'tyres' && <TyresView />}{view === 'drivers' && <DriversView />}{view === 'telemetry' && <TelemetryView />}{view === 'championship' && <ChampionshipView />}
      {view === 'engineering' && <EngineeringView />}{view === 'models' && <ModelsView />}{view === 'data' && <DataView />}
    </main>
    <footer className="note"><span className="tag measured">measured</span> comes from archived timing. <span className="tag estimated">estimated</span> is fitted to it. <span className="tag predicted">predicted</span> comes from a model tested on races it never saw. <span className="tag simulated">simulated</span> depends on stated assumptions. Independent project, not affiliated with Formula 1. <a href="/demo/Dashboard.html">Open the original simulated demo</a></footer>
  </>
}
createRoot(document.getElementById('root')!).render(<StrictMode><App /></StrictMode>)
