import { useEffect, useMemo, useState } from 'react'
import { contenders, lapRange, within, type RaceState, type Timeline } from './laps'
import { COLOURS, Lines, Panel, Pick, Prob, State, Tyre, lapTime, pct, signed, useApi, type Series } from './ui'

export type Sel = { season: number; round: number; lap: number; code: string }
export type RaceItem = { season: number; round: number; race: string; date: string; forecast: boolean; circuit: string }
type Stint = { driver_number: number; lap_start: number; lap_end: number; compound: string; tyre_age_at_start: number }
export type RaceData = {
  race: string; date: string; laps: number; timeline: Timeline; codes: string[]; order: number[][]; gap: number[][]; alive: boolean[][]; untimed: [number, string][]; stops: number[][]; tyre_age: number[][]; cuts: number[]
  entrants: { code: string; driver: string; constructor: string; driver_number: number; grid: number; team_colour: string | null }[]
  stints: Stint[]; messages: { date: number; lap_number: number | null; category: string; flag: string | null; message: string }[]
  weather: { date: number; air_temperature: number; track_temperature: number; rainfall: number }[]; neutral: { kind: string; start: number; end: number | null }[]
  forecast: null | { model: string; win: number[][]; podium: number[][]; points: number[][]; position: number[][]; baseline_win: number[][]; pit: number[][] }
}
type Explain = { before: number; after: number; since: number; measured: { before: Fact; after: Fact }; effects: { group: string; effect: number }[]; note: string }
type Fact = { position: number; gap: number; stops: number; since_stop: number; pace3: number }

export const tyreAt = (d: RaceData, code: string, lap: number) => {
  const n = d.entrants.find((r) => r.code === code)?.driver_number
  return d.stints.filter((s) => s.driver_number === n && s.lap_start <= lap).at(-1)
}
export function RacePicker({ races, sel, pick }: { races: RaceItem[]; sel: Sel; pick: (p: Partial<Sel>) => void }) {
  return <><Pick label="Season" value={sel.season} options={[2026, 2025, 2024, 2023].map((s) => [s, String(s)])} onChange={(v) => pick({ season: +v, round: 1, lap: 1, code: '' })} />
    <Pick label="Race" value={sel.round} options={races.filter((r) => r.season === sel.season).map((r) => [r.round, `${r.round}. ${r.race}`])} onChange={(v) => pick({ round: +v, lap: 1, code: '' })} /></>
}

export type Timed = { timeline: Timeline; neutral: RaceData['neutral'] }
const STATE: Record<RaceState, string> = { PRE_RACE: 'Before the start', FORMATION_LAP: 'Formation lap', RACING: 'Racing', SAFETY_CAR: 'Safety car', VIRTUAL_SAFETY_CAR: 'Virtual safety car', RED_FLAG: 'Red flag', SUSPENDED: 'Race stopped', RESTARTING: 'Restarting', FINAL_LAP: 'Last lap', FINISHED: 'Chequered flag', CLASSIFIED: 'Official result' }

