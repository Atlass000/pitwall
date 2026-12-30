import { useState } from 'react'
import { Panel, Pick, State, useApi, type Kind } from './ui'

type Name = 'complete' | 'partial' | 'missing' | 'cancelled' | 'not_published' | 'corrupt' | 'blocked'
type Cell = { state: Name; note: string }
type Counts = Partial<Record<Name, number>>
type All = { kind: Kind; states: Record<Name, string>; endpoints: string[]; note: string; seasons: Record<string, Record<string, { sessions: number; endpoints: Record<string, Counts> }>>; races: { season: number; round: number | null; race: string; endpoints: Record<string, Cell> }[]; stored: { answers: number; bytes: number; newest: string }[] }
type Car = { code: string; driver: string; laps: number; timed: number; filled: number; stops: number; stints: number; pit_records: number; live_gaps: number; telemetry: { complete: number; partial: number; empty: number; time_share: number; channels: Record<string, number>; stopped_on_lap: number | null } | null }
type Weekend = { race: string; kind: Kind; sessions: { session: string; session_key: number; start: string; endpoints: Record<string, Cell> }[]; cars: Car[]; telemetry: Cell; exceptions: { check: string; level: string; detail: string }[] }
type Laps = { hole_s: number; drivers: { code: string; lap: number[]; car: (number | null)[]; hole: (number | null)[] }[] }

const LABEL: Record<string, string> = { drivers: 'Entry list', laps: 'Laps', stints: 'Tyres', pit: 'Pit stops', weather: 'Weather', race_control: 'Race control', position: 'Positions', intervals: 'Live gaps', car_data: 'Car telemetry', location: 'Car positions' }
const KINDS = ['race', 'sprint', 'sprint qualifying', 'qualifying', 'practice', 'test']
const words = (s: string) => s.replace(/_/g, ' ')
const many = (n: number, one: string) => `${n.toLocaleString('en')} ${one}${n === 1 ? '' : 's'}`

/** Every state has a shape of its own, so that it can be told without colour. */
function Mark({ state }: { state: Name }) {
  const soft = { fill: 'none', stroke: 'var(--soft)', strokeWidth: 1.6 }
  return <svg width="15" height="15" viewBox="0 0 16 16" role="img" aria-label={words(state)} style={{ verticalAlign: -2 }}>
    {state === 'complete' && <circle cx="8" cy="8" r="6.5" fill="var(--measured)" />}
    {state === 'partial' && <><circle cx="8" cy="8" r="6" fill="none" stroke="var(--alert)" strokeWidth="1.8" /><path d="M8 2A6 6 0 0 1 8 14Z" fill="var(--alert)" /></>}
    {state === 'missing' && <circle cx="8" cy="8" r="5.5" {...soft} strokeDasharray="2 2" />}
    {state === 'cancelled' && <path d="M4 4 12 12M12 4 4 12" {...soft} />}
    {state === 'not_published' && <path d="M3 8H13" {...soft} />}
    {state === 'corrupt' && <path d="M8 2 14.5 14H1.5ZM8 6V10M8 11.5V12.5" fill="none" stroke="#ffb3a8" strokeWidth="1.6" />}
    {state === 'blocked' && <><circle cx="8" cy="8" r="6" fill="none" stroke="#ffb3a8" strokeWidth="1.6" /><path d="M4 12 12 4" stroke="#ffb3a8" strokeWidth="1.6" /></>}
  </svg>
}

const Row = ({ cells, names }: { cells: Record<string, Cell>; names: string[] }) => <>{names.map((e) => <td key={e} title={`${LABEL[e]}: ${words(cells[e].state)}${cells[e].note ? '. ' + cells[e].note : ''}`} style={{ textAlign: 'center' }}><Mark state={cells[e].state} /></td>)}</>
const Head = ({ names }: { names: string[] }) => <>{names.map((e) => <th key={e} style={{ textAlign: 'center' }}>{LABEL[e]}</th>)}</>

