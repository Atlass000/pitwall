import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { Panel, Pick, State, useApi, venue, type Kind } from './ui'
import { lapRange, within, type Timeline } from './laps'
import { Clock, RacePicker, type RaceData, type RaceItem, type Sel } from './race'

type Height = { z: number[]; range_m: number; fit_m: number; line_m: number; crossings: number; race: string; minutes: number }
type Shape = { id: string; name: string; direction: string; length_m: number; official_m: [number, number][]; x: number[]; y: number[]; source: { repository: string }; line: { moved_m: number; off_m: number | null; f1db_m: number | null }; height: Height | null }
type Cars = {
  race: string; circuit: string; timeline: Timeline; cuts: number[]; neutral: RaceData['neutral']; method: string; behind: (number | null)[][]; gap: (number | null)[][]; pit: boolean[][]
  cars: { code: string; driver: string; constructor: string; team_colour: string | null }[]; check: { race: string; minutes: number; half_m: number; most_m: number } | null
}
type Look = { turn: number; tilt: number; zoom: number; follow: boolean; lift: number }
const WIDTH = 14 // metres, a round figure for drawing. The outlines carry no width.
const calm = () => matchMedia('(prefers-reduced-motion: reduce)').matches
const whole = (v: number) => Math.round(v).toLocaleString('en')

export function CircuitView({ races, error, sel, pick }: { races?: RaceItem[]; error?: string; sel: Sel; pick: (p: Partial<Sel>) => void }) {
  const list = useApi<{ circuits: { id: string }[] }>(error ? '/circuit' : null)
  const [own, setOwn] = useState('albert_park')
  const race = races?.find((r) => r.season === sel.season && r.round === sel.round)
  const id = race?.circuit ?? (error ? own : null)
  const shape = useApi<Shape>(id ? `/circuit/shape/${id}` : null), cars = useApi<Cars>(race ? `/circuit/cars/${sel.season}/${sel.round}` : null)
  const s = shape.data, d = cars.data?.circuit === id ? cars.data : undefined
  const range: [number, number] = d ? lapRange(d.timeline, 'track') : [1, 1], lap = within(sel.lap, range), t = lap - 1
  const rows = d ? d.cars.map((c, i) => ({ ...c, i, b: d.behind[t][i], gap: d.gap[t][i], pit: d.pit[t][i] })).sort((a, b) => (a.b ?? 99) - (b.b ?? 99)) : []
  const code = rows.some((r) => r.code === sel.code) ? sel.code : rows[0]?.code ?? ''
  return <>
    <div className="bar">{races ? <RacePicker races={races} sel={sel} pick={pick} /> : list.data && <Pick label="Circuit" value={own} options={list.data.circuits.map((c) => [c.id, venue(c.id)] as [string, string]).sort((a, b) => a[1].localeCompare(b[1]))} onChange={setOwn} />}</div>
    {error && <State error={`The cars are not shown. ${error}`} />}
    {races && !race && <State error="There is no such race in the archive." />}
    {d && <section className="panel"><Clock d={d} lap={lap} range={range} pick={pick} /></section>}
    <div className={d ? 'circuit' : 'stack'}>
      {s ? <Panel title={race ? `${s.name}, ${race.race} ${sel.season}` : s.name} kind="estimated" note={d ? 'Markers stand on the track and are far bigger than the cars. A hollow marker is a car in or near the pits, or parked, so its place is less certain.' : undefined}><Track key={s.id} s={s} d={d} lap={lap} code={code} pick={pick} /></Panel> : id && <State error={shape.error} what="Loading the circuit" />}
      {d ? <Panel title={lap === range[1] ? `As the winner takes the flag after lap ${lap}` : `As the first car ends lap ${lap}`} kind={['measured', 'estimated']} note="The gap in seconds is measured at the line. The distance is estimated from it. The race page shows only what was known 30 seconds later, so cars far back can be one lap older there.">
        <div className="scroll"><table><thead><tr><th>Driver</th><th>Gap, measured</th><th>Behind, estimated</th></tr></thead><tbody>{rows.map((r, k) => <tr key={r.code} className={'pick' + (r.code === code ? ' on' : '') + (r.b == null ? ' out' : '')} onClick={() => pick({ code: r.code })}>
          <td><span className="soft" style={{ display: 'inline-block', width: '2.2ch' }}>{r.b == null ? '' : k + 1}</span> <span className="chip" style={{ background: r.team_colour ? '#' + r.team_colour : 'var(--line)' }} /><button className="code" aria-pressed={r.code === code} title={r.driver}>{r.code}</button></td>
          <td>{r.b == null ? 'out' : r.b === 0 ? 'first' : r.gap != null ? `+${r.gap.toFixed(1)} s` : 'lapped'}</td><td>{r.b ? behind(r.b, s?.length_m) : ''}{r.pit ? ', pits' : ''}</td></tr>)}</tbody></table></div></Panel> : race && <State error={cars.error} what="Placing the cars" />}
    </div>
    {s && <Known s={s} d={d} season={race ? sel.season : 2026} />}
  </>
}

