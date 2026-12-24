import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { Clock, RacePicker, useRace } from './clock'
import { chosen, type RaceData, type RaceItem } from './data'
import { and } from './format'
import { lapRange, within, type Timeline } from './laps'
import { clock, useClock } from './store'
import { Panel, Pick, State, useApi, useSize, venue, type Kind } from './ui'

type Height = { z: number[]; range_m: number; fit_m: number; line_m: number; crossings: number; race: string; minutes: number }
export type Shape = { id: string; name: string; direction: string; length_m: number; official_m: [number, number][]; x: number[]; y: number[]; source: { repository: string }; line: { moved_m: number; off_m: number | null; f1db_m: number | null }; height: Height | null }
export type Cars = {
  race: string; circuit: string; timeline: Timeline; cuts: number[]; neutral: RaceData['neutral']; method: string; behind: (number | null)[][]; gap: (number | null)[][]; pit: boolean[][]
  cars: { code: string; driver: string; constructor: string; team_colour: string | null }[]; check: { race: string; minutes: number; half_m: number; most_m: number } | null
}
type Look = { turn: number; tilt: number; zoom: number; follow: boolean; lift: number }
const WIDTH = 14 // metres, a round figure for drawing. The outlines carry no width.
const BLUR = 1 // laps a second. Faster than this the cars jump from lap end to lap end, because nobody can follow them round.
const calm = () => matchMedia('(prefers-reduced-motion: reduce)').matches
const whole = (v: number) => Math.round(v).toLocaleString('en')

export function CircuitView({ races, error }: { races?: RaceItem[]; error?: string }) {
  const { sel } = useClock(), list = useApi<{ circuits: { id: string }[] }>(error ? '/circuit' : null)
  const [own, setOwn] = useState('albert_park')
  const race = races?.find((r) => r.season === sel.season && r.round === sel.round)
  const id = race?.circuit ?? (error ? own : null)
  const shape = useApi<Shape>(id ? `/circuit/shape/${id}` : null), cars = useApi<Cars>(race ? `/circuit/cars/${sel.season}/${sel.round}` : null)
  const s = shape.data, d = cars.data
  const range: [number, number] = d ? lapRange(d.timeline, 'track') : [1, 1], lap = within(sel.lap, range), t = lap - 1
  const rows = d ? d.cars.map((c, i) => ({ ...c, i, b: d.behind[t][i], gap: d.gap[t][i], pit: d.pit[t][i] })).sort((a, b) => (a.b ?? 99) - (b.b ?? 99)) : []
  const code = rows.some((r) => r.code === sel.code) ? sel.code : rows[0]?.code ?? ''
  return <>
    <div className="bar">{races ? <RacePicker races={races} sel={sel} /> : list.data && <Pick label="Circuit" value={own} options={list.data.circuits.map((c) => [c.id, venue(c.id)] as [string, string]).sort((a, b) => a[1].localeCompare(b[1]))} onChange={setOwn} />}</div>
    {error && <State error={`The cars are not shown. ${error}`} />}
    {races && !race && <State error="There is no such race in the archive." />}
    {race && <CircuitClock key={`${sel.season}/${sel.round}`} />}
    <div className={d ? 'circuit' : 'stack'}>
      {s ? <Panel title={race ? `${s.name}, ${race.race} ${sel.season}` : s.name} kind="estimated" note={d ? 'Markers stand on the track and are far bigger than the cars. A hollow marker is a car in or near the pits, or parked, so its place is less certain. +1 means one lap behind.' : undefined}><Track key={s.id} s={s} d={d} lap={lap} code={code} /></Panel> : id && <State error={shape.error} what="Loading the circuit" again={shape.again} />}
      {d ? <Panel title={lap === range[1] ? `As the winner takes the flag after lap ${lap}` : `As the first car ends lap ${lap}`} kind={['measured', 'estimated']} note="The gap in seconds is measured at the line. The distance is estimated from it. The race page shows only what was known 30 seconds later, so cars far back can be one lap older there.">
        <div className="scroll"><table><thead><tr><th>Driver</th><th>Gap, measured</th><th>Behind, estimated</th></tr></thead><tbody>{rows.map((r, k) => <tr key={r.code} className={'pick' + (r.code === code ? ' on' : '') + (r.b == null ? ' out' : '')} onClick={() => clock.pick({ code: r.code })}>
          <td><span className="soft rank">{r.b == null ? '' : k + 1}</span> <span className="chip" style={{ background: r.team_colour ? '#' + r.team_colour : 'var(--line)' }} /><button className="code" aria-pressed={r.code === code} title={r.driver}>{r.code}</button></td>
          <td>{r.b == null ? 'out' : r.b === 0 ? 'first' : r.gap != null ? `+${r.gap.toFixed(1)} s` : 'lapped'}</td><td>{r.b ? behind(r.b, s?.length_m) : ''}{r.pit ? ', pits' : ''}</td></tr>)}</tbody></table></div></Panel> : race && <State error={cars.error} what="Placing the cars" again={cars.again} />}
    </div>
    {s && <Known s={s} d={d} season={race ? sel.season : 2026} />}
  </>
}