export function Clock({ d, lap, range, pick, play }: { d: Timed; lap: number; range: [number, number]; pick: (p: Partial<Sel>) => void; play?: boolean }) {
  const [on, set] = useState(false)
  const rows = d.timeline.rows, [from, to] = range, now = rows[lap]
  useEffect(() => {
    if (!on) return
    if (lap >= to) { set(false); return }
    const t = setTimeout(() => pick({ lap: lap + 1 }), 650)
    return () => clearTimeout(t)
  }, [on, lap, to, pick])
  const time = (k: number) => (rows[k].at ?? 0) - 30, place = (k: number) => (100 * (k - from)) / Math.max(1, to - from)
  const at = (s: number) => { const i = rows.findIndex((r, k) => k > 0 && time(k) >= s); return i < 0 ? to : Math.max(from, i) }
  const bands = d.neutral.filter((b) => now.at != null && b.start <= now.at).map((b) => ({ ...b, a: at(b.start), b: Math.min(lap, at(b.end ?? 1e9)) }))
  const lapText = lap === 0 ? 'Grid' : String(lap)
  return <div className="clock"><div className="lapno">{lapText} <small>{lap === 0 ? `${now.distance} laps` : `of ${now.distance}`}</small></div>
    <div><input type="range" min={from} max={to} value={lap} aria-label="Lap" aria-valuetext={lap === 0 ? 'Before the start' : `Lap ${lap} of ${now.distance}, ${STATE[now.state].toLowerCase()}`} onChange={(e) => pick({ lap: +e.target.value })} />
      <div className="cautions" role="img" aria-label={'Cautions so far: ' + (bands.map((b) => `${b.kind} from lap ${b.a}`).join(', ') || 'none')}>{bands.map((b, i) => <i key={i} className={b.kind} style={{ left: `${place(b.a)}%`, width: `${Math.max(place(b.b) - place(b.a), 0.5)}%` }}>{b.b - b.a > (to - from) / 16 ? { SC: 'Safety car', VSC: 'VSC', RED: 'Red flag' }[b.kind] : ''}</i>)}<b style={{ left: `${place(lap)}%` }} /></div></div>
    <p className="note" role="status" data-state={now.state} style={{ gridColumn: '1 / -1' }}>{STATE[now.state]}{now.laps_to_go > 1 && lap > 0 ? `, ${now.laps_to_go} laps to go` : now.laps_to_go === 1 ? `${now.state === 'FINAL_LAP' ? '' : ', last lap'}, 1 lap to go` : ''}{lap > 0 && now.distance < d.timeline.scheduled ? `. Shortened from ${d.timeline.scheduled} laps${d.timeline.at_start < d.timeline.scheduled ? ' before the start' : ''}` : ''}</p>
    {play && <div className="bar" style={{ gridColumn: '1 / -1' }}><button onClick={() => { if (!on && lap >= to) pick({ lap: 1 }); set(!on) }}>{on ? 'Pause' : lap >= to ? 'Play again from lap 1' : 'Play'}</button><button disabled={lap <= from} onClick={() => pick({ lap: lap - 1 })}>Back one lap</button><button disabled={lap >= to} onClick={() => pick({ lap: lap + 1 })}>Forward one lap</button><button disabled={lap === 1} onClick={() => { set(false); pick({ lap: 1 }) }}>Restart</button></div>}
  </div>
}

type Before = { grid: { code: string; driver: string; constructor: string; grid: number | null }[]; forecast: { win: (number | null)[]; podium: (number | null)[] } | null }
function BeforeRace({ sel }: { sel: Sel }) {
  const { data: b, error } = useApi<Before>(`/races/${sel.season}/${sel.round}/before`)
  if (!b) return <State error={error} what="Loading the grid" />
  return <Panel title="The grid" kind={b.forecast ? ['measured', 'predicted'] : 'measured'} note={b.forecast ? 'Forecast made on the grid from earlier races. It is a different model from the one that runs during the race.' : 'There is no forecast from before the start in this copy.'}>
    <div className="scroll"><table><thead><tr><th>Driver</th><th className="l">Team</th><th>Grid</th>{b.forecast && <><th className="l">Win</th><th>Podium</th></>}</tr></thead><tbody>{b.grid.map((r, i) => <tr key={r.code}><td>{r.driver}</td><td className="l">{r.constructor}</td><td>{r.grid ?? 'pit lane'}</td>{b.forecast && <><td><Prob v={b.forecast.win[i] ?? 0} /></td><td>{b.forecast.podium[i] == null ? '–' : pct(b.forecast.podium[i]!)}</td></>}</tr>)}</tbody></table></div></Panel>
}