export function CoverageView() {
  const all = useApi<All>('/coverage')
  const [picked, pick] = useState<[number, number] | null>(null)
  const d = all.data
  if (!d) return <State error={all.error} what="Counting what the archive holds" />
  const held = d.races.filter((r) => r.round)
  if (!held.length) return <Panel title="No races in the archive yet"><p>UPDATE_DATA.cmd downloads the calendar and the lap times.</p></Panel>
  const start = held.find((r) => r.season === 2026 && r.round === 6) ?? held.at(-1)!
  const [season, round] = picked ?? [start.season, start.round!]
  const setRound = (r: number) => pick([season, r])
  const seasons = [...new Set(held.map((r) => r.season))].sort((a, b) => b - a)
  const races = d.races.filter((r) => r.season === season)
  const used = [...new Set(d.races.flatMap((r) => Object.values(r.endpoints).map((c) => c.state)))]
  const other = KINDS.filter((k) => k !== 'race' && d.seasons[season]?.[k]).map((k) => {
    const b = d.seasons[season][k], off = b.endpoints.laps.cancelled ?? 0, some = Math.max(...Object.values(b.endpoints).map((c) => (c.complete ?? 0) + (c.partial ?? 0)))
    return { k, held: b.sessions - off, some }
  })
  return <>
    <div className="bar"><Pick label="Season" value={season} options={seasons.map((s) => [s, String(s)])} onChange={(v) => pick([+v, held.find((r) => r.season === +v)?.round ?? 1])} />
      <Pick label="Race in detail" value={round} options={races.filter((r) => r.round).map((r) => [r.round!, `${r.round}. ${r.race}`])} onChange={(v) => setRound(+v)} /></div>
    <Panel title={`What the archive holds for ${season}`} kind={d.kind} note={d.note}>
      <div className="legend">{(Object.keys(d.states) as Name[]).filter((s) => used.includes(s)).map((s) => <span key={s} title={d.states[s]}><Mark state={s} /> {words(s)}</span>)}</div>
      <div className="scroll"><table aria-label={`Data of every race in ${season}`}><thead><tr><th>Race</th><Head names={d.endpoints} /></tr></thead><tbody>
        {races.map((r) => <tr key={r.race + r.round} className={r.round === round ? 'on' : ''}><td>{r.round ? <button className="code" onClick={() => setRound(r.round!)} aria-label={`Show ${r.race}`}>{r.round}. {r.race}</button> : <span className="soft">{r.race}</span>}</td><Row cells={r.endpoints} names={d.endpoints} /></tr>)}</tbody></table></div>
      <p className="soft">Other sessions: {other.map((o) => `${words(o.k)} ${o.some} of ${o.held}`).join(', ')} with any data.</p></Panel>
    <Detail key={`${season}/${round}`} season={season} round={round} names={d.endpoints} />
  </>
}

