import { useEffect, useRef, useState, type ReactNode } from 'react'

export type Kind = 'measured' | 'estimated' | 'predicted' | 'simulated'
export const COLOURS = ['var(--c1)', 'var(--c2)', 'var(--c3)', 'var(--c4)', 'var(--c5)', 'var(--c6)']
export const pct = (v: number) => (v > 0 && v < 0.01 ? '<1%' : v > 0.99 && v < 1 ? '>99%' : `${Math.round(v * 100)}%`)
export const signed = (v: number, d = 2) => (+v.toFixed(d) > 0 ? '+' : +v.toFixed(d) < 0 ? '−' : '') + Math.abs(v).toFixed(d)
export const lapTime = (s: number | null) => (s == null ? '–' : `${Math.floor(s / 60)}:${(s % 60).toFixed(3).padStart(6, '0')}`)
export const venue = (c: string) => ({ red_bull_ring: 'Red Bull Ring', americas: 'Austin', rodriguez: 'Mexico City', villeneuve: 'Montréal', vegas: 'Las Vegas', madring: 'Madrid', catalunya: 'Barcelona', losail: 'Lusail', albert_park: 'Melbourne', marina_bay: 'Singapore' })[c] ?? c.replace(/_/g, ' ').replace(/\b\w/g, (m) => m.toUpperCase())

export function useApi<T>(url: string | null, body?: unknown) {
  const [state, set] = useState<{ url?: string; data?: T; error?: string }>({})
  const key = url === null ? null : url + (body ? JSON.stringify(body) : '')
  useEffect(() => {
    if (key === null || url === null) return
    const stop = new AbortController()
    fetch('/api/v1' + url, { signal: stop.signal, ...(body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {}) })
      .then(async (r) => {
        const data = await r.json()
        if (!r.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'The request was not valid.')
        set({ url: key, data })
      })
      .catch((e) => { if (e.name !== 'AbortError') set({ url: key, error: e instanceof TypeError ? 'The Pitwall server is not responding. Start it with START.cmd, then reload.' : e.message }) })
    return () => stop.abort()
  }, [key])
  const fresh = state.url === key
  return { data: fresh ? state.data : undefined, last: state.data, error: fresh ? state.error : undefined, loading: key !== null && !fresh }
}

export const State = ({ error, what = 'Loading' }: { error?: string; what?: string }) => <div className={'state' + (error ? ' bad' : '')} role="status">{error ?? what + '…'}</div>

export function Panel({ title, kind, note, children }: { title: string; kind?: Kind | Kind[]; note?: ReactNode; children: ReactNode }) {
  const kinds = kind ? [kind].flat() : []
  return <section className="panel"><div className="head"><h2>{title}</h2><span>{kinds.map((k) => <span key={k} className={'tag ' + k} style={{ marginLeft: 12 }}>{k}</span>)}</span></div>{children}{note && <p className="note">{note}</p>}</section>
}

