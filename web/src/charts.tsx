import { memo, useMemo, useState } from 'react'
import { Clock, RacePicker, useRace } from './clock'
import { chosen, colour, doneBy, hue, row, running, seen, type Facts, type RaceData, type RaceItem } from './data'
import { laps, ordinal } from './format'
import { lapRange, within } from './laps'
import { Code, usePair, useResult, type LapRow, type Result } from './panels'
import type { Sel } from './player'
import { clock, useClock } from './store'
import { cautions, steps } from './timeline'
import { Lines, Numbers, Panel, State, signed, useWidth, type Series } from './ui'

type View = [number, number] | null
type At = { d: RaceData; r?: Facts; lap: number; car: number; view: View }
const span = (d: RaceData, lap: number, view: View): [number, number] => view ?? [0, d.timeline.rows[Math.min(lap, d.cuts.length)].distance]

/** Lap numbers along the bottom of a chart that has its own drawing. */
const Axis = ({ x, X, y, px }: { x: [number, number]; X: (k: number) => number; y: number; px: number }) => { const n = steps(px).number; return <><text x="0" y={y}>Lap</text>{Array.from({ length: Math.floor(x[1] / n) - Math.ceil(x[0] / n) + 1 }, (_, k) => (Math.ceil(x[0] / n) + k) * n).map((k) => <text key={k} x={X(k)} y={y} textAnchor="middle">{k}</text>)}</> }

