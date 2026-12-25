import { useState } from 'react'
import { RacePicker } from './clock'
import type { RaceItem } from './data'
import { useClock } from './store'
import { Panel, Scroll, State, pct, useApi } from './ui'

type Car = { code: string; grid: number; win: number; podium: number; points: number; place: number; low: number; high: number }
type Middle = { low: number; middle: number; high: number }
type Whole = { laps: number; draws: number; cars: Car[]; race: Record<'retired' | 'slow_laps' | 'stops_per_car' | 'margin_s' | 'laps', Middle>; ended: Record<string, number>; seen_in_training: boolean; parameters: { name: string; value: number | number[] | string; kind: string; source: string }[]; assumptions: string[] }

const NAMES: [keyof Whole['race'], string, string][] = [['laps', 'Laps', ''], ['retired', 'Cars that retire', ''], ['slow_laps', 'Laps under a caution', ''], ['stops_per_car', 'Stops per car', ''], ['margin_s', 'Winning margin', ' s']]
const share = (v: number) => (v > 0 && v < 0.01 ? 'under 1%' : pct(v))

/** The whole race from the grid, before a lap is run. It never asks for the result of the race. */
export function TwinView({ races }: { races: RaceItem[] }) {
  const { sel } = useClock(), [rain, setRain] = useState('none'), [seed, setSeed] = useState(1)
  const weather = { none: '', dry: '1:dry', wet: '1:wet', change: '1:dry,20:wet' }[rain]
  const { data: r, error, again } = useApi<Whole>(`/simulator/whole/${sel.season}/${sel.round}?seed=${seed}&weather=${encodeURIComponent(weather ?? '')}`, undefined, { wait: 200, slot: 'twin' })
  return <>
    <div className="bar"><RacePicker races={races} sel={sel} />
      <label className="field">Weather<select aria-label="Weather" value={rain} onChange={(e) => setRain(e.target.value)}><option value="none">Not modelled</option><option value="dry">Dry</option><option value="wet">Wet from the start</option><option value="change">Rain from lap 20</option></select></label>
      <button type="button" onClick={() => setSeed(seed + 1)}>Other luck</button></div>
    {!r ? <State error={error} what="Simulating the whole race" again={again} /> : <>
      <Panel title="The race from the grid" kind="simulated" note={`${r.draws} simulated races of ${r.laps} laps. ${r.assumptions.join(' ')}${r.seen_in_training ? ' This race helped to fit the simulator.' : ''}`}>
        <Scroll><table><thead><tr><th>Car</th><th>Grid</th><th>Average finish</th><th>80% range</th><th>Win</th><th>Podium</th><th>Points</th></tr></thead><tbody>{r.cars.map((c) => <tr key={c.code}>
          <td>{c.code}</td><td>{c.grid}</td><td>{c.place.toFixed(1)}</td><td>{c.low} to {c.high}</td><td>{share(c.win)}</td><td>{share(c.podium)}</td><td>{c.points.toFixed(1)}</td></tr>)}</tbody></table></Scroll></Panel>
      <div className="cols">
        <Panel title="What kind of race" kind="simulated"><Scroll><table><thead><tr><th>Quantity</th><th>Middle</th><th>80% range</th></tr></thead><tbody>{NAMES.map(([k, name, unit]) => <tr key={k}><td>{name}</td><td>{r.race[k].middle}{unit}</td><td>{r.race[k].low} to {r.race[k].high}{unit}</td></tr>)}</tbody></table></Scroll>
          <p className="note">How the simulated races end: {Object.entries(r.ended).map(([k, v]) => `${k} ${share(v)}`).join(', ')}.</p></Panel>
        <Panel title="Where the numbers come from" kind="estimated"><Scroll><table><thead><tr><th>Parameter</th><th>Label</th><th>Source</th></tr></thead><tbody>{r.parameters.map((p) => <tr key={p.name}><td>{p.name.replaceAll('_', ' ')}</td><td>{p.kind}</td><td>{p.source}</td></tr>)}</tbody></table></Scroll></Panel></div></>}
  </>
}
