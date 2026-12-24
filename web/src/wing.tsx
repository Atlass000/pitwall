import { useEffect, useMemo, useRef, useState } from 'react'
import { COLOURS, Legend, Lines, Panel, Pick, State, useApi, type Series } from './ui'

type Case = { id: string; height: number | null; scale: number; cells: number; cl: number; cd: number; converged: boolean; reason: string; iterations: number; solver: string }
type Check = { alpha: number; level: number; cells: number; cl: number; cd: number; converged: boolean; reason: string }
type Study = { nasa: Record<string, { cl: [number, number]; cd: [number, number] }>; wing: { section: string; angle_deg: number; reynolds: number }; validation: Check[]; wing_cases: Case[] }
type Wing = { x: number[]; y: number[]; cp: number[]; field: { box: [number, number, number, number]; shape: [number, number]; speed: number[] } | null }

/** Blue for suction, grey at zero, orange for pressure. */
const LOW = [37, 125, 224], MID = [150, 163, 174], HIGH = [238, 116, 54]
const mix = (a: number[], b: number[], t: number) => a.map((v, i) => Math.round(v + (b[i] - v) * t))
const heat = (cp: number) => { const t = Math.max(-1, Math.min(1, cp < 0 ? cp / 4 : cp)); return t < 0 ? mix(MID, LOW, -t) : mix(MID, HIGH, t) }
const label = (h: number | null) => (h == null ? 'Free air, no ground' : `${h} chords above the ground`)

export function WingView() {
  const { data, error } = useApi<Study>('/cfd')
  const [id, setId] = useState('')
  const fine = data?.wing_cases.filter((c) => c.scale === 1) ?? []
  const case_ = fine.find((c) => c.id === id) ?? fine.find((c) => c.height === 0.2) ?? fine[0]
  const wing = useApi<Wing>(case_ ? `/cfd/wing/${case_.id}` : null)
  if (!data) return <State error={error} what="Loading the CFD study" />
  const scales = [...new Set(data.wing_cases.map((c) => c.scale))].sort()
  const curve = (key: 'cl' | 'cd'): Series[] => scales.map((s, i) => ({ name: s === 1 ? 'Fine mesh' : 'Coarse mesh', color: COLOURS[i], dash: i > 0, points: data.wing_cases.filter((c) => c.scale === s && c.height != null && c.converged).map((c) => [c.height!, Math.abs(c[key])]) }))
  const free = fine.find((c) => c.height == null), best = fine.filter((c) => c.height != null && c.converged).sort((a, b) => a.cl - b.cl)[0], w = wing.data ?? wing.last
  const worst = Math.max(0, ...fine.map((f) => { const c = data.wing_cases.find((x) => x.height === f.height && x.scale !== 1); return c ? Math.abs(f.cl / c.cl - 1) : 0 }))
  return <>
    {best && free && <Panel title={`Downforce peaks between 0.15 and 0.2 chords above the ground`} kind="simulated" note={`A solved flow around an upside-down ${data.wing.section.replace(' inverted', '')} section at ${data.wing.angle_deg}°, over a road moving with the air. Two-dimensional, steady, Reynolds number ${(data.wing.reynolds / 1e6).toFixed(0)} million. It shows the physics of a front wing, not any real car: no end plates, no wheels, no second element. The fine mesh puts the peak at 0.2 and the coarse mesh at 0.15.`}>
      <div className="facts"><div><b>{Math.abs(best.cl).toFixed(2)}</b><span>highest downforce coefficient, fine mesh</span></div><div><b>{Math.abs(free.cl).toFixed(2)}</b><span>in free air</span></div><div><b>{(100 * (best.cl / free.cl - 1)).toFixed(0)}%</b><span>more from the ground</span></div><div><b>{Math.abs(best.cl / best.cd).toFixed(0)}</b><span>downforce per unit of drag</span></div></div>
      {worst > 0.05 && <p style={{ color: 'var(--alert)' }}>Close to the road the answer still depends on the mesh, by up to {(100 * worst).toFixed(0)}%. Trust the shape of the curve more than the exact values there.</p>}
      <div className="cols"><div><h3>Downforce coefficient</h3><Legend series={curve('cl')} /><Lines series={curve('cl')} x={[0, 1]} height={230} xLabel="Height above the ground, chords" format={(v) => v.toFixed(1)} label="Downforce against ride height" /></div><div><h3>Drag coefficient</h3><Legend series={curve('cd')} /><Lines series={curve('cd')} x={[0, 1]} height={230} xLabel="Height above the ground, chords" format={(v) => v.toFixed(2)} label="Drag against ride height" zero /></div></div></Panel>}
    {case_ && <><div className="bar"><Pick label="Wing height" value={case_.id} options={fine.map((c) => [c.id, label(c.height) + (c.converged ? '' : ', not converged')])} onChange={setId} /></div>
      {!w ? <State error={wing.error} what="Loading the wing surface" /> : <div className="cols"><Panel title="Pressure on the wing" kind="simulated" note="Drag to turn it, or use the slider. The span is drawn for the eye only, because the solution is two-dimensional."><Solid w={w} height={case_.height} /><Scale /></Panel>
        <Panel title="Pressure along the chord" kind="simulated" note="Downforce is the area between the lines. The suction side faces the road."><Chord w={w} />{w.field && <Field w={w} />}</Panel></div>}</>}
    <Panel title="Does the solver get a known case right?" kind="simulated" note="NACA 0012 at Mach 0.15 and Reynolds number 6 million, against the range of seven codes published by NASA on a much finer grid. Lift agrees closely. Drag is still falling as the grid gets finer, so treat drag here as too high."><div className="scroll"><table><thead><tr><th>Angle</th><th>Cells</th><th>Lift</th><th>NASA range</th><th>Drag</th><th>NASA range</th><th className="l">Converged</th></tr></thead><tbody>{data.validation.slice().sort((a, b) => a.alpha - b.alpha || a.level - b.level).map((c) => { const n = data.nasa[c.alpha]; return <tr key={`${c.alpha}/${c.level}`}><td>{c.alpha}°</td><td>{c.cells.toLocaleString('en')}</td><td>{Math.abs(c.cl) < 1e-4 ? '0.000' : c.cl.toFixed(3)}</td><td>{n.cl[1] === 0 ? 'zero by symmetry' : `${n.cl[0].toFixed(3)} to ${n.cl[1].toFixed(3)}`}</td><td>{c.cd.toFixed(4)}</td><td>{n.cd[0].toFixed(4)} to {n.cd[1].toFixed(4)}</td><td className="l">{c.converged ? 'yes' : `no: ${c.reason}`}</td></tr> })}</tbody></table></div></Panel></>
}

