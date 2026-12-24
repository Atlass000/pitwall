import { useState } from 'react'
import { Clock, RacePicker, useRace } from './clock'
import type { RaceItem } from './data'
import { Range } from './history'
import { lapRange, within } from './laps'
import type { Sel } from './player'
import { clock, useClock } from './store'
import { COLOURS, Legend, Lines, Panel, Pick, State, pct, useApi } from './ui'

type Plan = { name: string; stops: number; place: number; low: number; high: number; win: number; podium: number; points: number; places: number[]; against_habits: number }
type Run = { code: string; lap: number; total: number; position: number; draws: number; plans: Plan[]; gap_to_leader: Record<string, [number, number | null][]>; laps_to_go: number; warnings: string[]; seen_in_training: boolean; assumptions: string[] }
type Vs = { mean: number; low: number; high: number; races_better: number; races: number }
type Report = { parameters: Record<string, number>; scores?: Record<string, Record<string, { nll: number; podium_brier: number; points_brier: number; late: number; vs_baseline: Vs }>>; pit_agent: { test_starts: number; results: Record<string, { mean_place: number; vs_fixed: Vs; vs_habits: Vs }> } | null; pit_model_v6: Record<string, { table: number; model: number; model_vs_table: Vs }> | null }

export function SimulatorView({ races }: { races: RaceItem[] }) {
  const { sel, playing } = useClock(), { d, r: facts, error, again } = useRace(sel), report = useApi<Report>('/simulator/report')
  const range: [number, number] = d ? lapRange(d.timeline, 'forecast') : [1, 1], lap = within(sel.lap, range), up = d ? d.codes.filter((_, i) => d.alive[lap - 1]?.[i]) : []
  const code = up.includes(sel.code) ? sel.code : up[0]
  const total = d ? d.timeline.rows[lap].distance : 2, open = total - lap > 1 // the last lap ends at the flag, so it has no stop
  const [one, setOne] = useState(0), [two, setTwo] = useState(0)
  const first = !open || one === -1 ? 0 : one > lap && one < total ? one : Math.min(total - 1, Math.round((lap + total) / 2)), second = first && two > first && two < total ? two : 0
  const run = useApi<Run>(d && code && !playing ? `/simulator/${sel.season}/${sel.round}?lap=${lap}&code=${code}&stops=${[first, second].filter(Boolean).join(',')}` : null, undefined, { wait: 200, slot: 'simulator' })
  const r = run.data // never an older answer: it may belong to another lap, driver or race
  const lines = r ? Object.entries(r.gap_to_leader).map(([name, points], i) => ({ name, color: COLOURS[i], points })) : []
  return <><div className="bar"><RacePicker races={races} sel={sel} />{code && <Pick label="Driver" value={code} options={up.map((c) => [c, c])} onChange={(v) => clock.pick({ code: v })} />}</div>
    {!d ? <State error={error} what="Loading the race" again={again} /> : <Clock key={`${sel.season}/${sel.round}`} d={d} r={facts} range={range} car={d.codes.indexOf(code)} />}
    {d && <div className="bar plan"><span className="soft">Your plan from lap {lap}</span>
      {!open && <span className="note" role="status">One lap to go. No stop is possible any more.</span>}
      {open && <label className="field">Stops<select aria-label="Stops" value={first ? 'yes' : 'no'} onChange={(e) => setOne(e.target.value === 'no' ? -1 : 0)}><option value="yes">Plan a stop</option><option value="no">Stay out to the flag</option></select></label>}
      {first > 0 && <><label className="field" style={{ width: 210 }}>First stop on lap {first}<input type="range" min={lap + 1} max={total - 1} value={first} onChange={(e) => setOne(+e.target.value)} /></label>
      <label className="field" style={{ width: 210 }}>{second ? `Second stop on lap ${second}` : 'No second stop'}<input type="range" min={first} max={total - 1} value={second || first} onChange={(e) => setTwo(+e.target.value)} /></label></>}</div>}
    {d && (playing ? <Panel title="Simulated finishes" kind="simulated"><p className="note">The replay is running. Pause it to simulate the race from this lap.</p></Panel> : !r ? <State error={run.error} what="Simulating the rest of the race" again={run.again} /> : <>
      <Panel title={`${r.code} from lap ${r.lap}, running in position ${r.position}`} kind="simulated" note={`${r.draws} simulated finishes per plan with the same luck for each. ${r.assumptions.join(' ')}${r.seen_in_training ? ' This race was part of the training data.' : ''}`}>
        {r.warnings.map((w) => <p key={w} style={{ color: 'var(--alert)' }}>{w}</p>)}
        <div className="scroll"><table><thead><tr><th>Plan</th><th>Stops left</th><th>Average finish</th><th>80% range</th><th>Win</th><th>Podium</th><th>Top ten</th><th>Against usual habits</th></tr></thead><tbody>{r.plans.map((p) => <tr key={p.name}><td>{p.name}</td><td>{p.stops.toFixed(1)}</td><td><b>{p.place.toFixed(1)}</b></td><td>{p.low} to {p.high}</td><td>{pct(p.win)}</td><td>{pct(p.podium)}</td><td>{pct(p.points)}</td><td>{p.name.startsWith('Usual') ? '–' : Math.abs(p.against_habits) < 0.05 ? 'same' : `${Math.abs(p.against_habits).toFixed(1)} places ${p.against_habits < 0 ? 'better' : 'worse'}`}</td></tr>)}</tbody></table></div>
        <Real key={`${sel.season}/${sel.round}`} sel={sel} code={r.code} /></Panel>
      <div className="cols"><Panel title="Gap to the leader, middle outcome" kind="simulated"><Legend series={lines} /><Lines series={lines} x={[Math.min(r.lap + 1, r.total - 1), r.total]} height={260} xLabel="Lap" format={(v) => `${v.toFixed(0)} s`} label="Simulated gap to the leader by lap" zero /></Panel>
        <Panel title="Where the car finishes" kind="simulated"><Places plans={r.plans} /></Panel></div></>)}
    {report.data && <Evidence r={report.data} />}{report.error && <State error={report.error} again={report.again} />}</>
}