const behind = (b: number, length?: number) => { const laps = Math.floor(b), m = length ? `${whole(Math.round(((b - laps) * length) / 10) * 10)} m` : `${(b - laps).toFixed(2)} lap`; return !laps ? m : `${laps} lap${laps > 1 ? 's' : ''}${m === '0 m' ? '' : ` + ${m}`}` }

function Known({ s, d, season }: { s: Shape; d?: Cars; season: number }) {
  const official = s.official_m.findLast(([from]) => from <= season)?.[1] ?? s.official_m[0][1], off = 100 * (s.length_m / official - 1), h = s.height
  const rows: [string, Kind | null, ReactNode][] = [
    ['Official lap length', 'measured', `${whole(official)} m`],
    ['Length of this outline', 'estimated', `${whole(s.length_m)} m, ${Math.abs(off) < 0.05 ? 'the same within 0.05%' : `${Math.abs(off).toFixed(1)}% ${off > 0 ? 'longer' : 'shorter'}`}`],
    ['Direction of travel', 'measured', `${s.direction}, as published by F1DB${s.id === 'suzuka' ? '. The track passes over itself, and without height data the bridge looks like a crossing' : ''}`],
    ['Start line', 'estimated', h ? `The first point of the outline. ${h.crossings} recorded crossings put the real line about ${Math.max(1, Math.round(Math.abs(h.line_m)))} m from it.` : s.line.moved_m ? `A guess, and it may be off by 100 m or more. The outline begins in a corner ${whole(Math.abs(s.line.moved_m))} m further on, which cannot be the line. The line is drawn at the point nearest to the position F1DB gives for the circuit, ${s.line.off_m} m from the track. An error here shifts every car by the same distance.` : `The first point of the outline. The source does not say that this is the line. ${s.line.f1db_m != null ? `F1DB places the circuit ${s.line.f1db_m} m from it, which supports it but does not prove it.` : 'Nothing here can confirm it.'} An error here shifts every car by the same distance.`],
    ['Height', h ? 'measured' : null, h ? `${h.range_m.toFixed(1)} m from the lowest to the highest point, from ${h.minutes.toFixed(0)} minutes of recorded positions in the ${h.race}. They match the outline to ${h.fit_m.toFixed(0)} m.` : s.id === 'albert_park' ? 'The recorded positions are not in this copy, so the track is drawn flat.' : 'There is no height data for this circuit, so it is drawn flat. The real track is not.'],
    ['Track width', null, `Not known. Drawn ${WIDTH} m wide, or wider when that would be too thin to see.`],
    ...(d ? [['Car positions', 'estimated', <>{d.method}{d.check && ` Checked once, against ${d.check.minutes.toFixed(0)} minutes of recorded positions in the ${d.check.race}: half the estimates were within ${d.check.half_m} m and nine in ten within ${d.check.most_m} m. Other circuits are unchecked.`}</>] as [string, Kind, ReactNode]] : [])]
  return <Panel title="What is known about this picture" note={<>Outline: <a href={s.source.repository}>f1-circuits</a> by Tomislav Bacinger, MIT licence. Not official. Lengths and direction: F1DB, CC BY 4.0.</>}>
    <table className="known"><tbody>{rows.map(([name, kind, text]) => <tr key={name}><td>{name}</td><td className="l">{kind && <span className={'tag ' + kind}>{kind}</span>}</td><td className="l">{text}</td></tr>)}</tbody></table></Panel>
}

