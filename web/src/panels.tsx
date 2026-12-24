import { Fragment, memo, useMemo, useState } from 'react'
import { colour, doneBy, hue, row, running, slots, tyreAge, tyreAt, type Facts, type RaceData } from './data'
import { QUESTIONS, answer, type Moved, type Question } from './engineer'
import { laps } from './format'
import type { Sel } from './player'
import { clock, useClock } from './store'
import { Lines, Pick, Prob, State, Tag, Tyre, lapTime, pct, signed, useApi, type Series } from './ui'

/** The contents of the race panels. The replay page and the side by side page show the same ones, always for the lap they are given. */
type At = { d: RaceData; r?: Facts; lap: number; car: number }
type Fact = { position: number; gap: number; stops: number; since_stop: number; pace3: number }
type Explain = Moved & { measured: { before: Fact; after: Fact }; note: string }

export const Code = ({ d, car, on }: { d: RaceData; car: number; on: boolean }) => <><span className="chip" style={{ background: colour(d, car) }} /><button className="code" aria-pressed={on} title={d.entrants.find((e) => e.code === d.codes[car])?.driver}>{d.codes[car]}</button></>

export const Order = memo(function Order({ d, r, lap, car }: At) {
  const t = row(d, lap), f = d.forecast, late = new Set(d.untimed.filter(([k]) => k === lap).map(([, c]) => c)), sets = r?.tyres.some((x) => x.length)
  return <div className="scroll"><table><thead><tr><th>Driver</th><th>Gap</th>{sets && <th>Tyre</th>}{r && <th>{sets ? 'Tyre age' : 'Laps since stop'}</th>}{f && <th className="l">Win</th>}</tr></thead><tbody>
    {running(d, lap).map((i, k, all) => { const go = d.alive[t][i], s = tyreAt(r, i, lap), down = (j: number) => (r && j !== undefined && d.alive[t][j] ? r.down[t][j] : 0); return <Fragment key={i}>{go && k > 0 && down(i) > down(all[k - 1]) && <tr className="behind"><td colSpan={6}>{laps(down(i))} behind the leader</td></tr>}<tr className={'pick' + (i === car ? ' on' : '') + (go ? '' : ' out')} onClick={() => clock.pick({ code: d.codes[i] })}>
      <td><span className="soft rank">{go ? d.order[t][i] : ''}</span> <Code d={d} car={i} on={i === car} /></td>
      <td>{!go ? (late.has(d.codes[i]) ? 'no lap yet' : 'out') : d.order[t][i] === 1 ? 'leader' : d.gap[t][i] >= 300 ? 'over 300' : '+' + d.gap[t][i].toFixed(1)}</td>{sets && <td>{s && go ? <Tyre c={s.compound} /> : ''}</td>}{r && <td>{go ? tyreAge(d, r, i, lap) : ''}</td>}{f && <td>{go && <Prob v={f.win[t][i]} />}</td>}</tr></Fragment> })}
  </tbody></table></div>
})

export const WinChart = memo(function WinChart({ d, lap, car, tall = 300, view }: { d: RaceData; lap: number; car: number; tall?: number; view: [number, number] | null }) {
  const f = d.forecast, upto = Math.min(lap, d.cuts.length), total = d.timeline.rows[upto].distance
  const series = useMemo<Series[]>(() => {
    if (!f) return []
    const top = slots(d, upto).filter((i) => i != null)
    return (top.includes(car) ? top : [...top, car]).map((i) => ({ name: d.codes[i], color: hue(d, upto, i), points: f.win.slice(0, upto).map((r, k) => [k + 1, r[i]] as [number, number]) }))
  }, [d, f, upto, car])
  if (!f) return <p className="note">There are no forecasts for 2023. Those races only trained the model.</p>
  if (!lap) return <p className="note">The forecast begins when the leader has finished lap 1.</p>
  return <Lines series={series} x={view ?? [1, Math.max(2, total)]} y={[0, 1]} height={tall} xLabel="Lap" format={pct} label="Win probability by lap for the main contenders" cursor={upto} onPick={(x) => clock.pick({ lap: Math.round(x) })} ends />
})

/** What the model reacted to. It is asked only while the replay rests, because each answer runs the model several times. */
export function useMoved({ d, lap, car, sel, playing }: At & { sel: Sel; playing: boolean }) {
  const can = sel.season >= 2025 && lap >= 2 && lap <= d.cuts.length && d.alive[row(d, lap)][car] && !!d.forecast
  return { can, ...useApi<Explain>(can && !playing ? `/races/${sel.season}/${sel.round}/explain?code=${d.codes[car]}&lap=${lap}&back=3` : null, undefined, { wait: 200, slot: 'explain' }) }
}