function Places({ plans }: { plans: Plan[] }) {
  const n = plans[0].places.length, top = Math.max(...plans.flatMap((p) => p.places.map((v) => v / p.places.reduce((a, b) => a + b, 0))))
  return <div className="scroll"><table><thead><tr><th>Finish</th>{plans.map((p) => <th key={p.name} className="l">{p.name}</th>)}</tr></thead><tbody>{Array.from({ length: n }, (_, i) => i).filter((i) => plans.some((p) => p.places[i] > 0)).map((i) => <tr key={i}><td>{i + 1}</td>{plans.map((p, k) => { const v = p.places[i] / p.places.reduce((a, b) => a + b, 0); return <td key={p.name}><div className="prob"><span><i style={{ width: `${(100 * v) / top}%`, background: COLOURS[k] }} /></span>{pct(v)}</div></td> })}</tr>)}</tbody></table></div>
}

function Evidence({ r }: { r: Report }) {
  const p = r.parameters
  return <div className="cols">
    {r.pit_agent && <Panel title="Does the trained agent help?" kind="simulated" note={`Average finishing place over ${r.pit_agent.test_starts} starts in 14 races the agent never trained on. Lower is better. The agent lost to a rule with no learning at all. Real teams look poor here because the simulator draws their stops at random laps, which no real team does.`}><div className="scroll"><table><thead><tr><th>Strategy</th><th>Average finish</th><th>Against the best fixed stop</th></tr></thead><tbody>{Object.entries(r.pit_agent.results).map(([k, v]) => <tr key={k}><td>{k}</td><td>{v.mean_place.toFixed(2)}</td><td>{k === 'Best fixed stop lap' ? '–' : <Range v={v.vs_fixed} d={2} />}</td></tr>)}</tbody></table></div></Panel>}
    {r.scores && <Panel title="Can the simulator predict real winners?" kind="simulated" note="Log loss of win chances from real mid-race states, lower is better. The baseline uses only position, gap and laps left. 2024 shaped the design, and 2025 and 2026 were already used by version 5."><div className="scroll"><table><thead><tr><th>Races</th><th>Simulator</th><th>Baseline</th><th>Difference</th></tr></thead><tbody>{Object.entries(r.scores).map(([k, v]) => <tr key={k}><td>{k}</td><td>{v.Simulator.nll.toFixed(3)}</td><td>{v.RankGap.nll.toFixed(3)}</td><td><Range v={v.Simulator.vs_baseline} /></td></tr>)}</tbody></table></div></Panel>}
    {r.pit_model_v6 && <Panel title="Who stops on the next lap?" kind="predicted" note="Log loss, lower is better. The new model also sees which cars nearby have just stopped. It is the default since version 6."><div className="scroll"><table><thead><tr><th>Races</th><th>New model</th><th>Tyre-age table</th><th>Difference</th></tr></thead><tbody>{Object.entries(r.pit_model_v6).map(([k, v]) => <tr key={k}><td>{k}</td><td>{v.model.toFixed(4)}</td><td>{v.table.toFixed(4)}</td><td><Range v={v.model_vs_table} d={4} /></td></tr>)}</tbody></table></div></Panel>}
    <Panel title="What the simulator learned from 2023 and 2024" kind="estimated"><div className="facts"><div><b>{pct(p.pass_chance_equal_pace)}</b><span>chance per lap to pass a car of equal pace</span></div><div><b>{pct(p.pass_chance_half_percent_faster)}</b><span>when 0.5% faster</span></div><div><b>{p.pit_loss_s.toFixed(1)} s</b><span>typical cost of a stop</span></div><div><b>{p.pit_loss_caution_s.toFixed(1)} s</b><span>under a safety car</span></div><div><b>1 in {Math.round(1 / p.cautions_per_lap)}</b><span>laps starts a caution</span></div><div><b>1 in {Math.round(1 / p.retirement_per_lap)}</b><span>car laps ends in retirement</span></div></div></Panel></div>
}

/** The real finish lies in the future of the chosen lap, so it is loaded only when asked for. */
function Real({ sel, code }: { sel: Sel; code: string }) {
  const [on, set] = useState(false)
  const { data, error } = useApi<{ results: { code: string; position: number; status: string }[] }>(on ? `/races/${sel.season}/${sel.round}/result` : null)
  const r = data?.results.find((x) => x.code === code)
  return !on ? <div><button onClick={() => set(true)}>Show the real result</button></div> : r ? <p className="soft">Measured: in the real race {code} finished in position {r.position} ({r.status.toLowerCase()}). One result cannot prove a plan right or wrong.</p> : <State error={error} what="Loading the result" />
}
