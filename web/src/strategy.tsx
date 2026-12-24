import { useState } from 'react'
import { Clock, RacePicker, useRace } from './clock'
import { running, type RaceData, type RaceItem } from './data'
import { lapRange, within } from './laps'
import type { Sel } from './player'
import { clock, useClock } from './store'
import { COLOURS, Lines, Legend, Panel, Pick, State, Tyre, pct, signed, useApi, venue, type Series } from './ui'

type Stop = { lap: number; compound: string }
type Advice = { plans: { stops: Stop[]; delta_s: number; low_s: number; high_s: number; best_share: number }[]; window: { lap: number; loss_s: number }[]; tyre: string; tyre_age: number; pit_loss_s: number; pit_loss_caution_s: number; cars_passed_if_stop_now: number; wear_source: string; wear: Record<string, { per_lap_s: number }>; caution_per_lap: number; assumptions: string[]; laps_to_go: number; actual?: Stop[] }
const describe = (s: Stop[]) => (s.length ? s.map((x) => `lap ${x.lap}, ${x.compound.toLowerCase()}`).join('; then ') : 'No more stops')

/** The advice for one car from one lap. It is worked out only while the replay rests: the server simulates every plan again for each lap. */
export function useAdvice(d: RaceData | undefined, sel: Sel, reveal = false) {
  const { playing } = useClock(), range: [number, number] = d ? lapRange(d.timeline, 'forecast') : [1, 1], lap = within(sel.lap, range), ok = !!d?.stints.length
  const live = d ? running(d, lap).filter((i) => d.alive[lap - 1][i]).map((i) => d.codes[i]) : [], code = live.includes(sel.code) ? sel.code : live[0]
  return { range, lap, ok, live, code, playing, ...useApi<Advice>(d && ok && code && !playing ? `/strategy?season=${sel.season}&rd=${sel.round}&lap=${lap}&code=${code}${reveal ? '&reveal=true' : ''}` : null, undefined, { wait: 200, slot: 'strategy' }) }
}
const NOTHING = <p>Tyre compounds have not been downloaded for this race. COLLECT.cmd fetches the missing 2023 and 2024 records.</p>
const PAUSED = <p className="note">The replay is running. Pause it to simulate the plans from this lap.</p>

const Plans = ({ a, code }: { a: Advice; code: string }) => {
  const span = Math.max(...a.plans.map((p) => p.high_s), 1), low = Math.min(0, ...a.plans.map((p) => p.low_s)), place = (v: number) => `${(100 * (v - low)) / (span - low)}%`
  return <><div className="facts"><div><b><Tyre c={a.tyre} /> {a.tyre_age} laps</b><span>current tyre</span></div><div><b>{a.pit_loss_s.toFixed(1)} s</b><span>cost of a stop here</span></div><div><b>{a.pit_loss_caution_s.toFixed(1)} s</b><span>typical cost under caution</span></div><div><b>{a.cars_passed_if_stop_now}</b><span>places lost by stopping now</span></div></div>
    <div className="scroll"><table aria-label={`Plans for ${code}`}><thead><tr><th>Plan</th><th className="l" style={{ width: '38%' }}>Extra race time, 80% range</th><th>Average</th><th>Fastest in</th></tr></thead><tbody>
      {a.plans.map((p, k) => <tr key={k}><td>{describe(p.stops)}</td><td><div style={{ position: 'relative', height: 14, minWidth: 130 }}><i style={{ position: 'absolute', left: place(0), top: 0, bottom: 0, width: 1, background: 'var(--soft)' }} />{k > 0 && <i style={{ position: 'absolute', left: place(p.low_s), width: `calc(${place(p.high_s)} - ${place(p.low_s)})`, top: 6, height: 2, background: 'var(--simulated)' }} />}<i style={{ position: 'absolute', left: `calc(${place(p.delta_s)} - 5px)`, top: 2, width: 10, height: 10, borderRadius: 5, background: 'var(--simulated)' }} /></div></td><td>{k ? signed(p.delta_s, 1) + ' s' : 'reference'}</td><td>{pct(p.best_share)} of runs</td></tr>)}</tbody></table></div>
    {a.laps_to_go === 1 && <p>One lap is left. There is no useful stop any more.</p>}</>
}
const best = (a: Advice, code: string) => (a.plans[0].stops.length ? `Best simulated plan for ${code}: ${describe(a.plans[0].stops)}` : `Best simulated plan for ${code}: stay out to the finish`)
/** The panel for the side by side page. */
export function Advised({ d, sel }: { d: RaceData; sel: Sel }) {
  const { ok, playing, data: a, code, error, again } = useAdvice(d, sel)
  return !ok ? NOTHING : playing ? PAUSED : !a?.plans[0] ? <State error={error} what="Simulating strategies" again={again} /> : <><h3>{best(a, code)}</h3><Plans a={a} code={code} /></>
}

