import { useState } from 'react'
import { COLOURS, Legend, Lines, Panel, Pick, State, lapTime, useApi, venue, type Series } from './ui'

type Options = { circuits: { id: string; name: string; laps: number }[]; max_laps: number; rule: string }
type Input = { name: string; value: number; unit: string; kind: string; source: string }
type Key = 'time_s' | 'fuel_kg' | 'engine_mj' | 'deployed_mj' | 'recharge_mj' | 'mguk_brake_mj' | 'friction_brake_mj' | 'soc_min_mj' | 'soc_end_mj' | 'soc_max_mj' | 'tyre_front_max_c' | 'tyre_rear_max_c' | 'disc_front_max_c' | 'disc_rear_max_c' | 'battery_max_c' | 'grip_front' | 'grip_rear'
type Run = {
  circuit: string; era: string; planned: number; finished: boolean; why: string | null; stops: number[]; fuel_start_kg: number; total_s: number; fastest_s: number; lap: number[]; columns: Record<Key, number[]>
  shares_mj: Record<string, number>; speed: Record<string, number[]>; distance: number[]; checks: { ok: boolean }; limits: { soc_mj: number; recharge_mj: number; curve: string; active_aero: boolean }
  line: { length_m: number; official_length_m: number; line?: string }; car: Input[]; car_note: string; body: Input[]; limitations: string[]
}
const LOST: Record<string, string> = { drag: 'Air drag', discs_front: 'Front brake discs', discs_rear: 'Rear brake discs', mguk_wheel: 'Recovered by the motor while braking', cornering: 'Tyres sliding sideways', tyre_slip: 'Tyres slipping along the road', rolling: 'Rolling resistance', driveline: 'Gearbox and shafts' }
const clock = (s: number) => `${Math.floor(s / 3600)}:${String(Math.floor((s % 3600) / 60)).padStart(2, '0')}:${String(Math.floor(s % 60)).padStart(2, '0')}`

/** A whole race of the engineering model, lap by lap. Nothing here is measured. */
export function StintView() {
  const options = useApi<Options>('/engineering/race/options')
  const [circuit, setCircuit] = useState('monaco'), [era, setEra] = useState('2026'), [laps, setLaps] = useState(0), [stop, setStop] = useState(-1), [width, setWidth] = useState(3)
  const rule = options.data?.circuits.find((c) => c.id === circuit)?.laps, total = laps || rule || 0, at = stop < 0 ? Math.round(total / 2) : Math.min(stop, total - 1)
  const { data: d, error } = useApi<Run>(total ? `/engineering/race?circuit=${circuit}&era=${era}&laps=${total}&stops=${at || ''}&half_width=${width}` : null)
  if (!options.data) return <State error={options.error} what="Loading the circuits" />
  return <>
    <div className="bar">
      <Pick label="Circuit" value={circuit} options={options.data.circuits.map((c) => [c.id, venue(c.id)] as [string, string]).sort((a, b) => a[1].localeCompare(b[1]))} onChange={(v) => { setCircuit(v); setLaps(0); setStop(-1) }} />
      <Pick label="Rules" value={era} options={[['2026', '2026 hybrid rules'], ['2025', '2025 hybrid rules']]} onChange={setEra} />
      <Pick label="Distance" value={laps} options={[[0, `Race distance, ${rule} laps`], ...[44, 90, 100, 150].map((n) => [n, `${n} laps, test`] as [number, string])]} onChange={(v) => { setLaps(+v); setStop(-1) }} />
      <Pick label="Tyre change" value={stop} options={[[-1, 'At half distance'], [0, 'None'], [Math.round(total / 4), `After lap ${Math.round(total / 4)}`], [Math.round((3 * total) / 4), `After lap ${Math.round((3 * total) / 4)}`]]} onChange={(v) => setStop(+v)} />
      <Pick label="Usable road each side of the outline" value={width} options={[[0, 'None, on the outline'], [1.5, '1.5 m'], [3, '3 m, default'], [4.5, '4.5 m']]} onChange={(v) => setWidth(+v)} />
    </div>
    {!d ? <State error={error} what="Driving the whole race. This takes a few seconds" /> : <Result d={d} />}
  </>
}

