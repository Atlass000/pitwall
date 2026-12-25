import { useState } from 'react'
import { Numbers, Panel, Pick, Scroll, State, pct, signed, useApi, useWidth, type Kind } from './ui'

type Score = { mate: number; mate_races: [number, number]; mate_pairs: [number, number]; meetings: number; pairs: number; top1: number; top1_races: [number, number]; chance: number; races: number }
type Share = { repeats: number; car_share: number | null; low: number; high: number; pairs: number; meetings: number }
type All = {
  kind: Kind; status: string; warning: string; seasons: number[]; meaning: Record<string, string>; features: Record<'pace' | 'style' | 'car', string[]>
  data: { rows: number; races: number; drivers: number; used_laps: number }
  choice: { chosen: { method: string; view: string } }; tests: Record<string, Record<string, Partial<Score>>>; verdict: { signal_beside_the_car: boolean; belongs_to_the_driver: boolean }
  variance: Record<string, Share>
}
type Cell = { mean: number; low: number; high: number; races: number }
type Driver = { code: string; driver: string; teams: string[]; races: number; laps: number; chances: number; passes: number; attacks: number; lost: number; field: Record<string, Cell>; mate: Record<string, Cell> }
type Year = { drivers: Driver[]; meaning: Record<string, string>; likeness: { codes: string[]; distance: number[][]; groups: { k: number; silhouette: number; stability: number } } }
type Look = { laps: number; cars: number; race: string; found: number; tests: number; tyres: Record<string, number>; traces: { distance_km_h: Record<string, { mean: number; pairs: number }>; nearest_is_same_car: number; by_chance: number }; corner_tests: { corner: number; at_m: number; measure: string; median: number; low: number; high: number; same_car: number; laps: number; cars: number; q: number }[] }

const NAME: Record<string, string> = {
  pace: 'Race pace', peak: 'Best laps', quali: 'Qualifying', sector1: 'Sector 1', sector2: 'Sector 2', sector3: 'Sector 3', quali_vs_race: 'Qualifying against race', spread: 'Scatter', mistakes: 'Slow laps', fade: 'Late against early', start: 'First lap',
  close_share: 'Laps in traffic', traffic_cost: 'Loss in traffic', pass_rate: 'Passing', hold_rate: 'Defending', trap: 'Speed trap', speed1: 'Speed, split 1', speed2: 'Speed, split 2', tyre_slope: 'Tyre wear',
}
const SHARES = new Set(['mistakes', 'close_share', 'pass_rate', 'hold_rate'])
const show = (k: string, v: number) => (SHARES.has(k) ? `${signed(100 * v, 1)} points` : k === 'start' ? `${signed(v, 1)} places` : `${signed(v)}%`)
const range = (v?: [number, number]) => (v ? `${pct(v[0])} to ${pct(v[1])}` : '–')

export function FingerprintView() {
  const all = useApi<All>('/fingerprint')
  const [season, setSeason] = useState(2026)
  const d = all.data
  if (!d) return <State error={all.error} what="Loading the driver fingerprints" />
  const main = d.tests[`${d.choice.chosen.method}, ${d.choice.chosen.view}`], team = d.tests['Team only']
  const said = d.verdict.belongs_to_the_driver ? 'The pattern stays with the driver in a new season and in a new team, better than by chance.' : d.verdict.signal_beside_the_car ? 'Two drivers of one team can be told apart better than by chance. Whether the pattern moves with a driver to another car is not shown.' : 'Two drivers of one team cannot be told apart reliably from these numbers.'
  return <>
    <Panel title="Car or driver?" kind={d.kind} note={`${d.data.used_laps.toLocaleString('en')} clean laps, ${d.data.drivers} drivers, ${d.data.races} races. 95% intervals resample pairs of team-mates. 2025 and 2026 are used seasons, so this is development work.`}>
      <p><b>{said}</b> {d.warning}</p>
      <Scroll><table><thead><tr><th>Asked about</th><th>Which team-mate is which?</th><th>95% interval</th><th>Pairs</th><th>Right driver out of the field</th><th>By chance</th><th>Knowing only the old team</th></tr></thead><tbody>
        {Object.entries(main).map(([n, s]) => <tr key={n}><td>{n}</td><td><b>{s.mate == null ? '–' : pct(s.mate)}</b></td><td>{range(s.mate_pairs)}</td><td>{s.pairs ?? 0} in {s.meetings ?? 0} meetings</td><td>{s.top1 == null ? '–' : pct(s.top1)}</td><td>{s.chance == null ? '–' : pct(s.chance)}</td><td>{team[n]?.top1 == null ? '–' : pct(team[n].top1!)}</td></tr>)}</tbody></table></Scroll>
      <p className="soft">For team-mates a coin is right half of the time. The car is the same for both, so it cannot help.</p></Panel>
    <div className="bar"><Pick label="Season" value={season} options={[...d.seasons].reverse().map((s) => [s, String(s)])} onChange={(v) => setSeason(+v)} /></div>
    <OneSeason key={season} season={season} features={d.features} />
    <div className="cols"><CarShare d={d} /><Telemetry /></div>
  </>
}