/** Turn that lays the longest side of the circuit across the screen. */
const across = (s: Shape) => {
  const n = s.x.length, mx = s.x.reduce((a, v) => a + v, 0) / n, my = s.y.reduce((a, v) => a + v, 0) / n
  let xx = 0, yy = 0, xy = 0
  for (let i = 0; i < n; i++) { const a = s.x[i] - mx, b = s.y[i] - my; xx += a * a; yy += b * b; xy += a * b }
  return Math.round((-Math.atan2(2 * xy, xx - yy) * 90) / Math.PI)
}
const wrap = (a: number) => ((((a + 180) % 360) + 360) % 360) - 180

function Track({ s, d, lap, code, pick }: { s: Shape; d?: Cars; lap: number; code: string; pick: (p: Partial<Sel>) => void }) {
  const box = useRef<HTMLDivElement>(null), ref = useRef<HTMLCanvasElement>(null), drag = useRef<[number, number] | null>(null), at = useRef(lap)
  const start = useMemo<Look>(() => { const phone = innerWidth <= 600; return { turn: wrap(across(s) + (phone ? 90 : 0)), tilt: phone ? 58 : 42, zoom: 1, follow: false, lift: 40 } }, [s])
  const [look, setLook] = useState(start), [w, setW] = useState(0), [on, setOn] = useState(false), [secs, setSecs] = useState(8)
  const change = (p: Partial<Look>) => setLook((o) => ({ ...o, ...p }))
  const last = d?.cuts.length ?? 1, h = Math.round(Math.min(620, w < 520 ? w * 1.15 : w * 0.6))
  useEffect(() => {
    const o = new ResizeObserver(([e]) => setW(Math.floor(e.contentRect.width)))
    o.observe(box.current!)
    return () => o.disconnect()
  }, [])
  const draw = useCallback(() => {
    const c = ref.current
    if (!c || !w) return
    const dpr = Math.min(2, devicePixelRatio || 1)
    if (c.width !== Math.round(w * dpr) || c.height !== Math.round(h * dpr)) { c.width = Math.round(w * dpr); c.height = Math.round(h * dpr) }
    const g = c.getContext('2d')!
    g.setTransform(dpr, 0, 0, dpr, 0, 0)
    paint(g, w, h, s, look, d ? place(d, at.current) : [], code)
  }, [s, d, look, code, w, h])
  useEffect(() => { if (Math.floor(at.current) !== lap) at.current = lap; draw() }, [draw, lap])
  useEffect(() => { document.fonts?.ready.then(draw) }, [draw])
  useEffect(() => {
    if (!on) return
    let id = 0, before = performance.now(), clock = at.current
    const still = calm()
    const step = (now: number) => {
      if (Math.floor(at.current) !== Math.floor(clock)) clock = at.current // the reader moved the slider
      const next = Math.min(last, clock + Math.min(now - before, 200) / 1000 / secs), k = Math.floor(next)
      const turned = k !== Math.floor(clock)
      before = now; clock = next
      at.current = still ? k : next
      if (turned) pick({ lap: k })
      if (turned || !still) draw()
      if (next >= last) setOn(false)
      else id = requestAnimationFrame(step)
    }
    id = requestAnimationFrame(step)
    return () => cancelAnimationFrame(id)
  }, [on, draw, last, secs, pick])
  const go = (k: number) => { setOn(false); at.current = k; pick({ lap: k }); draw() }
  const slider = (label: string, key: 'turn' | 'tilt' | 'zoom' | 'lift', min: number, max: number, unit: string, step = 1) => <label className="field">{`${label}, ${+look[key].toFixed(1)}${unit}`}<input type="range" min={min} max={max} step={step} value={look[key]} onChange={(e) => change({ [key]: +e.target.value })} /></label>
  return <div ref={box} style={{ display: 'grid', gap: 12, minWidth: 0 }}>
    <canvas ref={ref} role="img" aria-label={`${s.name} in three dimensions${d ? `, with the estimated place of each car near lap ${lap}. The table lists the same places.` : ''}`} style={{ width: '100%', height: h, cursor: 'grab', touchAction: 'pan-y', borderRadius: 4, background: '#19232d' }}
      onPointerDown={(e) => { drag.current = [e.clientX, e.clientY]; e.currentTarget.setPointerCapture(e.pointerId) }} onPointerUp={() => (drag.current = null)} onPointerCancel={() => (drag.current = null)}
      onPointerMove={(e) => { if (!drag.current) return; const [x, y] = drag.current; drag.current = [e.clientX, e.clientY]; setLook((o) => ({ ...o, turn: Math.round(wrap(o.turn + (e.clientX - x) * 0.4)), tilt: Math.max(12, Math.min(90, o.tilt + (e.clientY - y) * 0.3)) })) }} />
    {d && <><div className="bar"><button onClick={() => { if (!on && at.current >= last) { at.current = 1; pick({ lap: 1 }) } setOn(!on) }}>{on ? 'Pause' : 'Play'}</button><button onClick={() => go(Math.max(1, lap - 1))}>Back one lap</button><button onClick={() => go(Math.min(last, lap + 1))}>Forward one lap</button>
      <Pick label="Playing speed" value={secs} options={[[20, 'Slow, 20 s a lap'], [8, 'Normal, 8 s a lap'], [3, 'Fast, 3 s a lap']]} onChange={(v) => setSecs(+v)} />
      <Pick label="Camera" value={look.follow ? 'car' : 'all'} options={[['all', 'Whole circuit'], ['car', `Follow ${code}`]]} onChange={(v) => change(v === 'car' ? { follow: true, zoom: Math.max(look.zoom, 4) } : { follow: false, zoom: 1 })} /></div><Doubt d={d} lap={lap} /></>}
    <div className="views">{slider('Turn', 'turn', -180, 180, '°')}{slider('Tilt', 'tilt', 12, 90, '°')}{slider('Zoom', 'zoom', 1, 10, '×', 0.5)}{s.height && slider('Height stretched', 'lift', 1, 100, '×')}<button onClick={() => setLook(start)}>Reset the view</button></div>
  </div>
}

