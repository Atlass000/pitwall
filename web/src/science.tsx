import { useState } from 'react'
import { COLOURS, Legend, Lines, Panel, Pick, State, pct, signed, useApi } from './ui'

type Curve = { compound: string; lap: number[]; survival: number[] }
type Val = { value: number; low: number; high: number }
type Stats = {
  tyre_life: { table: { compound: string; median_laps: number; median_low: number; median_high: number; naive_median_of_stops: number; first_stint_median: number; sets: number }[]; series: Curve[]; races: number }
  retirements: { table: { era: string; mechanical: { share: number }; accident: { share: number } }[]; series: { by_season: { season: number[]; mechanical: number[]; accident: number[] } }; change_2026_mechanical: { points: number; low: number; high: number } }
  cautions: { table: { method: string; precision: Val; recall: Val; f1: Val }[]; f1_four_state_minus_rule: Val }
  tyre_wear: { holdout: { flat: number; pooled: number; mixed: number; separate: number; mixed_minus_separate: Val } }
  overtaking: { series: { season: number[]; rho: number[] }; circuits: { circuit: string; races: number; rho: number; q: number; pole_wins: number }[] }
  telemetry: { synthetic: { errors: { method: string; position_m: number; speed_ms: number; acceleration_ms2: number }[] } }
}
const TYRE: Record<string, string> = { SOFT: '#f0686a', MEDIUM: '#f5cf47', HARD: '#f1f5f7' }
const name = (s: string) => s[0] + s.slice(1).toLowerCase()

export function StatisticsView() {
  const { data: d, error } = useApi<Stats>('/statistics')
  if (!d) return <State error={error} what="Loading six studies" />
  const life = d.tyre_life.series.map((s) => ({ name: name(s.compound), color: TYRE[s.compound], points: s.lap.map((l, i) => [l, s.survival[i]] as [number, number]).filter(([l]) => l <= 50) }))
  const y = d.retirements.series.by_season, gone = [{ name: 'Mechanical', color: COLOURS[1], points: y.season.map((s, i) => [s, y.mechanical[i]] as [number, number]) }, { name: 'Accident', color: COLOURS[0], points: y.season.map((s, i) => [s, y.accident[i]] as [number, number]) }]
  const g = d.overtaking.series, h = d.tyre_wear.holdout, w = d.retirements.change_2026_mechanical
  return <><div className="cols">
    <Panel title="How long teams run each tyre" kind="estimated" note={`${d.tyre_life.races} races, 2025 and 2026. Sets still running at the flag count as unfinished, not as short stints. This is what teams chose, not when the rubber fails.`}><Legend series={life} /><Lines series={life} x={[0, 50]} y={[0, 1]} height={250} xLabel="Laps on the set" format={pct} label="Share of tyre sets still in use by age" step />
      <div className="scroll"><table><thead><tr><th>Tyre</th><th>Half are changed by lap</th><th>95% range</th><th>If unfinished sets are ignored</th></tr></thead><tbody>{d.tyre_life.table.map((t) => <tr key={t.compound}><td>{name(t.compound)}</td><td><b>{t.median_laps}</b></td><td>{t.median_low} to {t.median_high}</td><td>{t.naive_median_of_stops}</td></tr>)}</tbody></table></div></Panel>
    <Panel title="What ends a race early" kind="measured" note={`Mechanical retirements rose by ${w.points.toFixed(1)} points (${w.low.toFixed(1)} to ${w.high.toFixed(1)}) in 2026, the first year of new engine rules, against 2022 to 2025.`}><Legend series={gone} /><Lines series={gone} x={[1980, 2026]} height={290} xLabel="Season" format={pct} label="Share of starters who retired by cause" zero /></Panel>
    <Panel title="How much the grid decides" kind="measured" note="Rank correlation between grid and finish for cars that were classified. 1 means the order never changed. After correcting for 22 tests, no circuit is reliably harder to pass at by this measure."><Lines series={[{ name: 'Grid to finish', color: 'var(--measured)', points: g.season.map((s, i) => [s, g.rho[i]]) }]} x={[g.season[0], 2026]} y={[0, 1]} height={250} xLabel="Season" format={(v) => v.toFixed(1)} label="Correlation of grid and finish by season" /></Panel>
    <Panel title="Can lap times alone reveal a safety car?" kind="estimated" note={`The simple threshold is at least as good as the hidden Markov model: difference ${signed(d.cautions.f1_four_state_minus_rule.value)} (${signed(d.cautions.f1_four_state_minus_rule.low)} to ${signed(d.cautions.f1_four_state_minus_rule.high)}).`}><div className="scroll"><table><thead><tr><th>Method</th><th>Alarms that are right</th><th>Cautions found</th><th>Combined score</th></tr></thead><tbody>{d.cautions.table.map((t) => <tr key={t.method}><td style={{ whiteSpace: 'normal' }}>{t.method}</td><td>{pct(t.precision.value)}</td><td>{pct(t.recall.value)}</td><td>{t.f1.value.toFixed(2)}</td></tr>)}</tbody></table></div></Panel>
    <Panel title="Does sharing wear between races help?" kind="estimated" note={`Wear was fitted on half the cars of a race and used to predict the other half. Sharing is not measurably better than separate fits: ${signed(h.mixed_minus_separate.value, 3)} (${signed(h.mixed_minus_separate.low, 3)} to ${signed(h.mixed_minus_separate.high, 3)}).`}><div className="scroll"><table><thead><tr><th>Method</th><th>Error, % of lap time</th></tr></thead><tbody>{([['No wear', h.flat], ['One average for all races', h.pooled], ['Each race alone', h.separate], ['Races share information', h.mixed]] as const).map(([k, v]) => <tr key={k}><td>{k}</td><td>{v.toFixed(3)}</td></tr>)}</tbody></table></div></Panel>
    <Panel title="Position and speed from two noisy sensors" kind="simulated" note="Tested on an invented track, because the true path of a real car is unknown. Fusion wins on position and loses on speed and acceleration."><div className="scroll"><table><thead><tr><th>Method</th><th>Position, m</th><th>Speed, m/s</th><th>Acceleration, m/s²</th></tr></thead><tbody>{d.telemetry.synthetic.errors.map((t) => <tr key={t.method}><td>{t.method}</td><td>{t.position_m.toFixed(2)}</td><td>{t.speed_ms.toFixed(2)}</td><td>{t.acceleration_ms2.toFixed(2)}</td></tr>)}</tbody></table></div></Panel>
  </div><p className="note">Methods, equations and limits: docs/MATHEMATICS.md.</p></>
}