export function StrategyView({ races }: { races: RaceItem[] }) {
  const { sel } = useClock(), { d, r, error: failed, again: reload } = useRace(sel)
  const [shown, show] = useState(''), here = `${sel.season}/${sel.round}/${sel.lap}/${sel.code}`
  const { range, ok, live, code, playing, data: a, error, again } = useAdvice(d, sel, shown === here)
  return <>
    <div className="bar"><RacePicker races={races} sel={sel} />{d && <Pick label="Driver" value={code} options={live.map((c) => [c, c])} onChange={(v) => clock.pick({ code: v })} />}</div>
    {!d ? <State error={failed} what="Loading the race" again={reload} /> : <>
      <Clock key={`${sel.season}/${sel.round}`} d={d} r={r} range={range} car={d.codes.indexOf(code)} />
      {!ok ? <Panel title="No tyre data for this race">{NOTHING}</Panel> : playing ? <Panel title="Plans" kind="simulated">{PAUSED}</Panel> : !a?.plans[0] ? <State error={error} what="Simulating strategies" again={again} /> : <>
        <Panel title={best(a, code)} kind={a.actual ? ['simulated', 'measured'] : 'simulated'} note={`Tyre wear source: ${a.wear_source.replace(/^[a-z_]+(?= \d)/, venue)}. It uses only races held before this one.`}>
          <Plans a={a} code={code} />
          {a.actual ? <p>Measured: {code} then did this: {a.actual.length ? describe(a.actual) : 'no further tyre change'}.</p> : <div><button onClick={() => show(here)}>Show what {code} did next</button></div>}
        </Panel>
        <div className="cols">
          {a.window.length > 1 && <Panel title="Cost of moving the first stop" kind="simulated"><Lines series={[{ name: 'Time lost', color: 'var(--simulated)', points: a.window.map((w) => [w.lap, w.loss_s]) }]} x={[a.window[0].lap, a.window.at(-1)!.lap]} height={220} xLabel="First stop on lap" format={(v) => v.toFixed(1) + ' s'} label="Time lost by moving the first stop" zero /></Panel>}
          <Panel title="What this leaves out"><ul style={{ margin: 0, paddingLeft: 18 }}>{a.assumptions.map((x) => <li key={x}>{x}</li>)}</ul></Panel>
        </div></>}
    </>}
  </>
}

type Tyres = { curves: { season: number; round: number; circuit: string; residual_pct: number; trend_s: number; tyres: Record<string, { laps: number; wear_s: number; se_s: number; offset_s: number }> }[]; pit_loss: { circuit: string; caution: boolean; median: number; stops: number }[] }
const INK: Record<string, string> = { SOFT: '#f0686a', MEDIUM: '#f5cf47', HARD: '#f1f5f7' }
type Vs = { mean: number; low: number; high: number }
type Age = { ages: number[]; curves: Record<string, { races: number; laps: number; loss: number[]; low: number[]; high: number[] }>; stops: Record<string, { stops: number; median_gain: number; error: { curve: number; straight_line: number; same_for_all: number }; curve_vs_straight: Vs }>; pace: Record<string, { windows: number; error: { no_change: number; model: number; model_without_wear: number }; model_vs_no_change: Vs; wear_adds: Vs }> }
export const TyresView = () => <div className="stack"><AgePanels /><RacePanels /></div>