/** The circuit alone, for the side by side page. */
export function CircuitBox({ circuit, season, round, lap, code }: { circuit: string; season: number; round: number; lap: number; code: string }) {
  const shape = useApi<Shape>(`/circuit/shape/${circuit}`), cars = useApi<Cars>(`/circuit/cars/${season}/${round}`)
  return shape.data ? <><Track key={shape.data.id} s={shape.data} d={cars.data} lap={lap} code={code} fit />{cars.error && <State error={cars.error} again={cars.again} />}</> : <State error={shape.error} what="Loading the circuit" again={shape.again} />
}

function CircuitClock() {
  const { sel } = useClock(), { d, r, error, again } = useRace(sel)
  if (!d) return <section className="panel clock"><State error={error} what="Loading the race" again={again} /></section>
  const range = lapRange(d.timeline, 'track')
  return <Clock d={d} r={r} range={range} car={chosen(d, sel.code, within(sel.lap, range))} usual={0.125} />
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

/** The circuit with the cars on it. It has no clock of its own: it draws whenever the shared one moves. With `fit` it fills its box and leaves the sliders out. */
export function Track({ s, d, lap, code, fit }: { s: Shape; d?: Cars; lap: number; code: string; fit?: boolean }) {
  const [box, w, room] = useSize(), ref = useRef<HTMLCanvasElement>(null), drag = useRef<[number, number] | null>(null), { speed, playing } = useClock()
  const start = useMemo<Look>(() => { const phone = innerWidth <= 600; return { turn: wrap(across(s) + (phone && !fit ? 90 : 0)), tilt: phone && !fit ? 58 : 42, zoom: 1, follow: false, lift: 40 } }, [s])
  const [look, setLook] = useState(start), h = fit ? Math.max(140, room) : Math.round(Math.min(620, w < 520 ? w * 1.15 : w * 0.6)), still = calm() || speed > BLUR
  const change = (p: Partial<Look>) => setLook((o) => ({ ...o, ...p }))
  const stage = useMemo(() => (w ? build(s, look, w, h) : null), [s, look, w, h]), ground = useRef<{ of: Stage; dpr: number; sheet: HTMLCanvasElement } | null>(null)
  const draw = useCallback((at: number) => {
    const c = ref.current
    if (!c || !stage) return
    const dpr = Math.min(2, devicePixelRatio || 1), W = Math.round(w * dpr), H = Math.round(h * dpr), g = c.getContext('2d')!
    if (c.width !== W || c.height !== H) { c.width = W; c.height = H }
    const marks = d ? place(d, within(at, [1, d.cuts.length])) : [], target = look.follow ? marks.find((m) => m.code === code) : undefined, eye = stage.eye(target?.lap)
    g.setTransform(dpr, 0, 0, dpr, 0, 0)
    if (target) scenery(g, stage, eye) // the camera moves, so everything moves
    else {
      // Only the cars move. The circuit is painted once and copied.
      const kept = (ground.current ??= { of: null!, dpr: 0, sheet: document.createElement('canvas') })
      if (kept.of !== stage || kept.dpr !== dpr) { kept.sheet.width = W; kept.sheet.height = H; const k = kept.sheet.getContext('2d')!; k.setTransform(dpr, 0, 0, dpr, 0, 0); scenery(k, stage, eye); kept.of = stage; kept.dpr = dpr }
      g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, W, H); g.drawImage(kept.sheet, 0, 0); g.setTransform(dpr, 0, 0, dpr, 0, 0)
    }
    actors(g, stage, eye, marks, code)
  }, [s, d, stage, look.follow, code, w, h])
  useEffect(() => { draw(playing && !still ? clock.at() : lap) }, [draw, lap, playing, still])
  useEffect(() => { let on = true; document.fonts?.ready.then(() => on && draw(clock.at())); return () => { on = false } }, []) // the names need the typeface
  useEffect(() => (still || !d ? undefined : clock.onFrame(draw)), [draw, still, d])
  const slider = (label: string, key: 'turn' | 'tilt' | 'zoom' | 'lift', min: number, max: number, unit: string, step = 1) => <label className="field">{`${label}, ${+look[key].toFixed(1)}${unit}`}<input type="range" min={min} max={max} step={step} value={look[key]} onChange={(e) => change({ [key]: +e.target.value })} /></label>
  const gone = d ? d.cars.filter((_, i) => d.behind[within(lap, [1, d.cuts.length]) - 1][i] == null).map((c) => c.code) : []
  return <div className={'track' + (fit ? ' fit' : '')}>
    <div className="sheet" ref={box}><canvas ref={ref} role="img" aria-label={`${s.name} in three dimensions${d ? `, with the estimated place of each car near lap ${lap}. The table lists the same places.` : ''}`} style={{ display: 'block', width: w || '100%', height: h, cursor: 'grab', touchAction: 'pan-y', borderRadius: 4, background: '#19232d' }}
      onPointerDown={(e) => { drag.current = [e.clientX, e.clientY]; e.currentTarget.setPointerCapture(e.pointerId) }} onPointerUp={() => (drag.current = null)} onPointerCancel={() => (drag.current = null)}
      onPointerMove={(e) => { if (!drag.current) return; const [x, y] = drag.current; drag.current = [e.clientX, e.clientY]; setLook((o) => ({ ...o, turn: Math.round(wrap(o.turn + (e.clientX - x) * 0.4)), tilt: Math.max(12, Math.min(90, o.tilt + (e.clientY - y) * 0.3)) })) }} /></div>
    {d && <div className="under"><Doubt d={d} lap={lap} fast={still && playing} />{gone.length > 0 && <p className="note">No more lap times, so not on the track: {and(gone)}.</p>}
      <Pick label="Camera" value={look.follow ? 'car' : 'all'} options={[['all', 'Whole circuit'], ['car', `Follow ${code}`]]} onChange={(v) => change(v === 'car' ? { follow: true, zoom: Math.max(look.zoom, 4) } : { follow: false, zoom: 1 })} /></div>}
    {!fit && <div className="views">{slider('Turn', 'turn', -180, 180, '°')}{slider('Tilt', 'tilt', 12, 90, '°')}{slider('Zoom', 'zoom', 1, 10, '×', 0.5)}{s.height && slider('Height stretched', 'lift', 1, 100, '×')}<button onClick={() => setLook(start)}>Reset the view</button></div>}
  </div>
}

