import { useMemo, useState } from 'react'
import { open } from './history'
import { COLOURS, Legend, Lines, Panel, Pick, Prob, Scroll, State, lapTime, signed, useApi, type Series } from './ui'

type D = { season: number; code: string; driver: string; team: string; races: number; points: number; wins: number; podiums: number; pace_pct: number; spread_pct: number; teammate_gap_pct: number | null; grid_wins: number; grid_races: number; race_wins: number; gained: number | null; rating_pct: number; rating_se: number }
const SORT: Record<string, [string, (d: D) => number]> = { pace: ['Race pace', (d) => d.pace_pct], mate: ['Gap to team-mate', (d) => d.teammate_gap_pct ?? 9], rating: ['Driver rating', (d) => d.rating_pct], points: ['Points', (d) => -d.points], spread: ['Consistency', (d) => d.spread_pct] }
export function DriversView() {
  const { data, error } = useApi<{ drivers: D[]; constructors: { season: number; round: number; team: string; pace_pct: number }[]; note: string }>('/drivers')
  const [season, setSeason] = useState('2026'), [sort, setSort] = useState('pace')
  if (!data) return <State error={error} what="Comparing drivers on clean laps" />
  const list = data.drivers.filter((d) => d.season === +season && d.races >= 5).sort((a, b) => SORT[sort][1](a) - SORT[sort][1](b))
  const teams = data.constructors.filter((c) => c.season === +season), avg = (t: string) => { const v = teams.filter((x) => x.team === t); return v.reduce((s, x) => s + x.pace_pct, 0) / v.length }
  const names = [...new Set(teams.map((t) => t.team))].sort((a, b) => avg(a) - avg(b)).slice(0, 5)
  const smooth = (t: string): [number, number][] => { const v = teams.filter((x) => x.team === t).sort((a, b) => a.round - b.round); return v.map((x, i) => { const w = v.slice(Math.max(0, i - 2), i + 1); return [x.round, w.reduce((s, y) => s + y.pace_pct, 0) / w.length] }) }
  const series: Series[] = names.map((n, i) => ({ name: n, color: COLOURS[i], points: smooth(n) }))
  return <><div className="bar"><Pick label="Season" value={season} options={['2026', '2025', '2024', '2023'].map((s) => [s, s])} onChange={setSeason} /><Pick label="Sort by" value={sort} options={Object.entries(SORT).map(([k, [n]]) => [k, n])} onChange={setSort} /></div>
    <Panel title={`Drivers in ${season}`} kind={['measured', 'estimated']} note={data.note + ' The rating is estimated, the rest is measured. Consistency is the typical spread of clean laps. Drivers with fewer than five races are left out. Points exclude sprints.'}>
      <Scroll><table><thead><tr><th>Driver</th><th className="l">Team</th><th>GP points</th><th>Wins</th><th>Podiums</th><th>Race pace</th><th>Gap to team-mate</th><th>Started ahead</th><th>Finished ahead</th><th>Consistency</th><th>Places gained</th><th>Rating ± error</th></tr></thead><tbody>
        {list.map((d) => <tr key={d.code}><td>{d.driver}</td><td className="l">{d.team}</td><td>{d.points}</td><td>{d.wins}</td><td>{d.podiums}</td><td>{signed(d.pace_pct)}%</td><td>{d.teammate_gap_pct == null ? '–' : signed(d.teammate_gap_pct) + '%'}</td><td>{d.grid_wins} of {d.grid_races}</td><td>{d.race_wins} of {d.grid_races}</td><td>{d.spread_pct.toFixed(2)}%</td><td>{d.gained == null ? '–' : signed(d.gained, 1)}</td><td>{signed(d.rating_pct)} ± {d.rating_se.toFixed(2)}</td></tr>)}</tbody></table></Scroll></Panel>
    <Panel title="Race pace of the five fastest teams" kind="measured" note="Median clean lap against the field, averaged over three races. Lower is faster."><Lines series={series} x={[1, Math.max(...teams.map((t) => t.round))]} height={300} xLabel="Round" format={(v) => signed(v, 1) + '%'} label="Team race pace by round" zero /><Legend series={series} /></Panel></>
}