type Result = { distance: number; scheduled: number; changed: string[]; note: string; results: { position: number; classified: boolean; code: string; driver: string; constructor: string; grid: number; laps: number; status: string; points: number; road: number | null }[] }
function OfficialResult({ sel }: { sel: Sel }) {
  const { data: r, error } = useApi<Result>(`/races/${sel.season}/${sel.round}/result`)
  if (!r) return <State error={error} what="Loading the official result" />
  return <Panel title="Official result" kind="measured" note={`${r.changed.length ? `${r.changed.join(', ')} finished in another place on the road. ` : ''}${r.note}`}>
    <div className="scroll"><table id="result"><thead><tr><th>Driver</th><th className="l">Team</th><th>Laps</th><th>Grid</th><th>On the road</th><th>Points</th><th className="l">Status</th></tr></thead><tbody>{r.results.map((x) => <tr key={x.code}><td>{x.classified ? `${x.position}.` : '–'} {x.driver}</td><td className="l">{x.constructor}</td><td>{x.laps}</td><td>{x.grid || 'pit lane'}</td><td>{x.road ?? '–'}</td><td>{x.points}</td><td className="l">{x.status}</td></tr>)}</tbody></table></div></Panel>
}

export function RaceView({ races, sel, pick, toStrategy }: { races: RaceItem[]; sel: Sel; pick: (p: Partial<Sel>) => void; toStrategy: () => void }) {
  const { data: d, error } = useApi<RaceData>(`/races/${sel.season}/${sel.round}`)
  const range: [number, number] = d ? lapRange(d.timeline, 'replay') : [1, 1]
  const lap = within(sel.lap, range), t = lap - 1
  const f = d?.forecast
  const colours = useMemo(() => (f && d ? Object.fromEntries(contenders(f.win, lap, COLOURS.length).flatMap((i, k) => (i == null ? [] : [[d.codes[i], COLOURS[k]]]))) : {}) as Record<string, string>, [d, f, lap])
  const head = <div className="bar"><RacePicker races={races} sel={sel} pick={pick} /><a className="note" href={`/api/v1/export/laps.csv?season=${sel.season}&rd=${sel.round}`}>Download lap data as CSV</a></div>
  if (!d) return <>{head}<State error={error} what="Loading the race" /></>
  const clock = <section className="panel"><Clock key={`${sel.season}/${sel.round}`} d={d} lap={lap} range={range} pick={pick} play /></section>
  if (lap === 0) return <>{head}{clock}<BeforeRace sel={sel} /></>
  if (lap === range[1]) return <>{head}{clock}<OfficialResult sel={sel} /></>
  const code = d.codes.includes(sel.code) ? sel.code : d.codes[d.order[t].indexOf(1)]
  const i = d.codes.indexOf(code)
  const rows = d.codes.map((c, j) => ({ c, j, r: d.entrants.find((r) => r.code === c)! })).sort((a, b) => d.order[t][a.j] - d.order[t][b.j])
  const shown = Object.keys(colours).includes(code) || !f ? Object.keys(colours) : [...Object.keys(colours), code]
  const series: Series[] = f ? shown.map((c) => ({ name: c, color: colours[c] ?? 'var(--ink)', points: f.win.slice(0, lap).map((r, k) => [k + 1, r[d.codes.indexOf(c)]]) })) : []
  const wx = d.weather.filter((w) => w.date <= d.cuts[t]).at(-1)
  const log = d.messages.filter((m) => m.date <= d.cuts[t] && m.date > -60 && m.flag !== 'BLUE').slice(-40).reverse()
  const late = new Set(d.untimed.filter(([k]) => k === lap).map(([, c]) => c))
  const person = d.entrants.find((r) => r.code === code)!
  return <>{head}{clock}
    <div className="race">
      <Panel title={`Running order after lap ${lap}`} kind={f ? ['measured', 'predicted'] : 'measured'} note={`Rebuilt from archived lap times, as known 30 seconds after the leader crossed the line. Each gap is from that car's last completed lap.${f ? '' : ' There are no forecasts for 2023, because those races only trained the model.'}`}>
        <div className="scroll"><table><thead><tr><th>Driver</th><th>Gap</th>{d.stints.length > 0 && <th>Tyre</th>}<th>{d.stints.length ? 'Tyre age' : 'Laps since stop'}</th>{f && <th className="l">Win</th>}</tr></thead><tbody>
          {rows.map(({ c, j, r }) => { const s = tyreAt(d, c, lap); const go = d.alive[t][j]; return <tr key={c} className={'pick' + (c === code ? ' on' : '') + (go ? '' : ' out')} onClick={() => pick({ code: c })}>
            <td><span className="soft" style={{ display: 'inline-block', width: '2.2ch' }}>{go ? d.order[t][j] : ''}</span> <span className="chip" style={{ background: r.team_colour ? '#' + r.team_colour : 'var(--line)' }} /><button className="code" aria-pressed={c === code} title={r.driver}>{c}</button></td>
            <td>{!go ? (late.has(c) ? 'no lap yet' : 'out') : d.order[t][j] === 1 ? 'leader' : '+' + d.gap[t][j].toFixed(1)}</td>{d.stints.length > 0 && <td>{s && go ? <Tyre c={s.compound} /> : ''}</td>}<td>{go ? d.tyre_age[t][j] : ''}</td>{f && <td>{go && <Prob v={f.win[t][j]} />}</td>}</tr> })}
        </tbody></table></div>
      </Panel>
      <div className="stack">
        {f && <Panel title="Win probability by lap" kind="predicted" note={<>Select a lap on the chart to jump to it. {f.model}.</>}><Lines series={series} x={[1, Math.max(2, d.timeline.rows[lap].distance)]} y={[0, 1]} height={300} xLabel="Lap" format={pct} label="Win probability by lap for the main contenders" cursor={lap} onPick={(x) => pick({ lap: within(Math.round(x), range) })} ends /></Panel>}
        {f && <Driver d={d} i={i} t={t} sel={{ ...sel, lap, code }} name={person.driver} team={person.constructor} toStrategy={() => { pick({ code, lap }); toStrategy() }} />}
        <div className="cols">
          <Panel title="Race control" kind="measured">{log.length ? <div className="log">{log.map((m, k) => <div key={k}><span className="soft">{m.lap_number ? 'L' + m.lap_number : ''}</span><span>{(m.message.charAt(0) + m.message.slice(1).toLowerCase()).replace(/\((\w{3})\)/g, (s) => s.toUpperCase()).replace(/\bfia\b/gi, 'FIA')}</span></div>)}</div> : <p className="note">{d.messages.length ? 'No messages yet.' : 'Race control messages have not been downloaded for this race. See Data.'}</p>}</Panel>
          <Panel title="Weather" kind="measured">{wx ? <div className="facts"><div><b>{wx.track_temperature.toFixed(0)} °C</b><span>track</span></div><div><b>{wx.air_temperature.toFixed(0)} °C</b><span>air</span></div><div><b>{wx.rainfall ? 'Rain' : 'Dry'}</b><span>at the sensor</span></div></div> : <p className="note">Weather has not been downloaded for this race. See Data.</p>}</Panel>
        </div>
        <LapCompare sel={sel} codes={rows.map((r) => r.c)} code={code} lap={lap} />
      </div>
    </div>
  </>
}