/** A warning when even speed is a poor guess for this lap. */
function Doubt({ d, lap }: { d: Cars; lap: number }) {
  const from = lap > 1 ? d.cuts[lap - 2] - 30 : 0, to = d.cuts[lap - 1] - 30, usual = d.cuts.slice(1).map((c, i) => c - d.cuts[i]).sort((a, b) => a - b)[Math.floor((d.cuts.length - 1) / 2)]
  const kinds = d.neutral.filter((n) => n.start <= to && (n.end ?? n.start) >= from).map((n) => n.kind)
  const text = kinds.includes('RED') || (lap > 1 && to - from > 2 * usual) ? 'The race was stopped or very slow on this lap. Cars may have been parked in the pit lane, so do not trust these positions.' : kinds.length ? `${kinds.includes('SC') ? 'The safety car was' : 'A virtual safety car was'} out during this lap. Speeds varied more than usual, so positions are less certain.` : lap === 1 ? 'Lap 1 includes the standing start, so positions are less certain.' : ''
  return <p className="note" role="status" style={{ minHeight: '1.5em', color: text ? 'var(--alert)' : undefined }}>{text}</p>
}

type Mark = { code: string; colour: string; lap: number; pit: boolean; first: boolean }
/** Places at a moment between two lap ends. The first car covers one lap per lap, and each gap changes evenly. */
function place(d: Cars, at: number): Mark[] {
  const k = Math.min(Math.floor(at), d.cuts.length), f = at - k
  return d.cars.flatMap((c, i) => {
    const a = d.behind[k - 1][i], b = f > 0 ? d.behind[k]?.[i] : a
    return a == null || b == null ? [] : [{ code: c.code, colour: c.team_colour ? '#' + c.team_colour : '#a9bac7', lap: at - a * (1 - f) - b * f, pit: d.pit[k - 1][i], first: a === 0 }]
  })
}