type Item = { season: number; round: number; race: string; code: string; lap_number: number; lap_duration: number }
type Tel = { code: string; lap: number; lap_time: number; t: number[]; length: number; distance: number[]; speed: number[]; throttle: number[]; brake: (number | null)[]; gear: number[]; rpm: number[]; x: number[]; y: number[]; note: string }
export function TelemetryView() {
  const list = useApi<Item[]>('/telemetry')
  const [race, setRace] = useState(''), [a, setA] = useState(''), [b, setB] = useState(''), [hover, setHover] = useState<number | null>(null), [zoom, setZoom] = useState<[number, number]>([0, 100])
  // Laps of different circuits cannot be compared, so one race is chosen first: the one with the most laps.
  const races = useMemo(() => {
    const by = new Map<string, Item[]>()
    for (const i of list.data ?? []) by.set(`${i.season}/${i.round}`, [...(by.get(`${i.season}/${i.round}`) ?? []), i])
    return [...by.entries()].sort((p, q) => q[1].length - p[1].length)
  }, [list.data])
  const chosen = race || races[0]?.[0]
  const items = useMemo(() => [...(races.find(([k]) => k === chosen)?.[1] ?? [])].sort((p, q) => p.lap_duration - q.lap_duration), [races, chosen])
  const id = (i: Item) => `${i.season}/${i.round}/${i.code}/${i.lap_number}`
  const A = a || (items[0] && id(items[0])), B = b || (items[0] && id(items.find((i) => i.code !== items[0].code) ?? items[0]))
  const one = useApi<Tel>(A ? '/telemetry/' + A : null), two = useApi<Tel>(B ? '/telemetry/' + B : null)
  if (!list.data) return <State error={list.error} what="Looking for telemetry laps" />
  if (!items.length) return <Panel title="No telemetry in the archive"><p>Run COLLECT.cmd to download it.</p></Panel>
  const p = one.data, q = two.data
  const opts = items.map((i) => [id(i), `${i.code}, lap ${i.lap_number}, ${lapTime(i.lap_duration)}`] as [string, string])
  const end = p?.length ?? 1
  const at = (d: Tel, v: number, f: 't' | 'speed') => {
    const x = [0, ...d.distance, d.length], y = f === 't' ? [0, ...d.t, d.lap_time] : [d.speed[0], ...d.speed, d.speed.at(-1)!]
    const s = (v / end) * d.length, k = Math.max(1, x.findIndex((z) => z >= s - 1e-6)), w = (s - x[k - 1]) / (x[k] - x[k - 1] || 1)
    return y[k - 1] + w * (y[k] - y[k - 1])
  }
  const view: [number, number] = [(zoom[0] / 100) * end, (zoom[1] / 100) * end]
  const make = (f: 'speed' | 'throttle' | 'brake' | 'gear' | 'rpm'): Series[] => [p && { name: `${p.code} lap ${p.lap}`, color: COLOURS[0], points: p.distance.map((s, k) => [s, p[f][k]] as [number, number | null]) }, q && { name: `${q.code} lap ${q.lap}`, color: COLOURS[1], points: q.distance.map((s, k) => [(s / q.length) * end, q[f][k]] as [number, number | null]) }].filter((s): s is Series => !!s).map((s) => ({ ...s, points: s.points.filter(([x]) => x >= view[0] && x <= view[1]) }))
  const chart = (title: string, series: Series[], format: (v: number) => string, y?: [number, number], h = 130, step = false) => <div><h3>{title}</h3><Lines series={series} x={view} y={y} height={h} xLabel="Distance in metres" format={format} xFormat={(v) => String(Math.round(v))} label={title} hover={hover} onHover={setHover} step={step} zero={title.startsWith('Time')} /></div>
  const delta: Series[] = p && q ? [{ name: 'delta', color: 'var(--measured)', points: Array.from({ length: 160 }, (_, k) => { const v = view[0] + (k / 159) * (view[1] - view[0]); return [v, at(q, v, 't') - at(p, v, 't')] }) }] : []
  return <><div className="bar"><Pick label="Recorded race" value={chosen} options={races.map(([k, v]) => [k, `${v[0].race} ${v[0].season}`])} onChange={(v) => { setRace(v); setA(''); setB(''); setHover(null) }} /><Pick label="First lap" value={A} options={opts} onChange={setA} /><Pick label="Second lap" value={B} options={opts} onChange={setB} />
      <label className="field" style={{ width: 190 }}>Zoom from {zoom[0]}%<input type="range" min={0} max={90} step={5} value={zoom[0]} onChange={(e) => setZoom([+e.target.value, Math.max(zoom[1], +e.target.value + 10)])} /></label><label className="field" style={{ width: 190 }}>Zoom to {zoom[1]}%<input type="range" min={10} max={100} step={5} value={zoom[1]} onChange={(e) => setZoom([Math.min(zoom[0], +e.target.value - 10), +e.target.value])} /></label></div>
    <p className="note">{chosen === '2025/1' ? 'Only five minutes of this race are stored: laps 11 to 13, on a drying track. ' : ''}Enough to compare laps, but not to learn driving styles: one race cannot separate the driver from the car. The driver fingerprint uses lap and sector times instead.</p>
    {!p || !q ? <State error={one.error ?? two.error} what="Loading telemetry" /> : <div className="race">
      <Panel title="Speed around the lap" kind="measured" note={`${p.code} lap ${p.lap}. ${p.note}`}><TrackMap d={p} at={hover} /></Panel>
      <Panel title={`${p.code} against ${q.code}`} kind="measured"><Legend series={make('speed')} />
        {hover != null && <p>At {Math.round(hover)} m: {p.code} {Math.round(at(p, hover, 'speed'))} km/h, {q.code} {Math.round(at(q, hover, 'speed'))} km/h, difference {signed(at(q, hover, 't') - at(p, hover, 't'), 2)} s</p>}
        {chart('Speed, km/h', make('speed'), (v) => v.toFixed(0), undefined, 200)}{chart(`Time ${q.code} loses to ${p.code}, seconds`, delta, (v) => signed(v, 1))}{chart('Throttle, %', make('throttle'), (v) => v.toFixed(0), [0, 105])}{chart('Brake, on or off', make('brake'), (v) => v.toFixed(0), [0, 105], 100, true)}{chart('Gear', make('gear'), (v) => v.toFixed(0), [0, 8.5], 120, true)}{chart('Engine speed, rpm', make('rpm'), (v) => (v / 1000).toFixed(0) + 'k')}</Panel></div>}</>
}
const RAMP = ['#0f4a96', '#1b64be', '#257de0', '#519ced', '#84b9f3', '#cce3fd']
function TrackMap({ d, at }: { d: Tel; at: number | null }) {
  const x0 = Math.min(...d.x), x1 = Math.max(...d.x), y0 = Math.min(...d.y), y1 = Math.max(...d.y), s = 500 / Math.max(x1 - x0, y1 - y0)
  const X = (v: number) => 20 + (v - x0) * s, Y = (v: number) => 20 + (y1 - v) * s
  const lo = Math.min(...d.speed), hi = Math.max(...d.speed), k = at == null ? -1 : d.distance.findIndex((v) => v >= at)
  return <><svg viewBox={`0 0 ${(x1 - x0) * s + 40} ${(y1 - y0) * s + 40}`} role="img" aria-label="Track map coloured by speed" style={{ width: '100%', maxHeight: 520 }}>{d.x.slice(1).map((v, i) => <path key={i} d={`M${X(d.x[i])} ${Y(d.y[i])}L${X(v)} ${Y(d.y[i + 1])}`} stroke={RAMP[Math.min(5, Math.floor((6 * (d.speed[i] - lo)) / (hi - lo + 1)))]} strokeWidth="8" strokeLinecap="round" />)}{k > 0 && <circle cx={X(d.x[k])} cy={Y(d.y[k])} r="9" fill="var(--alert)" stroke="var(--panel)" strokeWidth="3" />}</svg>
    <div className="legend"><span>{lo} km/h</span><span>{RAMP.map((c) => <i key={c} style={{ background: c, width: 24, height: 8, margin: 0 }} />)}</span><span>{hi} km/h</span></div></>
}