function Driver({ d, i, t, sel, name, team, toStrategy }: { d: RaceData; i: number; t: number; sel: Sel; name: string; team: string; toStrategy: () => void }) {
  const f = d.forecast!, can = sel.season >= 2025 && sel.lap >= 2 && d.alive[t][i]
  const { data: e, error } = useApi<Explain>(can ? `/races/${sel.season}/${sel.round}/explain?code=${sel.code}&lap=${sel.lap}&back=3` : null)
  if (!d.alive[t][i]) return <Panel title={name}><p>{d.untimed.some(([k, c]) => k === t + 1 && c === sel.code) ? 'No finished lap yet, so there is no forecast for this car.' : 'Out of the race.'}</p></Panel>
  const top = e ? Math.max(0.02, ...e.effects.map((x) => Math.abs(x.effect))) : 1
  const a = e?.measured.before, b = e?.measured.after
  const facts = a && b ? [a.position !== b.position && `P${a.position} to P${b.position}`, a.stops !== b.stops && 'made a pit stop', Math.abs(a.gap - b.gap) > 0.3 && `gap to leader ${a.gap.toFixed(1)} s to ${b.gap.toFixed(1)} s`].filter(Boolean) : []
  return <Panel title={`${name}, ${team}`} kind="predicted" note={e?.note}>
    <div className="facts"><div><b>{pct(f.win[t][i])}</b><span>win</span></div><div><b>{pct(f.podium[t][i])}</b><span>podium</span></div><div><b>{pct(f.points[t][i])}</b><span>top ten</span></div><div><b>{f.position[t][i].toFixed(1)}</b><span>expected finish</span></div><div><b>{pct(f.pit[t][i])}</b><span>pits next lap</span></div><div><b>{pct(f.baseline_win[t][i])}</b><span>win, simple baseline</span></div></div>
    {can && (e ? <><h3>What moved the win forecast since lap {e.since}: {pct(e.before)} to {pct(e.after)}</h3>{facts.length > 0 && <p className="soft">On track: {facts.join(', ')}.</p>}
      {e.effects.map((x) => <div className="effect" key={x.group}><span>{x.group}</span><span className="axis"><i style={{ background: 'var(--predicted)', ...(x.effect >= 0 ? { left: '50%' } : { right: '50%' }), width: `${(50 * Math.abs(x.effect)) / top}%` }} /></span><span>{signed(100 * x.effect, 1)} pts</span></div>)}</> : <State error={error} what="Working out what changed" />)}
    {d.stints.length > 0 && <div><button onClick={toStrategy}>Compare strategies from here</button></div>}
  </Panel>
}