function paint(g: CanvasRenderingContext2D, W: number, H: number, s: Shape, look: Look, marks: Mark[], code: string) {
  const n = s.x.length, size = Math.max(...s.x.map((v, i) => Math.hypot(v, s.y[i]))), a = (look.turn * Math.PI) / 180, b = (look.tilt * Math.PI) / 180
  const [ca, sa, cb, sb] = [Math.cos(a), Math.sin(a), Math.cos(b), Math.sin(b)], z = s.height ? s.height.z.map((v) => v * look.lift) : null
  const flat = (x: number, y: number, up: number) => { const X = (x * ca - y * sa) / size, Y = (x * sa + y * ca) / size, Z = up / size, far = Y * cb - Z * sb, k = 3.2 / (3.2 + far); return [X * k, -(Y * sb + Z * cb) * k, far, k] }
  const spot = (lap: number) => { const p = (((lap % 1) + 1) % 1) * n, i = Math.floor(p) % n, j = (i + 1) % n, f = p - Math.floor(p), m = (v: number[]) => v[i] + (v[j] - v[i]) * f; return [m(s.x), m(s.y), z ? m(z) : 0] as const }
  const all = s.x.map((x, i) => flat(x, s.y[i], z?.[i] ?? 0)), us = all.map((p) => p[0]), vs = all.map((p) => p[1])
  const [u0, u1, v0, v1] = [Math.min(...us), Math.max(...us), Math.min(...vs), Math.max(...vs)], side = 30, top = 20 + 34 * cb
  const scale = Math.min((W - 2 * side) / (u1 - u0), (H - top - 26) / (v1 - v0)) * look.zoom, target = marks.find((m) => m.code === code)
  const eye = look.follow && target ? flat(...spot(target.lap)) : [(u0 + u1) / 2, (v0 + v1) / 2], cx = W / 2, cy = look.follow && target ? H * 0.55 : (top + H - 26) / 2
  const to = (x: number, y: number, up = 0) => { const p = flat(x, y, up); return [cx + (p[0] - eye[0]) * scale, cy + (p[1] - eye[1]) * scale, p[2], p[3]] }
  const line = (p: number[], q: number[]) => { g.beginPath(); g.moveTo(p[0], p[1]); g.lineTo(q[0], q[1]); g.stroke() }
  g.clearRect(0, 0, W, H)
  // Ground, in squares of 500 m
  const edge = 500 * Math.ceil(size / 500)
  g.strokeStyle = '#2b3946'; g.lineWidth = 1
  for (let v = -edge; v <= edge; v += 500) { line(to(v, -edge), to(v, edge)); line(to(-edge, v), to(edge, v)) }
  // Track, far pieces first
  const half = Math.max(WIDTH / 2, (2.6 * size) / scale), sides = s.x.map((x, i) => { const j = (i + 1) % n, h = (i + n - 1) % n, dx = s.x[j] - s.x[h], dy = s.y[j] - s.y[h], l = Math.hypot(dx, dy); return [(-dy / l) * half, (dx / l) * half] })
  const rims = s.x.map((x, i) => [1, -1].map((e) => to(x + e * sides[i][0], s.y[i] + e * sides[i][1], z?.[i] ?? 0)))
  const poly = (p: number[][], fill: string, drop = 0) => { g.beginPath(); p.forEach((q, i) => (i ? g.lineTo(q[0], q[1] + drop) : g.moveTo(q[0], q[1] + drop))); g.closePath(); g.fillStyle = g.strokeStyle = fill; g.lineWidth = 0.7; g.fill(); g.stroke() }
  const order = s.x.map((_, i) => i).sort((i, j) => all[j][2] - all[i][2])
  if (z) for (const i of order) { const j = (i + 1) % n; poly([to(s.x[i], s.y[i], z[i]), to(s.x[j], s.y[j], z[j]), to(s.x[j], s.y[j]), to(s.x[i], s.y[i])], '#33485c') }
  else for (const i of order) { const j = (i + 1) % n; poly([rims[i][0], rims[j][0], rims[j][1], rims[i][1]], '#0e151b', 3.5) }
  for (const i of order) { const j = (i + 1) % n, l = Math.round(132 - 34 * Math.max(-1, Math.min(1, all[i][2]))); poly([rims[i][0], rims[j][0], rims[j][1], rims[i][1]], `rgb(${l - 22},${l},${l + 16})`) }
  // Direction of travel and the line
  g.lineJoin = g.lineCap = 'round'
  for (let i = 0; i < 12; i++) {
    const p = to(...spot((i + 0.5) / 12)), q = to(...spot((i + 0.5) / 12 + 0.004)), t = Math.atan2(q[1] - p[1], q[0] - p[0])
    g.strokeStyle = '#19232d'; g.lineWidth = 4.5
    for (let r = 0; r < 2; r++) { g.beginPath(); g.moveTo(p[0] - 5 * Math.cos(t - 0.75), p[1] - 5 * Math.sin(t - 0.75)); g.lineTo(p[0], p[1]); g.lineTo(p[0] - 5 * Math.cos(t + 0.75), p[1] - 5 * Math.sin(t + 0.75)); g.stroke(); g.strokeStyle = '#f1f5f7'; g.lineWidth = 1.8 }
  }
  const post = [2.2, -2.2].map((e) => to(s.x[0] + e * sides[0][0], s.y[0] + e * sides[0][1], z?.[0] ?? 0))
  g.strokeStyle = '#ffd45e'; g.lineWidth = 3; line(post[0], post[1])
  g.font = "600 12px 'Archivo Variable', system-ui, sans-serif"; g.textBaseline = 'middle'
  const taken: number[][] = [], text = (t: string, x: number, y: number, colour: string, must = false) => {
    const w = g.measureText(t).width, r = [x - 2, y - 7, x + w + 2, y + 7]
    if (!must && (r[0] < 0 || r[2] > W || r[1] < 0 || r[3] > H || taken.some((o) => r[0] < o[2] && r[2] > o[0] && r[1] < o[3] && r[3] > o[1]))) return false
    taken.push(r); g.strokeStyle = '#19232d'; g.lineWidth = 3.5; g.strokeText(t, x, y); g.fillStyle = colour; g.fillText(t, x, y); return true
  }
  // Cars: a post on the track with the team's colour on top
  const stem = 26 * cb, pins = marks.map((m) => { const p = to(...spot(m.lap)); return { ...m, p, y: p[1] - stem * p[3], r: (m.code === code ? 7.5 : 5.5) * p[3] } }).filter((m) => m.p[0] > -20 && m.p[0] < W + 20 && m.p[1] > -20 && m.p[1] < H + 40)
  for (const m of pins.sort((p, q) => q.p[2] - p.p[2])) {
    g.strokeStyle = m.code === code ? '#f1f5f7' : '#a9bac7'; g.lineWidth = m.code === code ? 2 : 1.2; line(m.p, [m.p[0], m.y])
    g.beginPath(); g.arc(m.p[0], m.y, m.r, 0, 7); g.fillStyle = m.pit ? '#19232d' : m.colour; g.fill()
    g.strokeStyle = m.pit ? m.colour : m.code === code ? '#f1f5f7' : '#0e151b'; g.lineWidth = m.pit || m.code === code ? 2.4 : 1.2; g.stroke()
    taken.push([m.p[0] - m.r, m.y - m.r, m.p[0] + m.r, m.y + m.r])
  }
  const rank = (m: { code: string; first: boolean; lap: number }) => (m.code === code ? -2 : m.first ? -1 : -m.lap / 1000)
  for (const m of [...pins].sort((p, q) => rank(p) - rank(q))) { const w = g.measureText(m.code).width; for (const [x, y] of [[m.p[0] + m.r + 4, m.y], [m.p[0] - m.r - 5 - w, m.y], [m.p[0] - w / 2, m.y - m.r - 9]]) if (text(m.code, x, y, m.code === code ? '#ffffff' : '#d5dfe6')) break }
  for (const p of post) if (text('Start line', p[0] + 8, p[1] + 9, '#ffd45e') || text('Start line', p[0] - 68, p[1] + 9, '#ffd45e')) break
  // Scale and north, from the same projection seen from above
  const nx = W - 24, ny = H - 24, ax = -sa, ay = -ca * Math.max(sb, 0.35), al = Math.hypot(ax, ay)
  g.strokeStyle = g.fillStyle = '#a9bac7'; g.lineWidth = 2; line([nx - (ax / al) * 9, ny - (ay / al) * 9], [nx + (ax / al) * 9, ny + (ay / al) * 9])
  g.fillText('N', nx + (ax / al) * 17 - 4, ny + (ay / al) * 17); g.fillText('Squares: 500 m', 10, H - 13)
}