export function Pick({ label, value, options, onChange }: { label: string; value: string | number; options: [string | number, string][]; onChange: (v: string) => void }) {
  return <label className="field">{label}<select aria-label={label} style={{ color: 'var(--ink)' }} value={value} onChange={(e) => onChange(e.target.value)}>{options.map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select></label>
}

export type Series = { name: string; color: string; points: [number, number | null][]; dash?: boolean }
type Props = { series: Series[]; x: [number, number]; y?: [number, number]; height?: number; xLabel: string; format: (v: number) => string; xFormat?: (v: number) => string; label: string; cursor?: number; onPick?: (x: number) => void; hover?: number | null; onHover?: (x: number | null) => void; step?: boolean; ends?: boolean; zero?: boolean }

const ticks = (a: number, b: number, n: number) => {
  const raw = (b - a) / n, p = 10 ** Math.floor(Math.log10(raw)), step = [1, 2, 5, 10].map((k) => k * p).find((s) => s >= raw)!
  return Array.from({ length: 30 }, (_, i) => +(Math.ceil(a / step - 1e-9) * step + i * step).toFixed(6)).filter((v) => v <= b + 1e-9)
}

export function Lines({ series, x, y, height = 260, xLabel, format, xFormat = String, label, cursor, onPick, hover, onHover, step, ends, zero }: Props) {
  const box = useRef<HTMLDivElement>(null)
  const [w, setW] = useState(600)
  const [own, setOwn] = useState<number | null>(null)
  useEffect(() => {
    const o = new ResizeObserver(([e]) => setW(Math.max(260, e.contentRect.width)))
    o.observe(box.current!)
    return () => o.disconnect()
  }, [])
  const all = series.flatMap((s) => s.points.map((p) => p[1]).filter((v): v is number => v != null))
  const lo = Math.min(...all, ...(zero ? [0] : [])), hi = Math.max(...all, ...(zero ? [0] : []))
  const pad = (hi - lo || 1) * 0.07
  const [y0, y1] = y ?? (all.length ? [lo - pad, hi + pad] : [0, 1])
  const L = 46, R = ends ? 52 : 12, T = 8, B = 38
  const X = (v: number) => L + ((v - x[0]) / (x[1] - x[0] || 1)) * (w - L - R), Y = (v: number) => T + ((y1 - v) / (y1 - y0 || 1)) * (height - T - B)
  const at = hover !== undefined ? hover : own
  const move = onHover ?? setOwn
  const toX = (e: { clientX: number }) => {
    const r = box.current!.getBoundingClientRect()
    return Math.min(x[1], Math.max(x[0], x[0] + ((e.clientX - r.left - L) / (w - L - R)) * (x[1] - x[0])))
  }
  const near = (s: Series, v: number) => s.points.reduce<[number, number | null] | null>((b, p) => (p[1] != null && (!b || Math.abs(p[0] - v) < Math.abs(b[0] - v)) ? p : b), null)
  const path = (s: Series) => {
    let d = '', open = false, last = 0
    for (const [a, b] of s.points) {
      if (b == null) { open = false; continue }
      d += open ? (step ? `L${X(a).toFixed(1)} ${Y(last).toFixed(1)}` : '') + `L${X(a).toFixed(1)} ${Y(b).toFixed(1)}` : `M${X(a).toFixed(1)} ${Y(b).toFixed(1)}`
      open = true; last = b
    }
    return d
  }
  const tags = ends ? series.flatMap((s) => { const p = s.points.findLast((q) => q[1] != null); return p ? [{ s, x: X(p[0]), y: Y(p[1]!) }] : [] }).sort((a, b) => a.y - b.y) : []
  for (let i = 1; i < tags.length; i++) tags[i].y = Math.max(tags[i].y, tags[i - 1].y + 14)
  const over = tags.length ? Math.max(0, tags[tags.length - 1].y - (height - B)) : 0
  if (over) for (let i = tags.length - 1, m = height - B; i >= 0; i--, m -= 14) tags[i].y = Math.min(tags[i].y, m)
  const rows = at == null ? [] : series.flatMap((s) => { const p = near(s, at); return p && Math.abs(p[0] - at) <= (x[1] - x[0]) / 20 ? [{ s, p }] : [] }).sort((a, b) => b.p[1]! - a.p[1]!)
  const inside = at != null && at >= x[0] && at <= x[1]
  return <div className="chart" ref={box}>
    <svg viewBox={`0 0 ${w} ${height}`} height={height} role="img" aria-label={label} onPointerMove={(e) => move(toX(e))} onPointerLeave={() => move(null)} onClick={(e) => onPick?.(toX(e))} style={{ cursor: onPick ? 'pointer' : undefined }}>
      {ticks(y0, y1, 4).map((v) => <g key={v}><path d={`M${L} ${Y(v)}H${w - R}`} stroke="var(--line)" strokeOpacity={zero && v === 0 ? 1 : 0.55} /><text x={L - 7} y={Y(v) + 4} textAnchor="end">{format(v)}</text></g>)}
      {ticks(x[0], x[1], w < 480 ? 4 : 8).map((v) => <text key={v} x={X(v)} y={height - B + 17} textAnchor="middle">{xFormat(v)}</text>)}
      <text x={(L + w - R) / 2} y={height - 3} textAnchor="middle">{xLabel}</text>
      {cursor !== undefined && <path d={`M${X(cursor)} ${T}V${height - B}`} stroke="var(--ink)" strokeOpacity=".55" />}
      {series.map((s) => <path key={s.name} d={path(s)} fill="none" stroke={s.color} strokeWidth="2" strokeLinejoin="round" strokeDasharray={s.dash ? '5 4' : undefined} />)}
      {tags.map((t) => <text key={t.s.name} x={Math.min(t.x + 7, w - R + 7)} y={t.y + 4} style={{ fill: 'var(--ink)', fontWeight: 600 }}>{t.s.name}</text>)}
      {inside && <path d={`M${X(at)} ${T}V${height - B}`} stroke="var(--soft)" strokeDasharray="2 3" />}
      {rows.map(({ s, p }) => <circle key={s.name} cx={X(p[0])} cy={Y(p[1]!)} r="4" fill={s.color} stroke="var(--panel)" strokeWidth="2" />)}
    </svg>
    {inside && rows.length > 0 && hover === undefined && <div className="tip" style={{ top: 4, ...(X(at) > w / 2 ? { right: w - X(at) + 12 } : { left: X(at) + 12 }) }}>
      <div className="soft">{xLabel} {xFormat(Math.round(rows[0].p[0]))}</div>{rows.map(({ s, p }) => <div key={s.name}><span className="chip" style={{ background: s.color }} /><b>{format(p[1]!)}</b> {s.name}</div>)}
    </div>}
  </div>
}

export const Legend = ({ series }: { series: Series[] }) => <div className="legend">{series.map((s) => <span key={s.name}><i style={{ background: s.color }} />{s.name}</span>)}</div>
export const Prob = ({ v }: { v: number }) => <div className="prob"><span><i style={{ width: `${v * 100}%` }} /></span><b style={{ fontWeight: 560 }}>{pct(v)}</b></div>
export const Tyre = ({ c }: { c: string }) => <span className={'t ' + c[0]} title={c.toLowerCase()} aria-label={c.toLowerCase()}>{c[0]}</span>