/** A warning when even speed is a poor guess for this lap. */
function Doubt({ d, lap, fast }: { d: Cars; lap: number; fast: boolean }) {
  const from = lap > 1 ? d.cuts[lap - 2] - 30 : 0, to = d.cuts[lap - 1] - 30, usual = d.cuts.slice(1).map((c, i) => c - d.cuts[i]).sort((a, b) => a - b)[Math.floor((d.cuts.length - 1) / 2)]
  const kinds = d.neutral.filter((n) => n.start <= to && (n.end ?? n.start) >= from).map((n) => n.kind)
  const text = fast ? 'At this speed the cars are drawn at each lap end only.' : kinds.includes('RED') || (lap > 1 && to - from > 2 * usual) ? 'The race was stopped or very slow on this lap. Cars may have been parked in the pit lane, so do not trust these positions.' : kinds.length ? `${kinds.includes('SC') ? 'The safety car was' : 'A virtual safety car was'} out during this lap. Speeds varied more than usual, so positions are less certain.` : lap === 1 ? 'Lap 1 includes the standing start, so positions are less certain.' : ''
  return <p className="note doubt" style={{ color: text ? 'var(--alert)' : undefined }}>{text || 'Estimated from the gaps at the line, as if every car kept one speed all lap.'}</p>
}