function OneSeason({ season, features }: { season: number; features: All['features'] }) {
  const { data, error } = useApi<Year>(`/fingerprint/${season}`)
  const [first, setFirst] = useState(''), [second, setSecond] = useState(''), [view, setView] = useState<'mate' | 'field'>('mate')
  if (!data) return <State error={error} what="Loading the season" />
  const list = data.drivers.filter((x) => x.races >= 5).sort((a, b) => a.driver.localeCompare(b.driver))
  const a = list.find((x) => x.code === first) ?? list[0], b = list.find((x) => x.code === second) ?? list.find((x) => x.code !== a.code)!
  const names: [string, string][] = list.map((x) => [x.code, x.driver])
  return <div className="cols">
    <Panel title={`${a.driver} and ${b.driver} in ${season}`} kind={['measured', 'estimated']} note={view === 'mate' ? 'Difference to the team-mate in the same race. The car cancels, but the number now depends on who the team-mate is.' : 'Difference to the cars on the same lap. The car has a large part in this.'}>
      <div className="bar"><Pick label="Driver" value={a.code} options={names} onChange={setFirst} /><Pick label="Compare with" value={b.code} options={names} onChange={setSecond} /><Pick label="Measured against" value={view} options={[['mate', 'The team-mate'], ['field', 'The field']]} onChange={(v) => setView(v as 'mate' | 'field')} /></div>
      <Dots all={list} a={a} b={b} view={view} names={[...features.pace, ...features.style, ...features.car, 'tyre_slope']} meaning={data.meaning} />
      <p className="soft">Dot: mean of the races. Line: 95% interval, by drawing the races again. Grey: the other drivers.</p>
      <Scroll><table><thead><tr><th>Driver</th><th className="l">Team</th><th>Races</th><th>Clean laps</th><th>Laps close behind a car</th><th>Passes</th><th>Laps under attack</th><th>Places lost</th></tr></thead><tbody>{[a, b].map((x) => <tr key={x.code}><td>{x.driver}</td><td className="l">{x.teams.join(', then ')}</td><td>{x.races}</td><td>{x.laps}</td><td>{x.chances}</td><td>{x.passes}</td><td>{x.attacks}</td><td>{x.lost}</td></tr>)}</tbody></table></Scroll>
      <p className="note">A pass counts only on a green lap without a stop by either car. Places won in the pits are left out.</p></Panel>
    <Alike d={data} code={a.code} pick={setFirst} />
  </div>
}