type Title = { after: number; remaining: number; max_points: number; note: string; drivers: { id: string; driver: string; team: string; points: number; chance: number | null; simulated: number; low: number; high: number; can_win: boolean }[]; constructors: { team: string; points: number; title: number; low: number; high: number }[] }
/** `start` is the race the reader comes from, if there is one. */
export function ChampionshipView({ start }: { start?: { season: number; after: number } }) {
  const [season, setSeason] = useState(start?.season ?? 2026), [after, setAfter] = useState(start?.after ?? 12), [out, setOut] = useState('')
  const last: number = season === 2023 ? 22 : season === 2026 ? 23 : 24
  const { data, last: old, error } = useApi<Title>(`/history/title/${season}/${after}?out=${out}`)
  const d = data ?? old
  const cell = (v: number, x: Title['drivers'][number]) => (x.can_win ? open(v, d!.remaining === 0) : '–')
  return <><div className="bar"><Pick label="Season" value={season} options={[2026, 2025, 2024, 2023].map((s) => [s, String(s)])} onChange={(v) => { setSeason(+v); setAfter(12); setOut('') }} />
      <label className="field" style={{ width: 300 }}>After round {after} of {last}<input type="range" min={1} max={last} value={after} onChange={(e) => setAfter(+e.target.value)} /></label>
      <Pick label="What if a driver misses the rest?" value={out} options={[['', 'Nobody'], ...(d?.drivers.slice().sort((a, b) => b.points - a.points).slice(0, 8).map((x) => [x.id, x.driver] as [string, string]) ?? [])]} onChange={setOut} /></div>
    {!d ? <State error={error} what="Working out the title chances" /> : <div className="cols">
      <Panel title={`Drivers' title after round ${d.after}`} kind={out ? 'simulated' : ['predicted', 'simulated']} note={d.note}><Scroll><table><thead><tr><th>Driver</th><th>Points now</th>{!out && <th className="l">Points-gap rule</th>}<th>Simulation</th><th>Simulated final points, 90% range</th></tr></thead><tbody>{d.drivers.slice(0, 10).map((x) => <tr key={x.id}><td>{x.driver}</td><td>{x.points}</td>{!out && <td className="l">{x.can_win && x.chance != null ? <div className="prob"><span><i style={{ width: `${100 * x.chance}%` }} /></span><b style={{ fontWeight: 560 }}>{open(x.chance, d.remaining === 0)}</b></div> : <span className="soft">cannot catch up</span>}</td>}<td>{cell(x.simulated, x)}</td><td>{Math.round(x.low)} to {Math.round(x.high)}</td></tr>)}</tbody></table></Scroll>
        {d.remaining > 0 && <p className="soft">{d.remaining} {d.remaining === 1 ? 'race' : 'races'} left on the calendar at the time, {d.max_points} points still available.</p>}</Panel>
      <Panel title={`Constructors' title after round ${d.after}`} kind="simulated"><Scroll><table><thead><tr><th>Team</th><th>Points now</th><th>Final points, 90% range</th><th className="l">Title chance</th></tr></thead><tbody>{d.constructors.map((x) => <tr key={x.team}><td>{x.team}</td><td>{x.points}</td><td>{Math.round(x.low)} to {Math.round(x.high)}</td><td><Sim v={x.title} /></td></tr>)}</tbody></table></Scroll></Panel></div>}
    <p className="note">The rule is the default because the two tied on 2014 to 2022 by Brier score. A later study by log loss found the simulation better for both titles on 1958 to 2003. It is a candidate and is tested next in 2027. Data: F1DB, CC BY 4.0, sprints included.</p></>
}
const Sim = ({ v }: { v: number }) => <div style={{ ['--predicted' as string]: 'var(--simulated)' }}><Prob v={v} /></div>
