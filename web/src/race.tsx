import { useEffect, useMemo, useState } from 'react'
import { COLOURS, Lines, Panel, Pick, Prob, State, Tyre, lapTime, pct, signed, useApi, type Series } from './ui'

export type Sel = { season: number; round: number; lap: number; code: string }
export type RaceItem = { season: number; round: number; race: string; date: string; winner: string; forecast: boolean; circuit: string }
type Stint = { driver_number: number; lap_start: number; lap_end: number; compound: string; tyre_age_at_start: number }
export type RaceData = {
  race: string; date: string; distance: number; planned: number; codes: string[]; order: number[][]; gap: number[][]; alive: boolean[][]; stops: number[][]; tyre_age: number[][]; cuts: number[]
  results: { code: string; driver: string; constructor: string; driver_number: number; position: number; grid: number; status: string; points: number; classified: boolean; team_colour: string | null }[]
  stints: Stint[]; messages: { date: number; lap_number: number | null; category: string; flag: string | null; message: string }[]
  weather: { date: number; air_temperature: number; track_temperature: number; rainfall: number }[]; neutral: { kind: string; start: number; end: number | null }[]
  forecast: null | { model: string; win: number[][]; podium: number[][]; points: number[][]; position: number[][]; baseline_win: number[][]; pit: number[][] }
}
type Explain = { before: number; after: number; since: number; measured: { before: Fact; after: Fact }; effects: { group: string; effect: number }[]; note: string }
type Fact = { position: number; gap: number; stops: number; since_stop: number; pace3: number }

export const tyreAt = (d: RaceData, code: string, lap: number) => {
  const n = d.results.find((r) => r.code === code)?.driver_number
  return d.stints.filter((s) => s.driver_number === n && s.lap_start <= lap).at(-1)
}
export function RacePicker({ races, sel, pick }: { races: RaceItem[]; sel: Sel; pick: (p: Partial<Sel>) => void }) {
  return <><Pick label="Season" value={sel.season} options={[2026, 2025, 2024, 2023].map((s) => [s, String(s)])} onChange={(v) => pick({ season: +v, round: 1, lap: 1, code: '' })} />
    <Pick label="Race" value={sel.round} options={races.filter((r) => r.season === sel.season).map((r) => [r.round, `${r.round}. ${r.race}`])} onChange={(v) => pick({ round: +v, lap: 1, code: '' })} /></>
}

export type Timed = { distance: number; cuts: number[]; neutral: RaceData['neutral'] }
export function Clock({ d, lap, pick, play }: { d: Timed; lap: number; pick: (p: Partial<Sel>) => void; play?: boolean }) {
  const [on, set] = useState(false)
  const n = d.cuts.length
  useEffect(() => {
    if (!on) return
    if (lap >= n) { set(false); return }
    const t = setTimeout(() => pick({ lap: lap + 1 }), 650)
    return () => clearTimeout(t)
  }, [on, lap, n, pick])
  const at = (s: number) => { const i = d.cuts.findIndex((c) => c - 30 >= s); return i < 0 ? n : i }
  const bands = d.neutral.filter((b) => b.start <= d.cuts[lap - 1]).map((b) => ({ ...b, a: at(b.start), b: Math.min(lap, at(b.end ?? 1e9)) }))
  return <div className="clock"><div className="lapno">{lap} <small>of {d.distance}</small></div>
    <div><input type="range" min={1} max={n} value={lap} aria-label="Lap" onChange={(e) => pick({ lap: +e.target.value })} />
      <div className="cautions" role="img" aria-label={'Cautions so far: ' + (bands.map((b) => `${b.kind} from lap ${b.a}`).join(', ') || 'none')}>{bands.map((b, i) => <i key={i} className={b.kind} style={{ left: `${(100 * b.a) / n}%`, width: `${(100 * Math.max(b.b - b.a, 0.4)) / n}%` }}>{b.b - b.a > n / 16 ? { SC: 'Safety car', VSC: 'VSC', RED: 'Red flag' }[b.kind] : ''}</i>)}<b style={{ left: `${(100 * (lap - 1)) / Math.max(1, n - 1)}%` }} /></div></div>
    {play && <div className="bar" style={{ gridColumn: '1 / -1' }}><button onClick={() => set(!on)}>{on ? 'Pause' : 'Play'}</button><button onClick={() => pick({ lap: Math.max(1, lap - 1) })}>Back one lap</button><button onClick={() => pick({ lap: Math.min(n, lap + 1) })}>Forward one lap</button></div>}
  </div>
}