/** Place of every car after every lap. One line stands out, the others are there to be followed with the pointer. */
export const Places = memo(function Places({ d, r, lap, car, view, tall, result }: At & { tall?: number; result?: Result }) {
  const [ref, w, box] = useWidth(), [hover, setHover] = useState<[number, number] | null>(null), n = d.codes.length, shown = Math.min(lap, d.cuts.length), flag = lap > d.cuts.length
  const x = span(d, lap, view), high = Math.max(13, tall ? (tall - 30) / n : 18), H = Math.round(n * high) + 26, L = 58, R = 58, px = Math.max(0.1, (w - L - R) / (x[1] - x[0]))
  const X = (k: number) => L + (k - x[0]) * px, Y = (p: number) => (p - 0.5) * high
  const start = useMemo(() => { const g = d.entrants.map((e) => ({ i: d.codes.indexOf(e.code), g: e.grid > 0 ? e.grid : 99 })).filter((e) => e.i >= 0).sort((a, b) => a.g - b.g || a.i - b.i); return d.codes.map((_, i) => g.findIndex((e) => e.i === i) + 1) }, [d])
  const points = useMemo(() => d.codes.map((c, i) => {
    const p: [number, number][] = [[0, start[i]]]
    for (let t = 0; t < shown; t++) if (d.alive[t][i]) p.push([t + 1, d.order[t][i]])
    const end = result?.results.find((x) => x.code === c)?.road
    if (flag && end && p.at(-1)![0] === shown) p.push([shown + 1, end])
    return p
  }), [d, start, shown, flag, result])
  const near = hover && points.map((p, i) => ({ i, p: p.find(([k]) => k === hover[0]) })).filter((e) => e.p).sort((a, b) => Math.abs(a.p![1] - hover[1]) - Math.abs(b.p![1] - hover[1]))[0]
  const line = (p: [number, number][]) => p.map(([k, v], j) => `${j && p[j - 1][0] === k - 1 ? 'L' : 'M'}${X(k).toFixed(1)} ${Y(v).toFixed(1)}`).join('')
  const at = (e: { clientX: number; clientY: number }): [number, number] => { const b = box.current!.getBoundingClientRect(); return [within(Math.round(x[0] + (e.clientX - b.left - L) / px), [0, flag ? shown + 1 : shown]), (e.clientY - b.top) / high + 0.5] }
  const last = points.map((p, i) => ({ i, p: p.at(-1)! })), stays = last.filter(({ p }) => p[0] >= shown), order = [...points.keys()].filter((i) => i !== car && i !== near?.i), ends = X(flag && result ? shown + 1 : shown)
  return <div className="chart places" ref={ref}>
    {w > 0 && <svg width={w} height={H} role="img" aria-label={`Places of ${n} cars up to lap ${lap}. ${d.codes[car]} stands out.`} style={{ cursor: 'pointer' }} onPointerMove={(e) => setHover(at(e))} onPointerLeave={() => setHover(null)} onClick={() => near && clock.pick({ code: d.codes[near.i] })}>
      {[1, 5, 10, 15, 20, 25].filter((p) => p <= n).map((p) => <path key={p} d={`M${L} ${Y(p)}H${w - R}`} stroke="var(--line)" strokeOpacity=".55" />)}
      <svg x={L - 3} width={w - L - R + 6} height={H - 20} viewBox={`${L - 3} 0 ${w - L - R + 6} ${H - 20}`}>
        {cautions(d).filter((c) => c.from <= lap).map((c) => <rect key={c.kind + c.from} className={'under ' + c.kind} x={X(c.from - 0.5)} width={Math.max(2, (Math.min(c.to, lap + 0.5) - c.from) * px)} y="0" height={H - 20} />)}
        {order.map((i) => <path key={i} d={line(points[i])} fill="none" stroke="var(--later)" strokeWidth="1.4" strokeLinejoin="round" />)}
        {last.filter(({ p }) => p[0] < shown && p[0] > 0).map(({ i, p }) => <path key={i} d={`M${X(p[0]) - 3} ${Y(p[1]) - 3}l6 6m0-6l-6 6`} stroke="var(--soft)" strokeWidth="1.5" />)}
        {near && near.i !== car && <path d={line(points[near.i])} fill="none" stroke="var(--ink)" strokeWidth="1.8" strokeLinejoin="round" />}
        <path d={line(points[car])} fill="none" stroke={hue(d, lap, car)} strokeWidth="3" strokeLinejoin="round" />
        {seen(r?.pits[car], lap).map((p) => { const q = points[car].find(([k]) => k === p.known); return q && <path key={p.known} className="stop" d={`M${X(q[0])} ${Y(q[1]) - 5}l5 5-5 5-5-5z`} /> })}
        {near && <circle cx={X(near.p![0])} cy={Y(near.p![1])} r="4.5" fill="var(--ink)" stroke="var(--panel)" strokeWidth="2" />}
      </svg>
      {x[0] === 0 && points.map((_, i) => <text key={i} x={L - 9} y={Y(start[i]) + 4} textAnchor="end" className={i === car ? 'on' : ''}>{`${start[i]} ${d.codes[i]}`}</text>)}
      {ends <= w - R + 4 && stays.map(({ i, p }) => <g key={i}><rect x={ends + 7} y={Y(p[1]) - 5} width="3" height="10" fill={colour(d, i)} /><text x={ends + 14} y={Y(p[1]) + 4} className={i === car || i === near?.i ? 'on' : ''}>{`${p[1]} ${d.codes[i]}`}</text></g>)}
      <Axis x={x} X={X} y={H - 5} px={px} />
    </svg>}
    {near && hover && <div className="tip" style={{ top: Math.max(0, Y(near.p![1]) - 58), ...(X(hover[0]) > w / 2 ? { right: w - X(hover[0]) + 12 } : { left: X(hover[0]) + 12 }) }}><div className="soft">{hover[0] ? `Lap ${hover[0]}` : 'Grid'}</div><b>{ordinal(near.p![1])}</b> {d.entrants.find((e) => e.code === d.codes[near.i])?.driver}</div>}
    <Numbers label="Place of every car by lap" head={['Lap', ...d.codes]} rows={() => Array.from({ length: shown + 1 }, (_, k) => [k || 'Grid', ...points.map((p) => p.find((q) => q[0] === k)?.[1] ?? '–')])} />
  </div>
})