type Mark = { code: string; colour: string; lap: number; pit: boolean; first: boolean; down: number }
/** Places at a moment between two lap ends. The first car covers one lap per lap, and each gap changes evenly. */
export function place(d: Cars, at: number): Mark[] {
  const k = Math.min(Math.floor(at), d.cuts.length), f = at - k
  return d.cars.flatMap((c, i) => {
    const a = d.behind[k - 1][i], b = f > 0 ? d.behind[k]?.[i] : a
    if (a == null || b == null) return []
    const back = a * (1 - f) + b * f
    return [{ code: c.code, colour: c.team_colour ? '#' + c.team_colour : '#a9bac7', lap: at - back, pit: d.pit[k - 1][i], first: a === 0, down: Math.floor(back + 1e-6) }]
  })
}

type Point = [number, number, number, number]
type Stage = ReturnType<typeof build>
/** Everything about the picture that does not depend on the cars: the projection and the outline in it. */
function build(s: Shape, look: Look, W: number, H: number) {
  const n = s.x.length, size = Math.max(...s.x.map((v, i) => Math.hypot(v, s.y[i]))), a = (look.turn * Math.PI) / 180, b = (look.tilt * Math.PI) / 180
  const [ca, sa, cb, sb] = [Math.cos(a), Math.sin(a), Math.cos(b), Math.sin(b)], z = s.height ? s.height.z.map((v) => v * look.lift) : null
  const flat = (x: number, y: number, up: number): Point => { const X = (x * ca - y * sa) / size, Y = (x * sa + y * ca) / size, Z = up / size, far = Y * cb - Z * sb, k = 3.2 / (3.2 + far); return [X * k, -(Y * sb + Z * cb) * k, far, k] }
  const spot = (lap: number) => { const p = (((lap % 1) + 1) % 1) * n, i = Math.floor(p) % n, j = (i + 1) % n, f = p - Math.floor(p), m = (v: number[]) => v[i] + (v[j] - v[i]) * f; return [m(s.x), m(s.y), z ? m(z) : 0] as const }
  const all = s.x.map((x, i) => flat(x, s.y[i], z?.[i] ?? 0)), us = all.map((p) => p[0]), vs = all.map((p) => p[1])
  const [u0, u1, v0, v1] = [Math.min(...us), Math.max(...us), Math.min(...vs), Math.max(...vs)], side = 30, top = 20 + 34 * cb
  const scale = Math.min((W - 2 * side) / (u1 - u0), (H - top - 26) / (v1 - v0)) * look.zoom
  const half = Math.max(WIDTH / 2, (2.6 * size) / scale), sides = s.x.map((x, i) => { const j = (i + 1) % n, h = (i + n - 1) % n, dx = s.x[j] - s.x[h], dy = s.y[j] - s.y[h], l = Math.hypot(dx, dy); return [(-dy / l) * half, (dx / l) * half] })
  const rims = s.x.map((x, i) => [1, -1].map((e) => flat(x + e * sides[i][0], s.y[i] + e * sides[i][1], z?.[i] ?? 0)))
  const floor = z && s.x.map((x, i) => flat(x, s.y[i], 0)), order = s.x.map((_, i) => i).sort((i, j) => all[j][2] - all[i][2]) // far pieces first
  const edge = 500 * Math.ceil(size / 500), squares: Point[][] = [] // of 500 m
  for (let v = -edge; v <= edge; v += 500) squares.push([flat(v, -edge, 0), flat(v, edge, 0)], [flat(-edge, v, 0), flat(edge, v, 0)])
  const arrows = Array.from({ length: 12 }, (_, i) => [flat(...spot((i + 0.5) / 12)), flat(...spot((i + 0.5) / 12 + 0.004))])
  const post = [2.2, -2.2].map((e) => flat(s.x[0] + e * sides[0][0], s.y[0] + e * sides[0][1], z?.[0] ?? 0))
  /** The middle of the picture in the projection, and where it sits on the canvas. */
  const eye = (lap?: number) => (lap === undefined ? [(u0 + u1) / 2, (v0 + v1) / 2, W / 2, (top + H - 26) / 2] : [...flat(...spot(lap)).slice(0, 2), W / 2, H * 0.55])
  return { W, H, n, scale, all, rims, floor, order, squares, arrows, post, eye, spot: (lap: number) => flat(...spot(lap)), north: [-sa, -ca * Math.max(sb, 0.35)], stem: 26 * cb }
}
const onto = (t: Stage, eye: number[]) => (p: Point) => [eye[2] + (p[0] - eye[0]) * t.scale, eye[3] + (p[1] - eye[1]) * t.scale]
const stroke = (g: CanvasRenderingContext2D, p: number[], q: number[]) => { g.beginPath(); g.moveTo(p[0], p[1]); g.lineTo(q[0], q[1]); g.stroke() }