function Dots({ all, a, b, view, names, meaning }: { all: Driver[]; a: Driver; b: Driver; view: 'mate' | 'field'; names: string[]; meaning: Record<string, string> }) {
  const [box, w] = useWidth()
  const rows = names.filter((n) => a[view][n] || b[view][n]), H = 34, L = 148, R = 12
  return <div ref={box} style={{ minWidth: 0 }}>{w > 0 && <svg width={w} height={rows.length * H} role="img" aria-label={`Fingerprints of ${a.driver} and ${b.driver}. The numbers are in the table below.`}>
    {rows.map((n, i) => {
      const cells = all.map((x) => x[view][n]).filter(Boolean), most = Math.max(...cells.map((c) => Math.abs(c.mean)), ...[a, b].flatMap((x) => (x[view][n] ? [Math.abs(x[view][n].low), Math.abs(x[view][n].high)] : [])), 1e-6)
      const X = (v: number) => L + ((v / most + 1) / 2) * (w - L - R), y = i * H + H / 2
      return <g key={n}><title>{meaning[n]}</title><text x={0} y={y + 4} fill="var(--ink)" fontSize="13">{NAME[n] ?? n}</text><line x1={X(0)} x2={X(0)} y1={y - H / 2} y2={y + H / 2} stroke="var(--line)" />
        {cells.map((c, k) => <circle key={k} cx={X(c.mean)} cy={y} r="2.5" fill="var(--later)" />)}
        {[a, b].map((x, k) => { const c = x[view][n], at = y + (k ? 6 : -6), color = k ? 'var(--c2)' : 'var(--c1)'; return c && <g key={k}><title>{`${x.driver}: ${show(n, c.mean)}, from ${show(n, c.low)} to ${show(n, c.high)}, ${c.races} races. ${meaning[n]}`}</title><line x1={X(c.low)} x2={X(c.high)} y1={at} y2={at} stroke={color} strokeWidth="2" /><circle cx={X(c.mean)} cy={at} r="4.5" fill={color} stroke="var(--panel)" strokeWidth="1.5" /></g> })}</g>
    })}</svg>}
    <div className="legend">{[a, b].map((x, k) => <span key={x.code}><i style={{ background: k ? 'var(--c2)' : 'var(--c1)' }} />{x.driver}</span>)}</div>
    <Numbers label={`${a.driver} and ${b.driver}`} head={['Input', a.driver, '95% interval', 'Races', b.driver, '95% interval', 'Races']} rows={() => rows.map((n) => [meaning[n], ...[a, b].flatMap((x) => { const c = x[view][n]; return c ? [show(n, c.mean), `${show(n, c.low)} to ${show(n, c.high)}`, c.races] : ['–', '–', 0] })])} /></div>
}

function Alike({ d, code, pick }: { d: Year; code: string; pick: (c: string) => void }) {
  const { codes, distance: m, groups } = d.likeness, k = codes.indexOf(code), most = Math.max(...m.flat())
  const near = k < 0 ? [] : codes.map((c, i) => ({ c, v: m[k][i] })).filter((x) => x.c !== code).sort((p, q) => p.v - q.v).slice(0, 3)
  return <Panel title="Who looks alike" kind="estimated" note={`Average difference of the inputs, in units of the usual scatter from race to race. A light field means alike. Team-mates mirror each other here, so they are never close. The best split has ${groups.k} groups, ${groups.stability < 0.5 ? 'but it falls apart when the races are drawn again, so it is not shown' : 'and it holds when the races are drawn again'} (agreement ${groups.stability.toFixed(2)} of 1).`}>
    {near.length > 0 && <p>Closest to {code}: {near.map((x) => `${x.c} (${x.v.toFixed(2)})`).join(', ')}.</p>}
    <Scroll><table aria-label="Difference between drivers" style={{ fontSize: '.72rem' }}><thead><tr><th />{codes.map((c) => <th key={c} style={{ padding: 2, textAlign: 'center' }}>{c}</th>)}</tr></thead><tbody>
      {codes.map((r, i) => <tr key={r} className={r === code ? 'on' : ''}><td style={{ padding: 2 }}><button className="code" onClick={() => pick(r)} aria-label={`Show ${r}`}>{r}</button></td>{codes.map((c, j) => <td key={c} title={`${r} and ${c}: ${m[i][j].toFixed(2)}`} style={{ padding: 2, textAlign: 'center', background: i === j ? undefined : `color-mix(in srgb, var(--estimated) ${Math.round(55 * (1 - m[i][j] / most))}%, var(--ground))` }}>{i === j ? '' : m[i][j].toFixed(1)}</td>)}</tr>)}</tbody></table></Scroll></Panel>
}