const INK: Record<string, string> = { SOFT: '#f0686a', MEDIUM: '#f5cf47', HARD: '#f1f5f7', INTERMEDIATE: '#49c05b', WET: '#4b9df5' }
/** Which tyres each car used, and for how long. Each bar counts the car's own laps, so a lapped car has a shorter one. */
export const Stints = memo(function Stints({ d, r, lap, car, view, tall, result }: At & { r: Facts; tall?: number; result?: Result }) {
  const [ref, w, box] = useWidth(), [tip, setTip] = useState<{ x: number; y: number; text: string[] } | null>(null)
  const x = span(d, lap, view), rows = running(d, lap || 1), high = tall ? Math.max(15, Math.min(26, (tall - 30) / rows.length)) : 22, H = Math.round(rows.length * high) + 22, L = 64, px = Math.max(0.1, (w - L - 12) / (x[1] - x[0])), X = (k: number) => L + (k - x[0]) * px
  const sets = r.tyres.some((t) => t.length), t = row(d, lap || 1)
  const laid = rows.map((i) => {
    const done = Math.min(doneBy(d, r, i, lap), result?.results.find((x) => x.code === d.codes[i])?.laps ?? d.cuts.length), pits = seen(r.pits[i], lap)
    const list = r.tyres[i].length ? seen(r.tyres[i], lap).map((s) => ({ a: s.start - 1, name: s.compound, age: s.age })) : [0, ...pits.map((p) => p.after)].map((a) => ({ a, name: '', age: 0 }))
    return { i, done, pits, parts: list.map((s, k) => ({ ...s, b: Math.min(done, list[k + 1]?.a ?? done) })).filter((s) => s.b > s.a) }
  })
  const word = (s: { name: string }) => (s.name ? s.name[0] + s.name.slice(1).toLowerCase() : 'Tyres not recorded')
  const about = (i: number, s: (typeof laid)[0]['parts'][0], pits: ReturnType<typeof seen<Facts['pits'][0][0]>>) => { const p = pits.find((q) => q.after === s.a); return [`${d.codes[i]}, laps ${s.a + 1} to ${s.b}, ${laps(s.b - s.a)}`, `${word(s)}${s.name ? (s.age ? `, ${laps(s.age)} old when fitted` : ', new') : ''}`, ...(p?.lane ? [`Stop before it: ${p.lane.toFixed(1)} s in the pit lane${p.still ? `, ${p.still.toFixed(1)} s standing` : ''}`] : [])] }
  return <div className="chart stints" ref={ref}>
    {w > 0 && <svg width={w} height={H} role="img" aria-label={`${sets ? 'Tyres' : 'Stints between stops'} of ${rows.length} cars up to lap ${lap}`} onPointerLeave={() => setTip(null)}>
      {laid.map(({ i, parts, done, pits }, k) => { const y = k * high, go = d.alive[t][i]; return <g key={i}>
        {i === car && <rect x="0" y={y} width={w} height={high} fill="var(--raised)" />}
        <text x="2" y={y + high / 2 + 4} className={i === car ? 'on' : ''} style={{ cursor: 'pointer' }} onClick={() => clock.pick({ code: d.codes[i] })}>{`${go ? d.order[t][i] : '–'} ${d.codes[i]}`}</text>
        <svg x={L - 2} y={y} width={w - L - 8} height={high} viewBox={`${L - 2} 0 ${w - L - 8} ${high}`}>
          {parts.map((s) => { const a = X(s.a) + (s.a ? 1 : 0), b = X(s.b) - 1, wide = b - a, text = `${s.name ? s.name[0] + ' ' : ''}${s.b - s.a}`; return <g key={s.a} onPointerMove={(e) => { const r = box.current!.getBoundingClientRect(); setTip({ x: e.clientX - r.left, y: y + high, text: about(i, s, pits) }) }} onClick={() => clock.pick({ code: d.codes[i] })} style={{ cursor: 'pointer' }}>
            <rect x={a} y="2.5" width={Math.max(1, wide)} height={high - 5} rx="2" fill={INK[s.name] ?? 'var(--soft)'} fillOpacity=".24" /><rect x={a} y="2.5" width={Math.min(4, Math.max(1, wide))} height={high - 5} rx="1" fill={INK[s.name] ?? 'var(--soft)'} />{wide > 14 + 6 * text.length && <text x={a + 9} y={high / 2 + 4} className="on">{text}</text>}</g> })}
          {!go && done > 0 && <text x={X(done) + 5} y={high / 2 + 4}>out</text>}
        </svg></g> })}
      <Axis x={x} X={X} y={H - 4} px={px} />
    </svg>}
    {tip && <div className="tip" style={{ top: tip.y + 4, ...(tip.x > w / 2 ? { right: w - tip.x + 8 } : { left: tip.x + 8 }) }}>{tip.text.map((s, k) => (k ? <div key={k} className="soft">{s}</div> : <b key={k}>{s}</b>))}</div>}
    <Numbers label="Stints of every car" head={['Driver', 'From lap', 'To lap', 'Laps', 'Tyres', 'Age when fitted', 'Pit lane before, s']} rows={() => laid.flatMap(({ i, parts, pits }) => parts.map((s) => [d.codes[i], s.a + 1, s.b, s.b - s.a, word(s), s.name ? s.age : '–', pits.find((p) => p.after === s.a)?.lane ?? '–']))} />
  </div>
})

