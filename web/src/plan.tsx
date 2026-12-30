import { Lines, Panel, Pick, State, Tyre, pct, signed, useApi } from './ui'
import { lapRange, within } from './laps'
import { Clock, RacePicker, useRace } from './clock'
import type { RaceItem } from './data'
import { clock, useClock } from './store'

type Stop = { lap: number; compound: string }
type Plan = { stops: Stop[]; delta_s: number; low_s: number; high_s: number; quickest_share: number; place: number; place_low: number; place_high: number }
type Advice = { refused: string | null; plans?: Plan[]; no_window?: string | null; impossible?: string; close_call?: boolean; step?: { stop: boolean; compound: string | null; better_by_s: number; forced: boolean } | null; window?: { lap: number; loss_s: number }[]; if_caution?: { first: number; last: number; compound: string }[]; red_flag?: { compound: string | null; gain_s: number | null } | null; warnings?: string[]; rules?: { compounds: number; sets: number; longest_life: number | null; special: boolean }; inputs?: { pit_loss_s: number; pit_loss_caution_s: number; wear_s_per_lap: Record<string, number>; fuel_and_track_s_per_lap: number; races_learned_from: number } }
type Gain = { gain_s: number; low_s: number; high_s: number; ahead: number }
type Answer = { code: string; lap: number; total: number; laps_to_go: number; position: number; tyre: { compound: string; age: number } | null; advice: Advice
  forecast: { laps_that_allow_a_stop: number; within: { laps: number; counted: number; chance: number }[]; seen_in_training: boolean; next_compound: { chances: Record<string, number>; stops_learned_from: number } | null; life: { low: number | null; median: number | null; high: number | null } | null; refused: string[] }
  pit: { refused?: string; loss_s: number; low_s: number; high_s: number; under_caution: boolean; place_after: number; best: number; worst: number }
  neighbours: { refused: string | null; pairs: { rival: string; side: string; gap_s: number; first: string; teammates: boolean; answer_after: Record<string, Gain> }[] }
  evidence: Record<'forecast' | 'advice' | 'neighbours', string[]>; limits: string[] }

const low = (c: string) => c.toLowerCase()
const describe = (s: Stop[]) => (s.length ? s.map((x) => `lap ${x.lap} ${low(x.compound)}`).join(', ') : 'No more stops')
const between = (a: number, b: number) => (a === b ? `${a}` : `${a} to ${b}`)
const More = ({ title, rows }: { title: string; rows: string[] }) => <details><summary>{title}</summary><ul style={{ margin: '6px 0 0', paddingLeft: 18, fontSize: '.9rem' }}>{rows.map((r) => <li key={r}>{r}</li>)}</ul></details>

function headline(a: Answer) {
  const { advice: v, code } = a
  if (v.refused) return 'No advice for this moment'
  if (v.red_flag?.compound) return `Advice for ${code}: fit ${low(v.red_flag.compound)} tyres while the race is stopped`
  if (v.impossible) return `${code} can no longer meet the tyre rules`
  if (!v.step) return 'No stop is possible any more'
  if (v.step.stop) return `Advice for ${code}: stop next lap for ${low(v.step.compound!)} tyres`
  return v.no_window ? `Advice for ${code}: stay out to the flag` : `Advice for ${code}: stay out for now`
}

export function PlanView({ races }: { races: RaceItem[] }) {
  const { sel, playing } = useClock(), { d, r, error: failed, again } = useRace(sel)
  const range: [number, number] = d ? lapRange(d.timeline, 'forecast') : [1, 1], lap = within(sel.lap, range)
  const live = d ? d.codes.filter((_, j) => d.alive[lap - 1][j]).sort((a, b) => d.order[lap - 1][d.codes.indexOf(a)] - d.order[lap - 1][d.codes.indexOf(b)]) : []
  const code = live.includes(sel.code) ? sel.code : live[0]
  const { data: a, error } = useApi<Answer>(d && code && !playing ? `/plan/${sel.season}/${sel.round}?lap=${lap}&code=${code}` : null, undefined, { wait: 200, slot: 'plan' })
  return <>
    <div className="bar"><RacePicker races={races} sel={sel} />{d && <Pick label="Driver" value={code} options={live.map((c) => [c, c])} onChange={(v) => clock.pick({ code: v })} />}</div>
    {!d ? <State error={failed} what="Loading the race" again={again} /> : <>
      <Clock key={`${sel.season}/${sel.round}`} d={d} r={r} range={range} car={d.codes.indexOf(code)} />
      {playing ? <Panel title="The plan" kind="simulated"><p className="note">The replay is running. Pause it to work out the plan from this lap.</p></Panel> : !a ? <State error={error} what="Working out the plan" /> : <>
        <div className="cols"><Should a={a} /><Will a={a} /></div>
        <div className="cols"><Out a={a} /><Near a={a} /></div>
        <Panel title="What this leaves out"><ul style={{ margin: 0, paddingLeft: 18 }}>{a.limits.map((x) => <li key={x}>{x}</li>)}</ul></Panel></>}
    </>}
  </>
}