function CarShare({ d }: { d: All }) {
  const all = Object.entries(d.variance).filter(([, v]) => v.car_share != null).sort(([, a], [, b]) => b.car_share! - a.car_share!)
  const told = ([, v]: [string, Share]) => v.high - v.low < 0.5 && v.repeats >= 0.02, rows = all.filter(told), open = all.filter((x) => !told(x))
  return <Panel title="How much of each number is the car" kind={d.kind} note="Car: what team-mates share, as a part of everything that repeats from race to race. The rest divides team-mates. Repeats: how much of the variation comes back at all. What is left is the luck of a race. 95% intervals draw the pairs of team-mates again.">
    <Scroll><table><thead><tr><th>Input</th><th className="l">Car</th><th>Share</th><th>95% interval</th><th>Repeats</th><th>Pairs</th></tr></thead><tbody>{rows.map(([n, v]) => <tr key={n} title={d.meaning[n]}><td>{NAME[n] ?? n}</td>
      <td className="l" style={{ minWidth: 120 }}><svg width="120" height="12" aria-hidden="true"><rect width="120" height="12" fill="var(--ground)" /><rect width={120 * v.car_share!} height="12" fill="var(--estimated)" /></svg></td><td>{pct(v.car_share!)}</td><td>{range([v.low, v.high])}</td><td>{pct(v.repeats)}</td><td>{v.pairs}</td></tr>)}</tbody></table></Scroll>
    {open.length > 0 && <p className="soft">The data cannot tell for: {open.map(([n]) => (NAME[n] ?? n).toLowerCase()).join(', ')}.</p>}</Panel>
}

const MEASURE: Record<string, [string, string]> = { brake_before: ['Brake on before the corner', 'm'], full_after: ['Full throttle after it', 'm'], slowest: ['Slowest speed', 'km/h'], gear: ['Lowest gear', ''], rpm: ['Lowest engine speed', 'rpm'] }
function Telemetry() {
  const { data: t, error } = useApi<Look>('/fingerprint/telemetry')
  const [corner, setCorner] = useState(1)
  if (!t) return <State error={error} what="Loading the telemetry sample" />
  const same = t.traces.distance_km_h['same car'], mates = t.traces.distance_km_h['team-mates'], other = t.traces.distance_km_h['different teams']
  return <Panel title={`Exploratory: ${t.laps} laps of telemetry`} kind={['measured', 'estimated']} note={`${t.race}, laps 11 to 13, ${t.cars} cars with two or three laps each, a drying track, two kinds of tyre. This cannot show how anybody drives. Samples are about 20 m apart on a straight.`}>
    <p>Two laps of the same car differ by {same.mean.toFixed(1)} km/h on average ({same.pairs} pairs), team-mates by {mates.mean.toFixed(1)} ({mates.pairs}), cars of different teams by {other.mean.toFixed(1)} ({other.pairs}). The laps follow each other directly, so driver, car, tyres and traffic cannot be told apart.</p>
    <Pick label="Corner" value={corner} options={[...new Set(t.corner_tests.map((c) => c.corner))].map((c) => [c, `${c}. slow point, at ${t.corner_tests.find((x) => x.corner === c)!.at_m.toLocaleString('en')} m`])} onChange={(v) => setCorner(+v)} />
    <Scroll><table><thead><tr><th>Measure</th><th>Median</th><th>Eight of ten laps</th><th>Scatter of one car</th><th>Laps</th><th>Cars</th></tr></thead><tbody>{t.corner_tests.filter((c) => c.corner === corner).map((c) => { const [n, unit] = MEASURE[c.measure], r = (v: number) => Math.round(v).toLocaleString('en'); return <tr key={c.measure}><td>{n}{unit && `, ${unit}`}</td><td>{r(c.median)}</td><td>{r(c.low)} to {r(c.high)}</td><td>{c.same_car.toFixed(1)}</td><td>{c.laps}</td><td>{c.cars}</td></tr> })}</tbody></table></Scroll></Panel>
}