export function Driver({ d, r, lap, car, sel, playing, toStrategy }: At & { sel: Sel; playing: boolean; toStrategy: () => void }) {
  const f = d.forecast!, t = row(d, lap), code = d.codes[car], { can, data: e, error, again } = useMoved({ d, lap, car, sel, playing })
  if (!d.alive[t][car]) return <p>{d.untimed.some(([k, c]) => k === lap && c === code) ? 'No finished lap yet, so there is no forecast for this car.' : 'Out of the race.'}</p>
  const top = e ? Math.max(0.02, ...e.effects.map((x) => Math.abs(x.effect))) : 1, a = e?.measured.before, b = e?.measured.after
  const facts = a && b ? [a.position !== b.position && `P${a.position} to P${b.position}`, a.stops !== b.stops && 'made a pit stop', Math.abs(a.gap - b.gap) > 0.3 && `gap to leader ${a.gap.toFixed(1)} s to ${b.gap.toFixed(1)} s`].filter(Boolean) : []
  return <>
    <div className="facts"><div><b>{pct(f.win[t][car])}</b><span>win</span></div><div><b>{pct(f.podium[t][car])}</b><span>podium</span></div><div><b>{pct(f.points[t][car])}</b><span>top ten</span></div><div><b>{f.position[t][car].toFixed(1)}</b><span>expected finish</span></div><div><b>{pct(f.pit[t][car])}</b><span>pits next lap</span></div><div><b>{pct(f.baseline_win[t][car])}</b><span>win, simple baseline</span></div></div>
    {can && <div className="moved">{playing ? <p className="note">Pause the replay to see what moved the win forecast.</p> : e ? <><h3>What moved the win forecast since lap {e.since}: {pct(e.before)} to {pct(e.after)}</h3>{facts.length > 0 && <p className="soft">On track: {facts.join(', ')}.</p>}
      {e.effects.map((x) => <div className="effect" key={x.group}><span>{x.group}</span><span className="axis"><i style={{ background: 'var(--predicted)', ...(x.effect >= 0 ? { left: '50%' } : { right: '50%' }), width: `${(50 * Math.abs(x.effect)) / top}%` }} /></span><span>{signed(100 * x.effect, 1)} pts</span></div>)}<p className="note">{e.note}</p></> : <State error={error} what="Working out what changed" again={again} />}</div>}
    {r?.tyres[car].length ? <div><button onClick={toStrategy}>Compare strategies from here</button></div> : null}
  </>
}

export function Engineer({ d, r, lap, car, sel, playing }: At & { sel: Sel; playing: boolean }) {
  const [q, ask] = useState<Question>('stand'), code = d.codes[car], { can, data: moved } = useMoved({ d, lap: q === 'moved' ? lap : 0, car, sel, playing })
  const ready = r && lap >= 1 && lap <= d.cuts.length, lines = useMemo(() => (ready ? answer(q, d, r, lap, code, moved) : []), [q, d, r, lap, code, moved, ready])
  return <div className="engineer">
    <div className="bar" role="group" aria-label="Questions">{(Object.keys(QUESTIONS) as Question[]).map((k) => <button key={k} aria-pressed={k === q} onClick={() => ask(k)}>{QUESTIONS[k]}</button>)}</div>
    {!ready ? <p className="note">{lap < 1 ? 'The answers begin when the leader has finished lap 1.' : lap > d.cuts.length ? 'The race is over. The answers are about a race under way.' : 'Loading what was known at each lap…'}</p> : <ul aria-live={playing ? 'off' : 'polite'}>{lines.map((x) => <li key={x.text}>{x.text}<span className="note"><Tag kind={x.label} /> {x.from}</span></li>)}{can && playing && <li className="note">Pause the replay to see which inputs moved it.</li>}</ul>}
  </div>
}

const tidy = (m: string) => (m.charAt(0) + m.slice(1).toLowerCase()).replace(/\((\w{3})\)/g, (s) => s.toUpperCase()).replace(/\bfia\b/gi, 'FIA')
export function Control({ d, lap }: { d: RaceData; lap: number }) {
  const now = d.timeline.rows[lap].at ?? 0, log = d.messages.filter((m) => m.date <= now && m.date > -60 && m.flag !== 'BLUE').slice(-40).reverse()
  if (!log.length) return <p className="note">{d.timeline.messages ? 'No messages yet.' : 'Race control messages have not been downloaded for this race. See Data.'}</p>
  return <div className="log" tabIndex={0} data-scroll role="region" aria-label="Race control messages, newest first">{log.map((m, k) => <div key={k}><span className="soft">{m.lap_number ? 'L' + m.lap_number : ''}</span><span>{tidy(m.message)}</span></div>)}</div>
}
export function Weather({ d, lap }: { d: RaceData; lap: number }) {
  const now = d.timeline.rows[lap].at ?? 0, w = d.weather.filter((x) => x.date <= now).at(-1)
  if (!w) return <p className="note">{d.weather.length ? 'No reading yet.' : 'Weather has not been downloaded for this race. See Data.'}</p>
  return <div className="facts"><div><b>{w.track_temperature.toFixed(0)} °C</b><span>track</span></div><div><b>{w.air_temperature.toFixed(0)} °C</b><span>air</span></div><div><b>{w.rainfall ? 'Rain' : 'Dry'}</b><span>at the sensor</span></div></div>
}