function AgePanels() {
  const { data: d, error } = useApi<Age>('/tyres/age')
  if (!d) return <State error={error} what="Loading the tyre study" />
  const series: Series[] = Object.entries(d.curves).map(([name, c], i) => ({ name: `${name}, ${c.races} races`, color: COLOURS[i], points: d.ages.map((a, k) => [a, c.loss[k]] as [number, number]).filter(([a]) => a <= 45) }))
  const base = d.curves['2023 and 2024'], range = (v: Vs) => <>{signed(v.mean, 3)} <span className="soft">({signed(v.low, 3)} to {signed(v.high, 3)})</span></>
  return <div className="cols">
    <Panel title="Tyres lose most of their pace early, then level off" kind="estimated" note="Pace lost against a new set, in percent of lap time. It compares cars on the same lap with tyres of different age, so fuel and track changes cancel out. Three separate periods give nearly the same curve. Drivers pit when a set fades, so very old sets are the ones that lasted."><Legend series={series} /><Lines series={series} x={[0, 45]} height={280} xLabel="Laps since the stop" format={(v) => v.toFixed(1) + '%'} label="Pace lost by tyre age" zero />
      <div className="scroll"><table><thead><tr><th>Tyre age</th><th>Pace lost, 2023 and 2024</th><th>95% range</th></tr></thead><tbody>{[3, 5, 7, 9].map((k) => <tr key={k}><td>{Math.round(d.ages[k])} laps</td><td>{base.loss[k].toFixed(2)}%</td><td>{base.low[k].toFixed(2)} to {base.high[k].toFixed(2)}%</td></tr>)}</tbody></table></div></Panel>
    <div className="stack"><Panel title="What does a stop gain?" kind="estimated" note="Average miss in percent of lap time, over the three laps before and after a stop, against cars that stayed out. Curves come from earlier seasons only. Assuming the same gain for every stop is just as good."><div className="scroll"><table><thead><tr><th>Season</th><th>Typical gain</th><th>Measured curve</th><th>Straight line</th><th>Same for all</th></tr></thead><tbody>{Object.entries(d.stops).map(([y, s]) => <tr key={y}><td>{y}</td><td>{Math.abs(s.median_gain).toFixed(1)}%</td><td>{s.error.curve.toFixed(3)}</td><td>{s.error.straight_line.toFixed(3)}</td><td>{s.error.same_for_all.toFixed(3)}</td></tr>)}</tbody></table></div></Panel>
      <Panel title="Pace three to five laps ahead" kind="predicted" note="Average miss in percent of lap time. The model now beats no change in all three seasons, because it expects a car to return to its usual pace. Tyre wear itself adds nothing measurable this far ahead. 2025 and 2026 had already been used by version 5."><div className="scroll"><table><thead><tr><th>Season</th><th>Model</th><th>No change</th><th>Difference</th></tr></thead><tbody>{Object.entries(d.pace).map(([y, p]) => <tr key={y}><td>{y}</td><td>{p.error.model.toFixed(3)}</td><td>{p.error.no_change.toFixed(3)}</td><td>{range(p.model_vs_no_change)}</td></tr>)}</tbody></table></div></Panel></div>
  </div>
}

function RacePanels() {
  const { data, error } = useApi<Tyres>('/tyres')
  const [k, setK] = useState('')
  if (!data) return <State error={error} what="Fitting tyre models to every race" />
  const list = [...data.curves].reverse()
  const c = list.find((x) => `${x.season}-${x.round}` === k) ?? list.find((x) => Object.values(x.tyres).filter((t) => t.laps >= 60).length === 3) ?? list[0]
  const used = Object.entries(c.tyres).filter(([, t]) => t.laps >= 60)
  const series: Series[] = used.map(([n, t]) => ({ name: n[0] + n.slice(1).toLowerCase(), color: INK[n], points: Array.from({ length: 31 }, (_, a) => [a, t.offset_s + t.wear_s * a]) }))
  const green = data.pit_loss.filter((p) => !p.caution && p.stops >= 10).sort((a, b) => a.median - b.median), most = Math.max(...green.map((g) => g.median))
  return <div className="cols">
    <Panel title="Tyre pace by age" kind="estimated" note="Fitted to clean green laps with driver and lap number held constant. Zero is a new medium. Fuel burn and track improvement cannot be separated, so both sit in the per-lap trend. Compounds with under 60 laps are hidden.">
      <Pick label="Race" value={`${c.season}-${c.round}`} options={list.map((x) => [`${x.season}-${x.round}`, `${venue(x.circuit)} ${x.season}`])} onChange={setK} />
      <Lines series={series} x={[0, 30]} height={280} xLabel="Tyre age in laps" format={(v) => signed(v, 1) + ' s'} label="Fitted lap time by tyre age and compound" zero /><Legend series={series} />
      <div className="scroll"><table><thead><tr><th>Compound</th><th>Average wear per lap</th><th>Standard error</th><th>Laps used</th></tr></thead><tbody>{used.map(([n, t]) => <tr key={n}><td><Tyre c={n} /> {n[0] + n.slice(1).toLowerCase()}</td><td>{signed(t.wear_s, 3)} s</td><td>{t.se_s.toFixed(3)} s</td><td>{t.laps}</td></tr>)}</tbody></table></div>
      <p className="note">Fuel and track trend: {signed(c.trend_s, 3)} s per lap.</p>
    </Panel>
    <Panel title="Time lost by a pit stop" kind="estimated" note="Median extra time over the in-lap and out-lap on green laps, 2023 to 2026. It includes slow stops and time penalties served in the pits.">
      <div className="scroll"><table><thead><tr><th>Circuit</th><th className="l" style={{ width: '50%' }}>Median loss</th><th>Stops</th></tr></thead><tbody>{green.map((g) => <tr key={g.circuit}><td>{venue(g.circuit)}</td><td><div className="prob" style={{ gridTemplateColumns: '1fr 7ch' }}><span><i style={{ width: `${(100 * g.median) / most}%`, background: 'var(--estimated)' }} /></span>{g.median.toFixed(1)} s</div></td><td>{g.stops}</td></tr>)}</tbody></table></div>
    </Panel>
  </div>
}