/** The advice: what the car should do. */
function Should({ a }: { a: Answer }) {
  const v = a.advice, plans = (v.plans ?? []).slice(0, 3), w = v.window ?? [], near = w.filter((x) => x.loss_s <= 1)
  return <Panel title={headline(a)} kind="simulated">
    {v.refused ? <p>{v.refused}</p> : <>
      {v.no_window && <p>{v.red_flag?.compound ? 'After that: ' : ''}{v.no_window}</p>}{v.impossible && <p>{v.impossible}</p>}
      {v.step && !v.no_window && <p>{v.step.forced ? 'The tyre rules leave no other choice.' : v.step.stop ? `Waiting a lap longer costs ${v.step.better_by_s.toFixed(1)} s on average.` : `Stopping next lap would cost ${v.step.better_by_s.toFixed(1)} s more on average.`}</p>}
      {v.close_call && <p>The best plans are close. Uncertain tyre wear could turn the order around.</p>}
      {near.length > 0 && !v.no_window && <p>Useful window: lap {between(near[0].lap, near.at(-1)!.lap)}, within one second of the best.</p>}
      {(v.if_caution?.length ?? 0) > 0 && <p>If a safety car comes, stop {v.if_caution!.map((c) => `on lap ${between(c.first, c.last)} for ${low(c.compound)}`).join(', or ')}.</p>}
      {v.red_flag && <p>The race is stopped. Changing tyres now costs no time. {v.red_flag.compound ? `Best choice: ${low(v.red_flag.compound)}${v.red_flag.gain_s != null ? `, ${v.red_flag.gain_s.toFixed(1)} s better than keeping the set` : ''}. The plans below start on that set.` : 'Keeping this set is still best.'}</p>}
      {v.rules?.special && <p>Special rule of this race: {v.rules.sets > 1 ? `at least ${v.rules.sets} sets of tyres.` : `no set may run more than ${v.rules.longest_life} laps.`} The archive confirms it.</p>}
      {v.warnings?.map((x) => <p key={x} style={{ color: 'var(--alert)' }}>{x}</p>)}
      <div className="scroll"><table><thead><tr><th>Plan fixed now</th><th>Extra time</th><th>80% range</th><th>Quickest in</th><th>Average finish</th></tr></thead><tbody>
        {plans.map((p, k) => <tr key={k}><td>{describe(p.stops)}</td><td>{k ? `${signed(p.delta_s, 1)} s` : 'best'}</td><td>{k ? `${signed(p.low_s, 1)} to ${signed(p.high_s, 1)} s` : '–'}</td><td>{pct(p.quickest_share)}</td><td>{p.place.toFixed(1)} <span className="soft">({between(p.place_low, p.place_high)})</span></td></tr>)}</tbody></table></div>
      {w.length > 2 && plans[0].stops.length > 0 && <Lines series={[{ name: 'Time lost', color: 'var(--simulated)', points: w.map((x) => [x.lap, x.loss_s]) }]} x={[w[0].lap, w.at(-1)!.lap]} height={170} xLabel="First stop on lap" format={(x) => x.toFixed(0) + ' s'} label="Time lost by moving the first stop" zero />}
      {v.inputs && <p className="note">Estimated from {v.inputs.races_learned_from} earlier races: a stop costs {v.inputs.pit_loss_s.toFixed(1)} s, or {v.inputs.pit_loss_caution_s.toFixed(1)} s under caution. Wear per lap: {Object.entries(v.inputs.wear_s_per_lap).map(([c, s]) => `${low(c)} ${s.toFixed(3)} s`).join(', ')}. Fuel and track together: {signed(v.inputs.fuel_and_track_s_per_lap, 3)} s per lap. Fuel load is never observed.</p>}</>}
    <More title="How good is this advice?" rows={a.evidence.advice} />
  </Panel>
}