function Detail({ season, round, names }: { season: number; round: number; names: string[] }) {
  const { data: w, error } = useApi<Weekend>(`/coverage/${season}/${round}`)
  const has = !!w && w.telemetry.state !== 'missing'
  const laps = useApi<Laps>(has ? `/telemetry/${season}/${round}` : null)
  if (!w) return <State error={error} what="Counting laps and samples" />
  const sum = (f: (c: Car) => number) => w.cars.reduce((n, c) => n + f(c), 0)
  const notes = [...w.exceptions].sort((a, b) => Number(a.level === 'note') - Number(b.level === 'note'))
  return <>
    <div className="cols">
      <Panel title={`${w.race} ${season}, car by car`} kind={w.kind} note="Counts only. Laps are those the official result counts. Stops are laps that begin in the pit lane, so they include cars led through the pits by the safety car. This table shows how far each car drove.">
        <div className="scroll"><table><thead><tr><th>Car</th><th>Laps</th><th>With a time</th><th>From Jolpica</th><th>Stints</th><th>Stops</th><th>Pit records</th><th>Live gaps</th></tr></thead><tbody>
          {w.cars.map((c) => <tr key={c.code} title={c.driver}><td>{c.code}</td><td>{c.laps}</td><td>{c.timed}</td><td>{c.filled || '–'}</td><td>{c.stints || '–'}</td><td>{c.stops}</td><td>{c.pit_records || '–'}</td><td>{c.live_gaps ? c.live_gaps.toLocaleString('en') : '–'}</td></tr>)}</tbody></table></div></Panel>
      <div className="stack">
        <Panel title="Sessions of the weekend" kind={w.kind}><div className="scroll"><table><thead><tr><th>Session</th><Head names={names} /></tr></thead><tbody>{w.sessions.map((s) => <tr key={s.session_key}><td>{s.session}</td><Row cells={s.endpoints} names={names} /></tr>)}</tbody></table></div></Panel>
        <Panel title="Known oddities of this race" kind={w.kind} note="From scripts/verify_data.py, which checks every race against the official result.">
          {notes.length ? <ul style={{ margin: 0, paddingLeft: 18, fontSize: '.9rem' }}>{notes.map((n, i) => <li key={i}><b>{n.check}</b>: {n.detail}.</li>)}</ul> : <p className="soft">None listed.</p>}</Panel>
      </div>
    </div>
    <Panel title="Car telemetry, lap by lap" kind={w.kind} note={has && laps.data ? `Each box is a lap. The filled part is the share of the lap with samples. A lap is whole when it has no gap of more than ${laps.data.hole_s} seconds.` : undefined}>
      {!has ? <p>{w.telemetry.note}</p> : <>
        <p>{many(sum((c) => c.telemetry?.complete ?? 0), 'whole lap')}, {many(sum((c) => c.telemetry?.partial ?? 0), 'lap')} in part and {many(sum((c) => c.telemetry?.empty ?? 0), 'lap')} without a sample.</p>
        {!laps.data ? <State error={laps.error} what="Loading the laps" /> : <div className="scroll"><table><thead><tr><th>Car</th><th className="l">Laps from the start to the flag</th><th>Whole</th><th>In part</th><th>None</th><th>Time covered</th><th>Dead channels</th></tr></thead><tbody>
          {laps.data.drivers.map((r) => { const t = w.cars.find((c) => c.code === r.code)?.telemetry; return <tr key={r.code}><td>{r.code}</td><td className="l"><Strip row={r} /></td><td>{t?.complete}</td><td>{t?.partial}</td><td>{t?.empty}</td><td>{t ? `${(100 * t.time_share).toFixed(1)}%` : '–'}</td><td>{t && t.time_share > 0 ? Object.keys(t.channels).filter((k) => !t.channels[k]).map(words).join(', ') || 'none' : '–'}</td></tr> })}</tbody></table></div>}</>}
    </Panel></>
}

function Strip({ row }: { row: Laps['drivers'][number] }) {
  const W = 9, H = 14
  return <svg width={row.lap.length * W} height={H} role="img" aria-label={`${row.code}: ${row.hole.filter((h, i) => h === 0 && row.car[i] != null).length} of ${row.lap.length} laps whole`} style={{ display: 'block' }}>
    {row.lap.map((n, i) => { const share = row.car[i], whole = share != null && row.hole[i] === 0
      return <g key={n}><title>{`Lap ${n}: ${share == null ? 'not finished, no sample' : `${share > 0 && share < 0.01 ? 'under 1' : Math.floor(100 * share)}% covered${row.hole[i] ? `, longest gap ${row.hole[i]} s` : ''}`}`}</title>
        <rect x={i * W} width={W - 2} height={H} fill="var(--ground)" />{share != null && share > 0 && <rect x={i * W} y={H * (1 - share)} width={W - 2} height={H * share} fill={whole ? 'var(--measured)' : 'var(--alert)'} />}</g> })}
  </svg>
}