const Scale = () => <div className="legend"><span>suction</span><span>{[-4, -3, -2, -1, 0, 0.35, 0.7, 1].map((v) => <i key={v} style={{ background: `rgb(${heat(v)})`, width: 24, height: 8, margin: 0 }} />)}</span><span>pressure</span></div>

function Chord({ w }: { w: Wing }) {
  const nose = w.x.indexOf(Math.min(...w.x)), tail = w.x.indexOf(Math.max(...w.x)), n = w.x.length
  const walk = (a: number, b: number) => { const out: [number, number][] = []; for (let i = a; ; i = (i + 1) % n) { out.push([w.x[i], w.cp[i]]); if (i === b) break } return out }
  const sides = [walk(nose, tail), walk(tail, nose).reverse()], mean = (s: [number, number][]) => s.reduce((a, p) => a + p[1], 0) / s.length
  sides.sort((a, b) => mean(a) - mean(b))
  const series = [{ name: 'Road side', color: COLOURS[0], points: sides[0] }, { name: 'Top side', color: COLOURS[1], points: sides[1] }]
  return <><Legend series={series} /><Lines series={series} x={[0, 1]} height={230} xLabel="Distance along the chord" format={(v) => v.toFixed(0)} xFormat={(v) => v.toFixed(1)} label="Pressure coefficient along the chord" zero /></>
}