export function RaceView({ races, sel, pick, toStrategy }: { races: RaceItem[]; sel: Sel; pick: (p: Partial<Sel>) => void; toStrategy: () => void }) {
  const { data: d, error } = useApi<RaceData>(`/races/${sel.season}/${sel.round}`)
  const lap = d ? Math.min(Math.max(1, sel.lap), d.cuts.length) : 1, t = lap - 1
  const f = d?.forecast
  const code = d ? (d.codes.includes(sel.code) ? sel.code : d.codes[d.order[t].indexOf(1)]) : ''
  const colours = useMemo(() => {
    if (!f || !d) return {}
    const top = d.codes.map((c, i) => [c, Math.max(...f.win.map((r) => r[i]))] as const).sort((a, b) => b[1] - a[1]).slice(0, 6)
    return Object.fromEntries(top.map(([c], i) => [c, COLOURS[i]]))
  }, [d, f])
  const last = d && lap === d.cuts.length
  if (!d) return <><div className="bar"><RacePicker races={races} sel={sel} pick={pick} /></div><State error={error} what="Loading the race" /></>
  const i = d.codes.indexOf(code)
  const rows = d.codes.map((c, j) => ({ c, j, r: d.results.find((r) => r.code === c)! })).sort((a, b) => d.order[t][a.j] - d.order[t][b.j])
  const shown = Object.keys(colours).includes(code) || !f ? Object.keys(colours) : [...Object.keys(colours), code]
  const series: Series[] = f ? shown.map((c) => ({ name: c, color: colours[c] ?? 'var(--ink)', points: f.win.slice(0, lap).map((r, k) => [k + 1, r[d.codes.indexOf(c)]]) })) : []
  const wx = d.weather.filter((w) => w.date <= d.cuts[t]).at(-1)
  const log = d.messages.filter((m) => m.date <= d.cuts[t] && m.date > -60 && m.flag !== 'BLUE').slice(-40).reverse()
  const person = d.results.find((r) => r.code === code)!
  return <>
    <div className="bar"><RacePicker races={races} sel={sel} pick={pick} /><a className="note" href={`/api/v1/export/laps.csv?season=${sel.season}&rd=${sel.round}`}>Download lap data as CSV</a></div>
    <section className="panel"><Clock d={d} lap={lap} pick={pick} play /></section>
    <div className="race">
      <Panel title={`Running order after lap ${lap}`} kind={f ? ['measured', 'predicted'] : 'measured'} note={`Rebuilt from archived lap times, as known 30 seconds after the leader crossed the line. Each gap is from that car's last completed lap.${f ? '' : ' There are no forecasts for 2023, because those races only trained the model.'}`}>
        <div className="scroll"><table><thead><tr><th>Driver</th><th>Gap</th>{d.stints.length > 0 && <th>Tyre</th>}<th>{d.stints.length ? 'Tyre age' : 'Laps since stop'}</th>{f && <th className="l">Win</th>}</tr></thead><tbody>
          {rows.map(({ c, j, r }) => { const s = tyreAt(d, c, lap); const go = d.alive[t][j]; return <tr key={c} className={'pick' + (c === code ? ' on' : '') + (go ? '' : ' out')} onClick={() => pick({ code: c })}>
            <td><span className="soft" style={{ display: 'inline-block', width: '2.2ch' }}>{go ? d.order[t][j] : ''}</span> <span className="chip" style={{ background: r.team_colour ? '#' + r.team_colour : 'var(--line)' }} /><button className="code" aria-pressed={c === code} title={r.driver}>{c}</button></td>
            <td>{!go ? 'out' : d.order[t][j] === 1 ? 'leader' : '+' + d.gap[t][j].toFixed(1)}</td>{d.stints.length > 0 && <td>{s && go ? <Tyre c={s.compound} /> : ''}</td>}<td>{go ? d.tyre_age[t][j] : ''}</td>{f && <td>{go && <Prob v={f.win[t][j]} />}</td>}</tr> })}
        </tbody></table></div>
      </Panel>
      <div className="stack">
        {f && <Panel title="Win probability by lap" kind="predicted" note={<>Select a lap on the chart to jump to it. {f.model}.</>}><Lines series={series} x={[1, d.cuts.length]} y={[0, 1]} height={300} xLabel="Lap" format={pct} label="Win probability by lap for the main contenders" cursor={lap} onPick={(x) => pick({ lap: Math.min(d.cuts.length, Math.max(1, Math.round(x))) })} ends /></Panel>}
        {f && <Driver d={d} i={i} t={t} sel={{ ...sel, lap, code }} name={person.driver} team={person.constructor} toStrategy={() => { pick({ code, lap }); toStrategy() }} />}
        {last && <Panel title="Official result" kind="measured"><div className="scroll"><table><thead><tr><th>Driver</th><th className="l">Team</th><th>Grid</th><th>Points</th><th className="l">Status</th></tr></thead><tbody>{d.results.slice(0, 10).map((r) => <tr key={r.code}><td>{r.position}. {r.driver}</td><td className="l">{r.constructor}</td><td>{r.grid || 'pit lane'}</td><td>{r.points}</td><td className="l">{r.status}</td></tr>)}</tbody></table></div></Panel>}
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
  if (!d.alive[t][i]) return <Panel title={name}><p>Out of the race.</p></Panel>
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