/** Seconds behind the leader, or behind the next car on the road, for one driver and a rival. */
export const Gaps = memo(function Gaps({ d, lap, car, rival, view, tall = 230 }: At & { rival: number; tall?: number }) {
  const shown = Math.min(lap, d.cuts.length)
  const { lead, ahead, most } = useMemo(() => {
    const line = (i: number, f: (t: number) => number | null, color: string, quiet = false): Series => ({ name: d.codes[i], color, quiet, points: d.order.slice(0, shown).map((_, t) => [t + 1, d.alive[t][i] ? f(t) : null]) })
    const gap = (i: number) => (t: number) => (d.gap[t][i] >= 300 ? null : d.gap[t][i]), next = (i: number) => (t: number) => { const j = d.order[t].indexOf(d.order[t][i] - 1); return j < 0 || d.gap[t][i] >= 300 ? null : +(d.gap[t][i] - d.gap[t][j]).toFixed(2) }
    const two = [[car, hue(d, shown, car)], [rival, hue(d, shown, rival, 'var(--c1)')]] as [number, string][]
    const lead = [...d.codes.map((_, i) => i).filter((i) => i !== car && i !== rival).map((i) => line(i, gap(i), 'var(--soft)', true)), ...two.reverse().map(([i, c]) => line(i, gap(i), c))]
    const values = (s: Series[]) => s.filter((x) => !x.quiet).flatMap((x) => x.points.map((p) => p[1] ?? 0))
    const ahead = two.map(([i, c]) => line(i, next(i), c))
    return { lead, ahead, most: [Math.max(5, ...values(lead)) * 1.06, Math.max(3, ...values(ahead)) * 1.06] }
  }, [d, shown, car, rival])
  if (!lap) return <p className="note">Gaps begin when the leader has finished lap 1.</p>
  const x = view ?? [1, Math.max(2, d.timeline.rows[shown].distance)] as [number, number], sec = (v: number) => `${+v.toFixed(1)} s`
  return <><div><h3>To the leader</h3><Lines series={lead} x={x} y={[most[0], 0]} height={tall} xLabel="Lap" format={sec} label={`Gap to the leader of ${d.codes[car]} and ${d.codes[rival]}`} cursor={shown} ends /></div>
    <div><h3>To the car ahead</h3><Lines series={ahead} x={x} y={[most[1], 0]} height={tall} xLabel="Lap" format={sec} label={`Gap to the car ahead of ${d.codes[car]} and ${d.codes[rival]}`} cursor={shown} ends /></div></>
})