function Solid({ w, height }: { w: Wing; height: number | null }) {
  const ref = useRef<HTMLCanvasElement>(null), [turn, setTurn] = useState(-38), [tilt, setTilt] = useState(-24), drag = useRef<[number, number] | null>(null)
  const n = w.x.length
  useEffect(() => {
    const c = ref.current!, g = c.getContext('2d')!, W = c.width, H = c.height
    const a = (turn * Math.PI) / 180, b = (tilt * Math.PI) / 180, floor = height == null ? null : Math.min(...w.y) - height, mid = (Math.min(...w.y) + Math.max(...w.y)) / 2
    const at = (x: number, y: number, z: number) => { const X = x - 0.5, Y = y - mid, p = X * Math.cos(a) + z * Math.sin(a), d = -X * Math.sin(a) + z * Math.cos(a); const v = Y * Math.cos(b) + d * Math.sin(b), k = 4 / (4 + d * Math.cos(b) - Y * Math.sin(b)); return [W / 2 + p * k * W * 0.47, H * 0.46 - v * k * W * 0.47, d * Math.cos(b) - Y * Math.sin(b)] }
    g.clearRect(0, 0, W, H)
    const road = () => { if (floor != null && height! <= 0.5) { g.strokeStyle = '#3a4b5a'; g.lineWidth = 2; for (let i = 0; i <= 10; i++) for (const [p, q] of [[at(-0.3 + i * 0.16, floor, -0.8), at(-0.3 + i * 0.16, floor, 0.8)], [at(-0.3, floor, -0.8 + i * 0.16), at(1.3, floor, -0.8 + i * 0.16)]]) { g.beginPath(); g.moveTo(p[0], p[1]); g.lineTo(q[0], q[1]); g.stroke() } } }
    if (tilt >= 0) road()
    const faces: { p: number[][]; d: number; c: string }[] = []
    for (let i = 0; i < n; i++) { const j = (i + 1) % n, p = [at(w.x[i], w.y[i], -0.7), at(w.x[j], w.y[j], -0.7), at(w.x[j], w.y[j], 0.7), at(w.x[i], w.y[i], 0.7)]; faces.push({ p, d: p.reduce((s, q) => s + q[2], 0), c: `rgb(${heat((w.cp[i] + w.cp[j]) / 2)})` }) }
    for (const z of [-0.7, 0.7]) { const p = w.x.map((x, i) => at(x, w.y[i], z)); faces.push({ p, d: (4 * p.reduce((s, q) => s + q[2], 0)) / n, c: '#2b3946' }) }
    for (const f of faces.sort((p, q) => q.d - p.d)) { g.beginPath(); f.p.forEach((q, i) => (i ? g.lineTo(q[0], q[1]) : g.moveTo(q[0], q[1]))); g.closePath(); g.fillStyle = g.strokeStyle = f.c; g.lineWidth = 1; g.fill(); g.stroke() }
    if (tilt < 0) road() // seen from below, the road is in front of the wing
  }, [w, turn, tilt, height, n])
  return <><canvas ref={ref} width={1100} height={620} role="img" aria-label="Three-dimensional view of the wing coloured by pressure" style={{ width: '100%', cursor: 'grab', touchAction: 'pan-y' }} onPointerDown={(e) => { drag.current = [e.clientX, e.clientY]; e.currentTarget.setPointerCapture(e.pointerId) }} onPointerUp={() => (drag.current = null)} onPointerMove={(e) => { if (!drag.current) return; const [x, y] = drag.current; drag.current = [e.clientX, e.clientY]; setTurn((t) => t + (e.clientX - x) * 0.4); setTilt((t) => Math.max(-60, Math.min(80, t + (e.clientY - y) * 0.3))) }} />
    <div className="bar"><label className="field" style={{ width: 220 }}>Turn<input type="range" min={-180} max={180} value={Math.max(-180, Math.min(180, Math.round(turn)))} onChange={(e) => setTurn(+e.target.value)} /></label><label className="field" style={{ width: 220 }}>Tilt<input type="range" min={-60} max={80} value={Math.round(tilt)} onChange={(e) => setTilt(+e.target.value)} /></label></div></>
}

function Field({ w }: { w: Wing }) {
  const ref = useRef<HTMLCanvasElement>(null), f = w.field!, [nx, ny] = f.shape
  const top = useMemo(() => Math.max(...f.speed), [f])
  useEffect(() => {
    const c = ref.current!, g = c.getContext('2d')!, image = g.createImageData(nx, ny)
    for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) { const v = f.speed[(ny - 1 - j) * nx + i], k = 4 * (j * nx + i), q = v < 1 ? mix(MID, HIGH, 1 - v) : mix(MID, LOW, Math.min(1, (v - 1) / Math.max(top - 1, 0.1))); image.data.set([...q, 255], k) }
    const small = new OffscreenCanvas(nx, ny); small.getContext('2d')!.putImageData(image, 0, 0)
    g.imageSmoothingEnabled = true; g.drawImage(small, 0, 0, c.width, c.height)
    const X = (x: number) => ((x - f.box[0]) / (f.box[1] - f.box[0])) * c.width, Y = (y: number) => (1 - (y - f.box[2]) / (f.box[3] - f.box[2])) * c.height
    g.beginPath(); w.x.forEach((x, i) => (i ? g.lineTo(X(x), Y(w.y[i])) : g.moveTo(X(x), Y(w.y[i])))); g.closePath(); g.fillStyle = '#19232d'; g.fill()
  }, [w, f, nx, ny, top])
  return <div><h3>Air speed around the wing</h3><canvas ref={ref} width={1000} height={400} role="img" aria-label="Air speed around the wing" style={{ width: '100%', borderRadius: 4 }} /><p className="note">Blue is faster than the free stream, up to {top.toFixed(1)} times. Orange is slower. The road is the lower edge.</p></div>
}