function scenery(g: CanvasRenderingContext2D, t: Stage, eye: number[]) {
  const to = onto(t, eye), { n, W, H } = t, all = t.all.map(to), rims = t.rims.map((r) => r.map(to)), floor = t.floor?.map(to)
  const near = (i: number) => all[i][0] > -80 && all[i][0] < W + 80 && all[i][1] > -80 && all[i][1] < H + 80, order = t.order.filter(near)
  g.clearRect(0, 0, W, H)
  g.strokeStyle = '#2b3946'; g.lineWidth = 1
  for (const [p, q] of t.squares) stroke(g, to(p), to(q))
  const poly = (p: number[][], fill: string, drop = 0) => { g.beginPath(); p.forEach((q, i) => (i ? g.lineTo(q[0], q[1] + drop) : g.moveTo(q[0], q[1] + drop))); g.closePath(); g.fillStyle = g.strokeStyle = fill; g.lineWidth = 0.7; g.fill(); g.stroke() }
  for (const i of order) { const j = (i + 1) % n; floor ? poly([all[i], all[j], floor[j], floor[i]], '#33485c') : poly([rims[i][0], rims[j][0], rims[j][1], rims[i][1]], '#0e151b', 3.5) }
  for (const i of order) { const j = (i + 1) % n, l = Math.round(132 - 34 * Math.max(-1, Math.min(1, t.all[i][2]))); poly([rims[i][0], rims[j][0], rims[j][1], rims[i][1]], `rgb(${l - 22},${l},${l + 16})`) }
  // Direction of travel and the line
  g.lineJoin = g.lineCap = 'round'
  for (const [a, b] of t.arrows) {
    const p = to(a), q = to(b), w = Math.atan2(q[1] - p[1], q[0] - p[0])
    g.strokeStyle = '#19232d'; g.lineWidth = 4.5
    for (let r = 0; r < 2; r++) { g.beginPath(); g.moveTo(p[0] - 5 * Math.cos(w - 0.75), p[1] - 5 * Math.sin(w - 0.75)); g.lineTo(p[0], p[1]); g.lineTo(p[0] - 5 * Math.cos(w + 0.75), p[1] - 5 * Math.sin(w + 0.75)); g.stroke(); g.strokeStyle = '#f1f5f7'; g.lineWidth = 1.8 }
  }
  g.strokeStyle = '#ffd45e'; g.lineWidth = 3; stroke(g, to(t.post[0]), to(t.post[1]))
  // Scale and north, from the same projection seen from above
  const nx = W - 24, ny = H - 24, [ax, ay] = t.north, al = Math.hypot(ax, ay)
  g.font = "600 12px 'Archivo Variable', system-ui, sans-serif"; g.textBaseline = 'middle'
  g.strokeStyle = g.fillStyle = '#a9bac7'; g.lineWidth = 2; stroke(g, [nx - (ax / al) * 9, ny - (ay / al) * 9], [nx + (ax / al) * 9, ny + (ay / al) * 9])
  g.fillText('N', nx + (ax / al) * 17 - 4, ny + (ay / al) * 17); g.fillText('Squares: 500 m', 10, H - 13)
}