const middle = (v: number[]) => { const s = [...v].sort((a, b) => a - b), k = s.length >> 1; return !s.length ? null : s.length % 2 ? s[k] : (s[k - 1] + s[k]) / 2 }
const SECTORS = ['s1', 's2', 's3'] as const
/** Sector by sector: who was quicker on each lap that both had finished. */
export function Sectors({ tall = 78, ...at }: { d: RaceData; r?: Facts; lap: number; car: number; sel: Sel; tall?: number }) {
  const { code, other, pairs, pick, wait } = usePair(at), { view } = useClock(), [ref, w, box] = useWidth(), [hover, setHover] = useState<number | null>(null)
  const x = span(at.d, at.lap, view), L = 46, px = Math.max(0.1, (w - L - 12) / (x[1] - x[0])), X = (k: number) => L + (k - x[0]) * px
  const usual = (side: 'a' | 'b') => middle(pairs.map((p) => p[side].time).filter((v): v is number => v != null)) ?? 0, [ua, ub] = [usual('a'), usual('b')]
  const calm = ({ a, b }: { a: LapRow; b: LapRow }) => a.time != null && b.time != null && a.time < 1.07 * ua && b.time < 1.07 * ub, clear = pairs.filter(calm)
  const diff = (p: { a: LapRow; b: LapRow }, s: (typeof SECTORS)[number]) => (p.a[s] == null || p.b[s] == null ? null : +(p.a[s]! - p.b[s]!).toFixed(3))
  const sizes = clear.flatMap((p) => SECTORS.map((s) => Math.abs(diff(p, s) ?? 0))).sort((a, b) => a - b), top = Math.max(0.2, sizes[Math.floor(sizes.length * 0.95)] ?? 0.2), here = hover == null ? undefined : pairs.find((p) => p.a.lap === hover)
  const mine = hue(at.d, at.lap, at.car), theirs = hue(at.d, at.lap, at.d.codes.indexOf(other), 'var(--c1)')
  const show = (v: number | null) => (v == null ? '–' : v === 0 ? 'level' : `${v < 0 ? code : other} by ${Math.abs(v).toFixed(3)} s`)
  return <>{pick}{wait ?? (!pairs.length ? <p className="note">Move forward a few laps to compare them.</p> : <>
    <div className="legend"><span><i style={{ background: mine, height: 9 }} />{code} quicker, bar upwards</span><span><i style={{ background: theirs, height: 9 }} />{other} quicker, bar downwards</span></div>
    <div className="chart" ref={ref}>{w > 0 && <svg width={w} height={3 * tall + 20} role="img" aria-label={`Sector times of ${code} against ${other} by lap`} onPointerMove={(e) => setHover(Math.round(x[0] + (e.clientX - box.current!.getBoundingClientRect().left - L) / px))} onPointerLeave={() => setHover(null)}>
      {SECTORS.map((s, k) => { const mid = k * tall + tall / 2, size = tall / 2 - 7; return <g key={s}><text x="0" y={mid - size + 8}>{`Sector ${k + 1}`.replace('Sector', w < 480 ? 'S' : 'Sector').replace('S ', 'S')}</text><text x={L - 7} y={mid + 14} textAnchor="end">0 s</text><path d={`M${L} ${mid}H${w - 12}`} stroke="var(--line)" />
        <svg x={L} width={Math.max(0, w - L - 12)} height={3 * tall} viewBox={`${L} 0 ${Math.max(0, w - L - 12)} ${3 * tall}`}>{pairs.map((p) => { const v = diff(p, s); if (!v) return null; const h = Math.max(1, Math.min(1, Math.abs(v) / top) * size); return <rect key={p.a.lap} x={X(p.a.lap) - Math.min(8, px * 0.36)} width={Math.min(16, px * 0.72)} y={v < 0 ? mid - h : mid} height={h} fill={v < 0 ? mine : theirs} fillOpacity={calm(p) ? 1 : 0.35} /> })}</svg></g> })}
      {here && <path d={`M${X(here.a.lap)} 0V${3 * tall}`} stroke="var(--soft)" strokeDasharray="2 3" />}
      <Axis x={x} X={X} y={3 * tall + 15} px={px} /></svg>}
      {here && <div className="tip" style={X(here.a.lap) > w / 2 ? { right: w - X(here.a.lap) + 12, top: 0 } : { left: X(here.a.lap) + 12, top: 0 }}><div className="soft">Lap {here.a.lap}</div>{SECTORS.map((s, k) => <div key={s}>Sector {k + 1}: <b>{show(diff(here, s))}</b></div>)}</div>}
      <Numbers label={`Sector differences, ${code} minus ${other}, in seconds`} head={['Lap', 'Sector 1', 'Sector 2', 'Sector 3']} rows={() => pairs.map((p) => [p.a.lap, ...SECTORS.map((s) => { const v = diff(p, s); return v == null ? '–' : signed(v, 3) })])} /></div>
    <div className="scroll"><table><thead><tr><th>Usual difference</th><th>Quicker</th><th>{code} quicker on</th></tr></thead><tbody>{SECTORS.map((s, k) => { const v = clear.map((p) => diff(p, s)).filter((q): q is number => q != null), m = middle(v); return <tr key={s}><td>Sector {k + 1}</td><td>{show(m == null ? null : +m.toFixed(3))}</td><td>{v.filter((q) => q < 0).length} of {laps(v.length)}</td></tr> })}</tbody></table></div>
    <p className="note">Bars end at {top.toFixed(1)} s. Pale bars are slow laps, more than 7% above the usual lap of a driver, for example at a stop or behind a safety car. The table leaves them out and shows the middle value.</p></>)}</>
}