function Result({ d }: { d: Run }) {
  if (!d.lap.length) return <State error={d.why ?? 'No lap was finished.'} />
  const c = d.columns, last = d.lap.length - 1, end = Math.max(2, d.lap[last])
  const line = (name: string, k: Key, i: number, dash = false): Series => ({ name, color: COLOURS[i], dash, points: d.lap.map((l, j) => [l, c[k][j]]) })
  const flat = (name: string, v: number): Series => ({ name, color: 'var(--soft)', dash: true, points: [[1, v], [end, v]] })
  const chart = (title: string, series: Series[], digits: number, note: string, zero = false) => <Panel title={title} kind="simulated" note={note}>{series.length > 1 && <Legend series={series} />}<Lines series={series} x={[1, end]} height={230} xLabel="Lap" format={(v) => v.toFixed(digits)} label={`${title}, by lap`} zero={zero} /></Panel>
  const lost = Object.entries(d.shares_mj).sort((a, b) => b[1] - a[1]), all = lost.reduce((s, x) => s + x[1], 0)
  const laps = Object.keys(d.speed).map(Number).sort((a, b) => a - b), length = d.distance[d.distance.length - 1]
  // Lap 1 starts from rest and a stop adds time. Both would flatten the rest of the curve.
  const pace: Series = { name: 'Lap time', color: COLOURS[0], points: d.lap.map((l, j) => [l, l === 1 || d.stops.includes(l) || d.stops.includes(l - 1) ? null : c.time_s[j]]) }
  return <>
    <Panel title={d.finished ? `${d.planned} laps of ${venue(d.circuit)} in ${clock(d.total_s)}` : `${d.why}. ${last + 1} of ${d.planned} laps were finished`} kind="simulated" note={`One generic car alone on an estimated line. ${d.limitations[0]} ${d.limitations[4]}`}>
      <div className="facts"><div><b>{lapTime(d.fastest_s)}</b><span>fastest lap</span></div><div><b>{d.fuel_start_kg.toFixed(0)} kg</b><span>fuel at the start</span></div><div><b>{c.fuel_kg[last].toFixed(1)} kg</b><span>fuel left</span></div><div><b>{Math.max(...c.disc_front_max_c).toFixed(0)} °C</b><span>hottest front discs</span></div><div><b>{Math.min(...c.soc_min_mj).toFixed(1)} to {Math.max(...c.soc_max_mj).toFixed(1)} MJ</b><span>battery charge used, limit {d.limits.soc_mj} MJ</span></div></div>
      {!d.checks.ok && <p style={{ color: 'var(--alert)' }}>This run broke one of its own checks on energy, charge, grip or temperature. Do not use it.</p>}
    </Panel>
    <div className="cols">
      {last > 0 && chart('Lap time, s', [pace], 1, `Fuel burn makes the car faster and tyre wear makes it slower. The first lap${d.stops.length ? ' and the laps into and out of the stop are' : ' is'} left out of the line.`)}
      {chart('Fuel, kg', [line('Fuel at the end of the lap', 'fuel_kg', 0)], 0, 'The tank is filled for the distance plus 1 kg. The driver never saves fuel.', true)}
      {chart('Electric energy per lap, MJ', [line('Used', 'deployed_mj', 0), line('Recharged', 'recharge_mj', 1), flat('Recharge limit', d.limits.recharge_mj)], 1, d.limits.curve === 'rev1' ? 'The special 2026 power curve for Monaco is applied: full power to 200 km/h, none from 300 km/h.' : d.limits.active_aero ? 'The wings open on straights of three seconds or more. The real zones are not in this project.' : 'The motor obeys the power limit of the chosen rules.', true)}
      {chart('Battery charge, MJ', [line('Highest in the lap', 'soc_max_mj', 0), line('At the line', 'soc_end_mj', 1), line('Lowest in the lap', 'soc_min_mj', 2)], 1, `The rules allow a swing of ${d.limits.soc_mj} MJ. The run may not leave it.`, true)}
      {chart('Highest tyre and battery temperature, °C', [line('Front tyres', 'tyre_front_max_c', 0), line('Rear tyres', 'tyre_rear_max_c', 1), line('Battery', 'battery_max_c', 2)], 0, 'From assumed heat capacity and cooling. No measurement exists, so trust the direction and not the value.')}
      {chart('Highest brake disc temperature, °C', [line('Front discs', 'disc_front_max_c', 0), line('Rear discs', 'disc_rear_max_c', 1)], 0, 'Also assumed. The motor takes part of the rear braking, so the rear discs stay cooler.')}
      <Panel title="Speed around the lap, km/h" kind="simulated"><Legend series={laps.map((l, i) => ({ name: `Lap ${l}`, color: COLOURS[i], points: [] }))} /><Lines series={laps.map((l, i) => ({ name: `Lap ${l}`, color: COLOURS[i], dash: i > 0, points: d.speed[l].map((v, j) => [d.distance[j], v]) }))} x={[0, length]} height={230} xLabel="Distance in metres" xFormat={(v) => String(Math.round(v))} format={(v) => v.toFixed(0)} label="Speed along the lap for an early and the last lap" /></Panel>
      <Panel title="Where the energy went" kind="simulated" note="Work at the crankshaft and the electric motor over the whole race, and what it turned into."><div className="scroll"><table><thead><tr><th>Loss</th><th>MJ</th><th>Share</th></tr></thead><tbody>{lost.map(([k, v]) => <tr key={k}><td>{LOST[k] ?? k}</td><td>{v.toFixed(0)}</td><td>{((100 * v) / all).toFixed(0)}%</td></tr>)}</tbody></table></div></Panel>
    </div>
    <Panel title="Every lap in numbers" kind="simulated"><div className="scroll" style={{ maxHeight: 340, overflowY: 'auto' }}><table aria-label="Every lap in numbers"><thead><tr><th>Lap</th><th>Time</th><th>Fuel, kg</th><th>Engine, MJ</th><th>Motor, MJ</th><th>Recharge, MJ</th><th>Charge, MJ</th><th>Front tyres, °C</th><th>Rear tyres, °C</th><th>Front discs, °C</th><th>Battery, °C</th><th>Rear grip</th></tr></thead><tbody>{d.lap.map((l, j) => <tr key={l}><td>{l}{d.stops.includes(l) ? ', stop' : ''}</td><td>{lapTime(c.time_s[j])}</td><td>{c.fuel_kg[j].toFixed(1)}</td><td>{c.engine_mj[j].toFixed(1)}</td><td>{c.deployed_mj[j].toFixed(2)}</td><td>{c.recharge_mj[j].toFixed(2)}</td><td>{c.soc_end_mj[j].toFixed(2)}</td><td>{c.tyre_front_max_c[j].toFixed(0)}</td><td>{c.tyre_rear_max_c[j].toFixed(0)}</td><td>{c.disc_front_max_c[j].toFixed(0)}</td><td>{c.battery_max_c[j].toFixed(0)}</td><td>{(100 * c.grip_rear[j]).toFixed(1)}%</td></tr>)}</tbody></table></div></Panel>
    <div className="cols">
      <Panel title="What is assumed" note={d.car_note}><ul style={{ margin: 0, paddingLeft: 18 }}>{d.limitations.map((t) => <li key={t}>{t}</li>)}</ul><p className="soft">Line: {d.line.line ?? 'the public outline itself'}. {d.line.length_m.toFixed(0)} m, official {d.line.official_length_m} m.</p></Panel>
      <Panel title="Every input and its basis"><div className="scroll" style={{ maxHeight: 300, overflowY: 'auto' }}><table><thead><tr><th>Input</th><th>Value</th><th className="l">Basis</th></tr></thead><tbody>{[...d.car, ...d.body].map((p) => <tr key={p.name} title={p.source}><td>{p.name.replace(/_/g, ' ')}</td><td>{+p.value.toPrecision(4)} {p.unit === '-' ? '' : p.unit}</td><td className="l">{p.kind}</td></tr>)}</tbody></table></div></Panel>
    </div>
  </>
}