/** The forecast: what the team will probably do. */
function Will({ a }: { a: Answer }) {
  const f = a.forecast, five = f.within.find((x) => x.laps === 5)!, life = f.life, n = f.next_compound
  return <Panel title={f.laps_that_allow_a_stop ? `What the team will probably do: ${pct(five.chance)} chance of a stop within ${five.counted} lap${five.counted === 1 ? '' : 's'}` : 'What the team will probably do: finish the race'} kind="predicted" note={f.seen_in_training ? 'This race was part of the training data, so the forecast looks better here than it is.' : undefined}>
    {a.tyre && <p>Measured: position {a.position}, on <Tyre c={a.tyre.compound} /> {low(a.tyre.compound)} tyres with {a.tyre.age} laps.</p>}
    {f.laps_that_allow_a_stop > 0 && <div className="scroll"><table><thead><tr><th>Stop within</th><th className="l" style={{ width: '60%' }}>Chance</th></tr></thead><tbody>{f.within.filter((x, i, all) => !i || x.counted > all[i - 1].counted).map((x) => <tr key={x.laps}><td>{x.counted} lap{x.counted === 1 ? '' : 's'}</td><td><div className="prob"><span><i style={{ width: `${100 * x.chance}%` }} /></span>{pct(x.chance)}</div></td></tr>)}</tbody></table></div>}
    {n && <p>If it stops soon, the next set is {Object.entries(n.chances).sort((x, y) => y[1] - x[1]).map(([c, p]) => `${low(c)} ${pct(p)}`).join(', ')}. Learned from {n.stops_learned_from} earlier stops.</p>}
    {life && <p>{life.median == null ? 'Most sets like this one stay on until the flag.' : `Half of all sets like this one come off within ${life.median} more laps.`}{life.low != null && ` One in ten comes off within ${life.low}.`} This is how long teams use a set, not when it fails.</p>}
    {f.refused.map((x) => <p key={x} className="soft">{x}</p>)}
    <More title="How good is this forecast?" rows={a.evidence.forecast} />
  </Panel>
}

function Out({ a }: { a: Answer }) {
  const p = a.pit
  return <Panel title="After a stop next lap" kind={p.refused ? undefined : 'estimated'} note={p.refused ? undefined : 'From the gaps at this moment. Whether the car then gets stuck in traffic could not be forecast better than by a fixed share, so it is not shown.'}>
    {p.refused ? <p>{p.refused}</p> : <div className="facts"><div><b>{p.loss_s.toFixed(1)} s</b><span>cost of the stop{p.under_caution ? ' under caution' : ''}, mostly {p.low_s.toFixed(0)} to {p.high_s.toFixed(0)}</span></div><div><b>P{a.position}</b><span>now, measured</span></div><div><b>P{p.place_after}</b><span>on return, mostly {between(p.best, p.worst)}</span></div></div>}
  </Panel>
}

function Near({ a }: { a: Answer }) {
  const n = a.neighbours
  return <Panel title="What if one of two cars stops first?" kind={n.pairs.length ? 'estimated' : undefined}>
    {n.refused && <p>{n.refused}</p>}
    {n.pairs.length > 0 && <div className="scroll"><table><thead><tr><th>Who stops first</th><th>Gap</th><th>The other answers</th><th>Gain</th><th>80% range</th><th>Ahead afterwards</th></tr></thead><tbody>
      {n.pairs.flatMap((p) => Object.entries(p.answer_after).map(([k, g]) => <tr key={p.rival + k}><td>{p.first}{p.side === 'ahead' ? ` against ${p.rival} ahead` : ` against ${a.code}`}{p.teammates ? ', teammates' : ''}</td><td>{p.gap_s.toFixed(1)} s</td><td>{k} lap{k === '1' ? '' : 's'} later</td><td>{signed(g.gain_s, 1)} s</td><td>{signed(g.low_s, 0)} to {signed(g.high_s, 0)} s</td><td>{pct(g.ahead)}</td></tr>))}</tbody></table></div>}
    <More title="Where do these numbers come from?" rows={a.evidence.neighbours} />
  </Panel>
}