export function ChartsView({ races }: { races: RaceItem[] }) {
  const { sel, view, rival } = useClock(), { d, r, error, again, missing } = useRace(sel)
  const range: [number, number] = d ? lapRange(d.timeline, 'track') : [1, 1], lap = within(sel.lap, range), flag = !!d && lap === range[1], result = useResult(sel, flag).data
  const head = <div className="bar"><RacePicker races={races} sel={sel} /></div>
  if (!d) return <>{head}<State error={error} what="Loading the race" again={again} /></>
  const car = chosen(d, sel.code, lap), order = running(d, lap), other = d.codes.indexOf(rival) >= 0 && d.codes[car] !== rival ? d.codes.indexOf(rival) : order.find((i) => i !== car)!, at = { d, r, lap, car, view }
  return <>{head}<Clock key={`${sel.season}/${sel.round}`} d={d} r={r} range={range} car={car} />
    <div className="drivers" role="group" aria-label="Driver to follow">{order.map((i) => <span key={i} onClick={() => clock.pick({ code: d.codes[i] })}><Code d={d} car={i} on={i === car} /></span>)}</div>
    <p className="note">Zoom the timeline and every chart here shows the same laps.{flag ? ' At the flag the places are the order across the line. Later rulings are in the official result on the page Race replay.' : ''}</p>
    <Panel title={`Places up to lap ${lap}`} kind="measured" note="From the grid on the left to the present order on the right. Select a line to follow that driver. A diamond is a stop, a cross the last lap time of a car that is out."><Places {...at} result={result} /></Panel>
    <Panel title={r && !r.tyres.some((t) => t.length) ? 'Stints of every car' : 'Tyres of every car'} kind="measured" note={r && !r.tyres.some((t) => t.length) ? 'Tyres were not recorded for this race. The bars show only when a car left the pits, not what it had on.' : 'S soft, M medium, H hard, I intermediate, W wet. The number counts laps on that set in this race. Bars count the laps each car had finished itself.'}>{r ? <Stints {...at} r={r} result={result} /> : <State error={missing} what="Loading tyres and stops" />}</Panel>
    <div className="cols"><Panel title={`Gaps of ${d.codes[car]} and ${d.codes[other]}`} kind="measured" note="Measured at the line, when each car last crossed it. Thin lines are the other cars."><Gaps {...at} rival={other} /></Panel>
      <Panel title="Sector by sector" kind="measured"><Sectors d={d} r={r} lap={lap} car={car} sel={sel} /></Panel></div></>
}