/** Cars: a post on the track with the colour of the team on top. The names that matter most find room first. */
function actors(g: CanvasRenderingContext2D, t: Stage, eye: number[], marks: Mark[], code: string) {
  const to = onto(t, eye), { W, H } = t, taken: number[][] = []
  g.lineJoin = g.lineCap = 'round'; g.font = "600 12px 'Archivo Variable', system-ui, sans-serif"; g.textBaseline = 'middle'
  const text = (s: string, x: number, y: number, colour: string) => {
    const w = g.measureText(s).width, r = [x - 2, y - 7, x + w + 2, y + 7]
    if (r[0] < 0 || r[2] > W || r[1] < 0 || r[3] > H || taken.some((o) => r[0] < o[2] && r[2] > o[0] && r[1] < o[3] && r[3] > o[1])) return false
    taken.push(r); g.strokeStyle = '#19232d'; g.lineWidth = 3.5; g.strokeText(s, x, y); g.fillStyle = colour; g.fillText(s, x, y); return true
  }
  const pins = marks.map((m) => { const p = t.spot(m.lap), [x, y] = to(p); return { ...m, x, foot: y, y: y - t.stem * p[3], far: p[2], r: (m.code === code ? 7.5 : 5.5) * p[3], name: m.down ? `${m.code} +${m.down}` : m.code } }).filter((m) => m.x > -20 && m.x < W + 20 && m.foot > -20 && m.foot < H + 40)
  for (const m of pins.sort((p, q) => q.far - p.far)) {
    const on = m.code === code
    g.strokeStyle = on ? '#f1f5f7' : '#a9bac7'; g.lineWidth = on ? 2 : 1.2; stroke(g, [m.x, m.foot], [m.x, m.y])
    g.beginPath(); g.arc(m.x, m.y, m.r, 0, 7); g.fillStyle = m.pit ? '#19232d' : m.colour; g.fill()
    g.strokeStyle = m.pit ? m.colour : on ? '#f1f5f7' : '#0e151b'; g.lineWidth = m.pit || on ? 2.4 : 1.2; g.stroke()
    taken.push([m.x - m.r, m.y - m.r, m.x + m.r, m.y + m.r])
  }
  const rank = (m: (typeof pins)[0]) => (m.code === code ? -2 : m.first ? -1 : -m.lap / 1000)
  for (const m of [...pins].sort((p, q) => rank(p) - rank(q))) { const w = g.measureText(m.name).width; for (const [x, y] of [[m.x + m.r + 4, m.y], [m.x - m.r - 5 - w, m.y], [m.x - w / 2, m.y - m.r - 9]]) if (text(m.name, x, y, m.code === code ? '#ffffff' : '#d5dfe6')) break }
  for (const p of t.post.map(to)) if (text('Start line', p[0] + 8, p[1] + 9, '#ffd45e') || text('Start line', p[0] - 68, p[1] + 9, '#ffd45e')) break
}
