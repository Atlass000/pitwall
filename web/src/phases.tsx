import { useEffect, useRef, useState } from 'react'
import { Panel, Pick, State, pct, signed, useApi } from './ui'

type Value = { value: number; low: number; high: number }
type Measure = 'nll' | 'brier' | 'top1' | 'top3' | 'place_error' | 'rank' | 'ece'
type Row = Partial<Record<Measure, Value>> & { races: number; vs_baseline: { mean: number; low: number; high: number; races_better: number; races: number } }
type Favourite = { said: number; won: number }
type Report = {
  stages: { key: string; name: string }[]
  seasons: Record<string, { status: string; scores: Record<string, { name: string; races: number; models: Record<string, Row> }> }>
  calibration: { forms: Record<string, { favourite: Favourite }>; seasons: Record<string, { C0: { favourite: Favourite } }> }
}

const MEASURES: Record<Measure, { name: string; better: string; show: (v: number) => string; top?: number }> = {
  nll: { name: 'Error of the win chances', better: 'Log loss. Lower is better.', show: (v) => v.toFixed(2) },
  brier: { name: 'Brier score', better: 'Lower is better.', show: (v) => v.toFixed(2) },
  top1: { name: 'Right favourite', better: 'Higher is better.', show: pct, top: 1 },
  top3: { name: 'Winner among the top three chances', better: 'Higher is better.', show: pct, top: 1 },
  place_error: { name: 'Error of the finishing place', better: 'Places, for cars still running. Lower is better.', show: (v) => v.toFixed(1) },
  rank: { name: 'Right order of the cars', better: 'Rank correlation. 1 is the exact order. Higher is better.', show: (v) => v.toFixed(2), top: 1 },
  ece: { name: 'Calibration error', better: 'Average gap between stated chance and result. Lower is better. Small samples push it up.', show: (v) => `${(100 * v).toFixed(1)}%` },
}
// A model keeps its colour whatever is shown. The two forecasts made on the grid stand in for the network and the baseline there.
const MODELS = [
  { key: 'V6 GRU', first: 'Pre-race blend', name: 'Recurrent network', color: 'var(--c1)' },
  { key: 'V6 RankGap', first: 'Pre-race grid table', name: 'Baseline: position and gap', color: 'var(--c2)' },
  { key: 'V6 CLogit', first: '', name: 'Logit, all features', color: 'var(--c3)' },
]
const SEASONS: [string, string][] = [['2025', '2025, 24 races'], ['2026', '2026, 23 races, new rules'], ['2024', '2024, used to choose the model']]

function Stages({ rows, measure }: { rows: { name: string; races: number; values: { name: string; color: string; v: Value }[] }[]; measure: Measure }) {
  const box = useRef<HTMLDivElement>(null)
  const [w, setW] = useState(800), [at, setAt] = useState<number | null>(null)
  useEffect(() => {
    const o = new ResizeObserver(([e]) => setW(Math.max(300, e.contentRect.width)))
    o.observe(box.current!)
    return () => o.disconnect()
  }, [])
  const m = MEASURES[measure], H = 330, L = 46, T = 10, B = 64
  const most = m.top ?? Math.max(...rows.flatMap((r) => r.values.map((x) => x.v.high)))
  const unit = 10 ** Math.floor(Math.log10(most / 4)), tick = [1, 2, 2.5, 5, 10].map((k) => k * unit).find((k) => k * 5 >= most)!, top = m.top ?? tick * Math.ceil(most / tick)
  const step = (w - L - 8) / rows.length, X = (i: number) => L + step * (i + 0.5), Y = (v: number) => T + (1 - Math.max(0, v) / top) * (H - T - B)
  const lines = m.top ? [0, 0.25, 0.5, 0.75, 1] : Array.from({ length: Math.round(top / tick) + 1 }, (_, i) => i * tick)
  const short = (s: string) => s.replace('Before the start', 'Grid').replace('Last forecast, 1 lap to go', 'Last').replace(' laps to go', ' to go').replace('Lap ', '')
  return <div className="chart" ref={box}>
    <svg viewBox={`0 0 ${w} ${H}`} height={H} role="img" aria-label={`${m.name} by stage of the race, with 95% intervals. The table below holds the same numbers.`} onPointerLeave={() => setAt(null)}>
      {lines.map((v) => <g key={v}><path d={`M${L} ${Y(v)}H${w - 8}`} stroke="var(--line)" strokeOpacity=".55" /><text x={L - 7} y={Y(v) + 4} textAnchor="end">{m.show(v)}</text></g>)}
      {rows.map((r, i) => <g key={r.name}>
        <rect x={X(i) - step / 2} y={T} width={step} height={H - T} fill={at === i ? 'var(--raised)' : 'transparent'} onPointerEnter={() => setAt(i)} onPointerDown={() => setAt(i)} />
        <g pointerEvents="none">
          {r.values.map((x, k) => { const cx = X(i) + (k - (r.values.length - 1) / 2) * Math.min(12, step / 4); return <g key={x.name}><path d={`M${cx} ${Y(x.v.low)}V${Y(x.v.high)}`} stroke={x.color} strokeWidth="2" strokeOpacity=".6" /><circle cx={cx} cy={Y(x.v.value)} r={step < 34 ? 3.5 : 4.5} fill={x.color} stroke="var(--panel)" strokeWidth="2" /></g> })}
          <text x={X(i)} y={H - B + 18} textAnchor={step < 44 ? 'end' : 'middle'} transform={step < 44 ? `rotate(-45 ${X(i)} ${H - B + 18})` : undefined}>{short(r.name)}</text>
          {step >= 44 && <text x={X(i)} y={H - B + 35} textAnchor="middle">{r.races}</text>}
        </g></g>)}
      <text x={(L + w) / 2} y={H - 5} textAnchor="middle">{step >= 44 ? 'Laps completed, and races that have this stage' : 'Laps completed'}</text>
    </svg>
    {at != null && <div className="tip" style={{ top: 4, ...(w < 560 ? { left: 0 } : X(at) > w / 2 ? { right: w - X(at) + step / 2 } : { left: X(at) + step / 2 }) }}><div className="soft">{rows[at].name}, {rows[at].races} races</div>{rows[at].values.map((x) => <div key={x.name}><span className="chip" style={{ background: x.color }} /><b>{m.show(x.v.value)}</b> {x.name} <span className="soft">({m.show(x.v.low)} to {m.show(x.v.high)})</span></div>)}</div>}
  </div>
}