type Entry = { id: string; title: string; authors: string[]; year: number | null; venue: string | null; url: string; topics: string[]; findings: string; limitations: string; relevance_to_pitwall: string; access: string }
export function ResearchView() {
  const [text, setText] = useState(''), [q, setQ] = useState(''), [topic, setTopic] = useState('')
  const { data, last, error } = useApi<{ topics: Record<string, number>; results: Entry[] }>(`/research?q=${encodeURIComponent(q)}${topic ? `&topic=${encodeURIComponent(topic)}` : ''}`)
  const d = data ?? last
  return <><form className="bar" onSubmit={(e) => { e.preventDefault(); setQ(text) }}><label className="field">Search 40 sources<input type="search" value={text} maxLength={200} onChange={(e) => setText(e.target.value)} style={{ background: 'var(--raised)', border: '1px solid var(--line)', borderRadius: 5, padding: '6px 12px', minHeight: 36, width: 300, maxWidth: '100%', color: 'var(--ink)' }} /></label><button>Search</button>
    {d && <Pick label="Topic" value={topic} options={[['', 'All topics'], ...Object.entries(d.topics).map(([t, n]) => [t, `${t} (${n})`] as [string, string])]} onChange={setTopic} />}</form>
    {!d ? <State error={error} what="Loading the library" /> : !d.results.length ? <p className="state">No source matches. Try fewer words or another topic.</p> : <div className="stack">{d.results.map((e) => <Panel key={e.id} title={e.title}><p className="soft">{e.authors.slice(0, 3).join(', ')}{e.authors.length > 3 ? ' and others' : ''}{e.year ? `, ${e.year}` : ''}{e.venue ? `. ${e.venue}` : ''}</p><p>{e.findings}</p><p><b>For Pitwall:</b> {e.relevance_to_pitwall}</p><p className="soft">Limits: {e.limitations}</p><p className="note">Read: {e.access}. {/^https:/.test(e.url) && <a href={e.url} target="_blank" rel="noreferrer noopener">Open the source</a>}</p></Panel>)}</div>}</>
}