export type LapRow = { lap: number; time: number | null; s1: number | null; s2: number | null; s3: number | null; pit_out: boolean | null }
/** The chosen driver and another one, on the laps both had finished by now. */
export function usePair({ d, r, lap, car, sel }: At & { sel: Sel }) {
  const { rival } = useClock(), order = running(d, lap || 1).map((i) => d.codes[i]), code = d.codes[car], other = order.includes(rival) && rival !== code ? rival : order.find((c) => c !== code)!
  const { data, error, again } = useApi<Record<string, LapRow[]>>(`/races/${sel.season}/${sel.round}/laps?codes=${code},${other}`)
  const upto = r ? Math.min(doneBy(d, r, car, lap), doneBy(d, r, d.codes.indexOf(other), lap)) : 0
  const pairs = useMemo(() => { const b = new Map((data?.[other] ?? []).map((x) => [x.lap, x])); return (data?.[code] ?? []).flatMap((a) => { const x = b.get(a.lap); return x && a.lap <= upto ? [{ a, b: x }] : [] }) }, [data, code, other, upto])
  const pick = <div className="bar"><Pick label="Compare with" value={other} options={order.filter((c) => c !== code).map((c) => [c, c])} onChange={clock.rival} /></div>
  return { code, other, pairs, pick, wait: !data || !r ? <State error={error} what="Loading laps" again={again} /> : null }
}

export function Compare({ tall = 190, ...at }: At & { sel: Sel; tall?: number }) {
  const { code, other, pairs, pick, wait } = usePair(at), { view } = useClock(), now = pairs.at(-1)
  let total = 0
  const gap: [number, number | null][] = pairs.map(({ a, b }) => { if (a.time != null && b.time != null) total += a.time - b.time; return [a.lap, +total.toFixed(3)] })
  return <>{pick}
    {wait ?? (pairs.length < 2 ? <p className="note">Move forward a few laps to compare them.</p> : <><Lines series={[{ name: `${code} minus ${other}`, color: 'var(--measured)', points: gap }]} x={view ?? [1, Math.max(2, at.lap)]} height={tall} xLabel="Lap" format={(v) => signed(v, 1) + ' s'} label={`Cumulative time difference between ${code} and ${other}`} zero />
      {now && <div className="scroll"><table><thead><tr><th>Lap {now.a.lap}</th><th>Sector 1</th><th>Sector 2</th><th>Sector 3</th><th>Lap time</th></tr></thead><tbody>{([[code, now.a], [other, now.b]] as const).map(([c, x]) => <tr key={c}><td>{c}</td>{[x.s1, x.s2, x.s3].map((s, k) => <td key={k}>{s?.toFixed(3) ?? '–'}</td>)}<td>{lapTime(x.time)}</td></tr>)}</tbody></table></div>}</>)}</>
}

export type Before = { grid: { code: string; driver: string; constructor: string; grid: number | null }[]; forecast: { win: (number | null)[]; podium: (number | null)[] } | null }
export const useBefore = (sel: Sel, on = true) => useApi<Before>(on ? `/races/${sel.season}/${sel.round}/before` : null)
export function Grid({ sel }: { sel: Sel }) {
  const { data: b, error, again } = useBefore(sel)
  if (!b) return <State error={error} what="Loading the grid" again={again} />
  return <div className="scroll"><table><thead><tr><th>Driver</th><th className="l">Team</th><th>Grid</th>{b.forecast && <><th className="l">Win</th><th>Podium</th></>}</tr></thead><tbody>{b.grid.map((x, i) => <tr key={x.code}><td>{x.driver}</td><td className="l">{x.constructor}</td><td>{x.grid ?? 'pit lane'}</td>{b.forecast && <><td><Prob v={b.forecast.win[i] ?? 0} /></td><td>{b.forecast.podium[i] == null ? '–' : pct(b.forecast.podium[i]!)}</td></>}</tr>)}</tbody></table></div>
}

export type Result = { distance: number; scheduled: number; changed: string[]; note: string; results: { position: number; classified: boolean; code: string; driver: string; constructor: string; grid: number; laps: number; status: string; points: number; road: number | null; timed_laps: number }[] }
/** The classification is asked for only at the flag. */
export const useResult = (sel: Sel, flag: boolean) => useApi<Result>(flag ? `/races/${sel.season}/${sel.round}/result` : null)
export function Official({ r }: { r: Result }) {
  return <div className="scroll"><table id="result"><thead><tr><th>Driver</th><th className="l">Team</th><th>Laps</th><th>Grid</th><th>On the road</th><th>Points</th><th className="l">Status</th></tr></thead><tbody>{r.results.map((x) => <tr key={x.code}><td>{x.classified ? `${x.position}.` : '–'} {x.driver}</td><td className="l">{x.constructor}</td><td>{x.laps}</td><td>{x.grid || 'pit lane'}</td><td>{x.road ?? '–'}</td><td>{x.points}</td><td className="l">{x.status}</td></tr>)}</tbody></table></div>
}