/** How good the live forecast is at each stage of a race. Data: /api/v1/models/phases */
export function PhasesView() {
  const { data, error } = useApi<Report>('/models/phases')
  const [season, setSeason] = useState('2025'), [measure, setMeasure] = useState<Measure>('nll')
  if (!data) return <State error={error} what="Loading the scores by stage" />
  const s = data.seasons[season], m = MEASURES[measure]
  const stages = data.stages.flatMap(({ key }) => (s.scores[key] ? [{ key, ...s.scores[key] }] : []))
  const of = (x: (typeof stages)[number], k: number) => x.models[x.key === 'before' ? MODELS[k].first : MODELS[k].key] as Row | undefined
  const rows = stages.map((x) => ({ name: x.name, races: x.races, values: MODELS.flatMap((d, k) => { const v = of(x, k)?.[measure]; return v ? [{ name: x.key === 'before' ? d.first : d.name, color: d.color, v }] : [] }) })).filter((r) => r.values.length)
  const f = season === '2024' ? data.calibration.forms.C0.favourite : data.calibration.seasons[season].C0.favourite
  const cell = (r: Row | undefined, k: Measure) => (r?.[k] ? MEASURES[k].show(r[k]!.value) : '–')
  return <><div className="bar"><Pick label="Races scored" value={season} options={SEASONS} onChange={setSeason} /><Pick label="Measure" value={measure} options={(Object.keys(MEASURES) as Measure[]).map((k) => [k, MEASURES[k].name])} onChange={(v) => setMeasure(v as Measure)} /></div>
    <Panel title={`${m.name}, by stage of the race`} kind="predicted" note={`${m.better} Dots are means over races and lines are 95% intervals from resampling whole races. Later stages hold fewer races, so compare models within a stage. Before the start, a different forecast and the grid table are shown. ${season === '2024' ? 'These races chose the model.' : 'Earlier versions had already scored this season, so this is not a clean test.'}`}>
      <div className="legend">{MODELS.map((d) => <span key={d.key}><i style={{ background: d.color }} />{d.name}</span>)}</div>
      <Stages rows={rows} measure={measure} /></Panel>
    <Panel title="All stages" kind="predicted" note="Difference is the network's error minus the baseline's, with its 95% interval. Below zero the network is better. The result at the flag is never scored.">
      <div className="scroll"><table><thead><tr><th>Stage</th><th>Races</th><th>Network error</th><th>Baseline error</th><th>Difference</th><th>Better in</th><th>Right favourite</th><th>Top three</th><th>Place error</th><th>Order</th><th>Calibration</th></tr></thead>
        <tbody>{stages.map((x) => { const a = of(x, 0), b = of(x, 1), v = a?.vs_baseline; return <tr key={x.key}><td>{x.name}</td><td>{x.races}</td><td>{cell(a, 'nll')}</td><td>{cell(b, 'nll')}</td><td>{v ? <>{signed(v.mean)} <span className="soft">({signed(v.low)} to {signed(v.high)})</span></> : '–'}</td><td>{v ? `${v.races_better} of ${v.races}` : '–'}</td><td>{cell(a, 'top1')}</td><td>{cell(a, 'top3')}</td><td>{cell(a, 'place_error')}</td><td>{cell(a, 'rank')}</td><td>{cell(a, 'ece')}</td></tr> })}</tbody></table></div></Panel>
    <Panel title="Is the network too careful near the end?" kind="predicted" note="Over the last ten forecasts of every race. If the second number is higher, the network was too careful.">
      <div className="facts"><div><b>{pct(f.said)}</b><span>average chance given to the favourite</span></div><div><b>{pct(f.won)}</b><span>how often that favourite won</span></div></div></Panel></>
}