type LapRow = { lap: number; time: number | null; s1: number | null; s2: number | null; s3: number | null; pit_out: boolean | null }
function LapCompare({ sel, codes, code, lap }: { sel: Sel; codes: string[]; code: string; lap: number }) {
  const [rival, setRival] = useState('')
  const other = codes.includes(rival) && rival !== code ? rival : codes.find((c) => c !== code)!
  const { data, error } = useApi<Record<string, LapRow[]>>(`/races/${sel.season}/${sel.round}/laps?codes=${code},${other}`)
  const rows = data && data[code] && data[other] ? data[code].flatMap((a) => { const b = data[other].find((x) => x.lap === a.lap); return b && a.lap <= lap ? [{ a, b }] : [] }) : []
  let total = 0
  const gap: [number, number | null][] = rows.map(({ a, b }) => { if (a.time != null && b.time != null) total += a.time - b.time; return [a.lap, +total.toFixed(3)] })
  const now = rows.at(-1)
  return <Panel title={`${code} against ${other}`} kind="measured" note="Cumulative lap time difference. Above zero means more time spent on track. Missing lap times are skipped.">
    <div className="bar"><Pick label="Compare with" value={other} options={codes.filter((c) => c !== code).map((c) => [c, c])} onChange={setRival} /></div>
    {!data ? <State error={error} what="Loading laps" /> : rows.length < 2 ? <p className="note">Move forward a few laps to compare them.</p> : <><Lines series={[{ name: `${code} minus ${other}`, color: 'var(--measured)', points: gap }]} x={[1, Math.max(2, lap)]} height={190} xLabel="Lap" format={(v) => signed(v, 1) + ' s'} label={`Cumulative time difference between ${code} and ${other}`} zero />
      {now && <div className="scroll"><table><thead><tr><th>Lap {now.a.lap}</th><th>Sector 1</th><th>Sector 2</th><th>Sector 3</th><th>Lap time</th></tr></thead><tbody>{([[code, now.a], [other, now.b]] as const).map(([c, r]) => <tr key={c}><td>{c}</td>{[r.s1, r.s2, r.s3].map((s, k) => <td key={k}>{s?.toFixed(3) ?? '–'}</td>)}<td>{lapTime(r.time)}</td></tr>)}</tbody></table></div>}</>}
  </Panel>
}
