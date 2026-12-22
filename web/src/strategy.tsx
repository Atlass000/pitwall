import { useState } from 'react'
import { Lines, Legend, Panel, Pick, State, Tyre, pct, signed, useApi, venue, type Series } from './ui'
import { Clock, RacePicker, type RaceData, type RaceItem, type Sel } from './race'

type Stop = { lap: number; compound: string }
type Advice = { plans: { stops: Stop[]; delta_s: number; low_s: number; high_s: number; best_share: number }[]; window: { lap: number; loss_s: number }[]; tyre: string; tyre_age: number; pit_loss_s: number; pit_loss_caution_s: number; cars_passed_if_stop_now: number; wear_source: string; wear: Record<string, { per_lap_s: number }>; caution_per_lap: number; assumptions: string[]; actual: Stop[] }
const describe = (s: Stop[]) => (s.length ? s.map((x) => `lap ${x.lap}, ${x.compound.toLowerCase()}`).join('; then ') : 'No more stops')

export function StrategyView({ races, sel, pick }: { races: RaceItem[]; sel: Sel; pick: (p: Partial<Sel>) => void }) {
  const race = useApi<RaceData>(`/races/${sel.season}/${sel.round}`)
  const d = race.data, ok = !!d?.stints.length
  const lap = d ? Math.min(Math.max(1, sel.lap), d.cuts.length) : 1
  const live = d ? d.codes.filter((_, j) => d.alive[lap - 1][j]).sort((a, b) => d.order[lap - 1][d.codes.indexOf(a)] - d.order[lap - 1][d.codes.indexOf(b)]) : []
  const code = live.includes(sel.code) ? sel.code : live[0]
  const { data: a, error } = useApi<Advice>(d && ok ? `/strategy?season=${sel.season}&rd=${sel.round}&lap=${lap}&code=${code}` : null)
  const best = a?.plans[0], span = a ? Math.max(...a.plans.map((p) => p.high_s), 1) : 1, low = a ? Math.min(0, ...a.plans.map((p) => p.low_s)) : 0
  const place = (v: number) => `${(100 * (v - low)) / (span - low)}%`
  return <>
    <div className="bar"><RacePicker races={races} sel={sel} pick={pick} />{d && <Pick label="Driver" value={code} options={live.map((c) => [c, c])} onChange={(v) => pick({ code: v })} />}</div>
    {!d ? <State error={race.error} what="Loading the race" /> : <>
      <section className="panel"><Clock d={d} lap={lap} pick={pick} /></section>
      {!ok ? <Panel title="No tyre data for this race"><p>Tyre compounds have not been downloaded for this race. COLLECT.cmd fetches the missing 2023 and 2024 records.</p></Panel> : !a || !best ? <State error={error} what="Simulating strategies" /> : <>
        <Panel title={best.stops.length ? `Best simulated plan for ${code}: ${describe(best.stops)}` : `Best simulated plan for ${code}: stay out to the finish`} kind="simulated" note={`Tyre wear source: ${a.wear_source.replace(/^[a-z_]+(?= \d)/, venue)}. It uses only races held before this one.`}>
          <div className="facts"><div><b><Tyre c={a.tyre} /> {a.tyre_age} laps</b><span>current tyre</span></div><div><b>{a.pit_loss_s.toFixed(1)} s</b><span>cost of a stop here</span></div><div><b>{a.pit_loss_caution_s.toFixed(1)} s</b><span>typical cost under caution</span></div><div><b>{a.cars_passed_if_stop_now}</b><span>places lost by stopping now</span></div></div>
          <div className="scroll"><table><thead><tr><th>Plan</th><th className="l" style={{ width: '38%' }}>Extra race time, 80% range</th><th>Average</th><th>Fastest in</th></tr></thead><tbody>
            {a.plans.map((p, k) => <tr key={k}><td>{describe(p.stops)}</td><td><div style={{ position: 'relative', height: 14, minWidth: 130 }}><i style={{ position: 'absolute', left: place(0), top: 0, bottom: 0, width: 1, background: 'var(--soft)' }} />{k > 0 && <i style={{ position: 'absolute', left: place(p.low_s), width: `calc(${place(p.high_s)} - ${place(p.low_s)})`, top: 6, height: 2, background: 'var(--simulated)' }} />}<i style={{ position: 'absolute', left: `calc(${place(p.delta_s)} - 5px)`, top: 2, width: 10, height: 10, borderRadius: 5, background: 'var(--simulated)' }} /></div></td><td>{k ? signed(p.delta_s, 1) + ' s' : 'reference'}</td><td>{pct(p.best_share)} of runs</td></tr>)}</tbody></table></div>
          <p>What {code} actually did next: {a.actual.length ? describe(a.actual) : 'no further tyre change'}.</p>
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
export function TyresView() {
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
      <div className="scroll"><table><thead><tr><th>Compound</th><th>Wear per lap</th><th>Standard error</th><th>Laps used</th></tr></thead><tbody>{used.map(([n, t]) => <tr key={n}><td><Tyre c={n} /> {n[0] + n.slice(1).toLowerCase()}</td><td>{signed(t.wear_s, 3)} s</td><td>{t.se_s.toFixed(3)} s</td><td>{t.laps}</td></tr>)}</tbody></table></div>
      <p className="note">Fuel and track trend: {signed(c.trend_s, 3)} s per lap.</p>
    </Panel>
    <Panel title="Time lost by a pit stop" kind="measured" note="Median extra time over the in-lap and out-lap on green laps, 2023 to 2026. It includes slow stops and time penalties served in the pits.">
      <div className="scroll"><table><thead><tr><th>Circuit</th><th className="l" style={{ width: '50%' }}>Median loss</th><th>Stops</th></tr></thead><tbody>{green.map((g) => <tr key={g.circuit}><td>{venue(g.circuit)}</td><td><div className="prob" style={{ gridTemplateColumns: '1fr 7ch' }}><span><i style={{ width: `${(100 * g.median) / most}%`, background: 'var(--measured)' }} /></span>{g.median.toFixed(1)} s</div></td><td>{g.stops}</td></tr>)}</tbody></table></div>
    </Panel>
  </div>
}
