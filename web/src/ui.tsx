import { useCallback, useEffect, useRef, useState, useSyncExternalStore, type CSSProperties, type ReactNode } from 'react'
import { pct } from './format'
import { net } from './store'

export type Kind = 'measured' | 'estimated' | 'predicted' | 'simulated'
export const COLOURS = ['var(--c1)', 'var(--c2)', 'var(--c3)', 'var(--c4)', 'var(--c5)', 'var(--c6)']
export { lapTime, pct, signed } from './format'
export const venue = (c: string) => ({ red_bull_ring: 'Red Bull Ring', americas: 'Austin', rodriguez: 'Mexico City', villeneuve: 'Montréal', vegas: 'Las Vegas', madring: 'Madrid', catalunya: 'Barcelona', losail: 'Lusail', albert_park: 'Melbourne', marina_bay: 'Singapore' })[c] ?? c.replace(/_/g, ' ').replace(/\b\w/g, (m) => m.toUpperCase())

/** An answer of the server. `data` always belongs to the question asked now. `last` may belong to an older one and is only for pages that say which.
 * `wait` holds a question back until the choice has rested for so many ms. `slot` lets one question of a kind run at a time. */
export function useApi<T>(url: string | null, body?: unknown, { wait = 0, slot }: { wait?: number; slot?: string } = {}) {
  const key = url === null ? '-' : url + (body ? JSON.stringify(body) : '')
  const answer = useSyncExternalStore(useCallback((f: () => void) => net.watch(key, f), [key]), () => net.peek(key))
  const last = useRef<T>(undefined)
  useEffect(() => {
    if (url === null) return
    const ask = () => net.want(key, { url, slot, init: body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : undefined })
    if (!wait || net.peek(key).data !== undefined) return ask()
    let drop: (() => void) | undefined
    const rest = setTimeout(() => { drop = ask() }, wait)
    return () => { clearTimeout(rest); drop?.() }
  }, [key]) // everything else is part of the key
  const data = answer.data as T | undefined
  useEffect(() => { if (data !== undefined) last.current = data }, [data])
  return { data, last: data ?? last.current, error: answer.error, loading: url !== null && data === undefined && !answer.error, again: () => net.again(key) }
}

export const State = ({ error, what = 'Loading', again }: { error?: string; what?: string; again?: () => void }) => <div className={'state' + (error ? ' bad' : '')} role="status">{error ?? what + '…'}{error && again && <> <button onClick={again}>Try again</button></>}</div>
export const Tag = ({ kind }: { kind: Kind }) => <span className={'tag ' + kind}>{kind}</span>

export function Panel({ title, kind, note, children }: { title: string; kind?: Kind | Kind[]; note?: ReactNode; children: ReactNode }) {
  const kinds = kind ? [kind].flat() : []
  return <section className="panel"><div className="head"><h2>{title}</h2><span className="tags">{kinds.map((k) => <Tag key={k} kind={k} />)}</span></div>{children}{note && <p className="note">{note}</p>}</section>
}

export function Pick({ label, value, options, onChange }: { label: string; value: string | number; options: [string | number, string][]; onChange: (v: string) => void }) {
  return <label className="field">{label}<select aria-label={label} style={{ color: 'var(--ink)' }} value={value} onChange={(e) => onChange(e.target.value)}>{options.map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select></label>
}

/** Size of an element, kept up to date, zero until it is on the page. Give the first value to `ref`, the last holds the element. */
export function useSize() {
  const [size, set] = useState<readonly [number, number]>([0, 0]), el = useRef<HTMLDivElement>(null)
  const ref = useCallback((node: HTMLDivElement | null) => {
    el.current = node
    if (!node) return
    const o = new ResizeObserver(([e]) => { const w = Math.floor(e.contentRect.width), h = Math.floor(e.contentRect.height); set((s) => (s[0] === w && s[1] === h ? s : [w, h])) })
    o.observe(node)
    return () => o.disconnect()
  }, [])
  return [ref, size[0], size[1], el] as const
}
export const useWidth = () => { const [ref, w, , el] = useSize(); return [ref, w, el] as const }

/** A box for wide tables. While something is hidden in it, it can be chosen with the Tab key and moved with the arrows. */
export function Scroll({ children, style }: { children: ReactNode; style?: CSSProperties }) {
  const box = useRef<HTMLDivElement>(null), [hides, set] = useState(false)
  useEffect(() => {
    const el = box.current!, look = () => set(el.scrollWidth > el.clientWidth + 1 || el.scrollHeight > el.clientHeight + 1), o = new ResizeObserver(look)
    o.observe(el); if (el.firstElementChild) o.observe(el.firstElementChild)
    return () => o.disconnect()
  }, [])
  return <div className="scroll" ref={box} style={style} {...(hides ? { tabIndex: 0, 'data-scroll': true } : {})}>{children}</div>
}

/** The same values as a table, for everyone who cannot read them off the picture. It is built only when opened. */
export function Numbers({ label, head, rows }: { label: string; head: string[]; rows: () => (string | number)[][] }) {
  const [open, set] = useState(false), all = open ? rows() : [], every = Math.ceil(all.length / 200)
  return <details className="numbers" onToggle={(e) => set(e.currentTarget.open)}><summary aria-label={`Numbers: ${label}`}>Numbers</summary>
    {open && <div className="scroll" tabIndex={0} data-scroll role="region" aria-label={label}><table><thead><tr>{head.map((h, k) => <th key={k}>{h}</th>)}</tr></thead><tbody>{all.filter((_, k) => k % every === 0).map((r, k) => <tr key={k}>{r.map((c, j) => <td key={j}>{c}</td>)}</tr>)}</tbody></table>{every > 1 && <p className="note">Every {every}th row of {all.length}.</p>}</div>}</details>
}

/** A `quiet` series is background: thin, grey and without a label. */
export type Series = { name: string; color: string; points: [number, number | null][]; dash?: boolean; quiet?: boolean }
type Props = { series: Series[]; x: [number, number]; y?: [number, number]; height?: number; xLabel: string; format: (v: number) => string; xFormat?: (v: number) => string; label: string; cursor?: number; onPick?: (x: number) => void; hover?: number | null; onHover?: (x: number | null) => void; step?: boolean; ends?: boolean; zero?: boolean }

export const ticks = (a: number, b: number, n: number) => {
  const raw = Math.max(b - a, 1e-9) / n, p = 10 ** Math.floor(Math.log10(raw)), step = [1, 2, 5, 10].map((k) => k * p).find((s) => s >= raw)!
  return Array.from({ length: 30 }, (_, i) => +(Math.ceil(a / step - 1e-9) * step + i * step).toFixed(6)).filter((v) => v <= b + 1e-9)
}

/** `y` may run downwards, for example with the leader on top. */
export function Lines({ series, x, y, height = 260, xLabel, format, xFormat = String, label, cursor, onPick, hover, onHover, step, ends, zero }: Props) {
  const [ref, width, box] = useWidth(), w = Math.max(260, width || 600)
  const [own, setOwn] = useState<number | null>(null)
  const named = series.filter((s) => !s.quiet), all = named.flatMap((s) => s.points.filter((p) => p[0] >= x[0] && p[0] <= x[1]).map((p) => p[1]).filter((v): v is number => v != null))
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
  const inY = (v: number) => (v - y0) * (v - y1) <= 1e-9
  const tags = ends ? named.flatMap((s) => { const p = s.points.findLast((q) => q[1] != null && q[0] <= x[1]); return p && p[0] >= x[0] && inY(p[1]!) ? [{ s, x: X(p[0]), y: Y(p[1]!) }] : [] }).sort((a, b) => a.y - b.y) : []
  for (let i = 1; i < tags.length; i++) tags[i].y = Math.max(tags[i].y, tags[i - 1].y + 14)
  const over = tags.length ? Math.max(0, tags[tags.length - 1].y - (height - B)) : 0
  if (over) for (let i = tags.length - 1, m = height - B; i >= 0; i--, m -= 14) tags[i].y = Math.min(tags[i].y, m)
  const rows = at == null ? [] : named.flatMap((s) => { const p = near(s, at); return p && Math.abs(p[0] - at) <= (x[1] - x[0]) / 20 ? [{ s, p }] : [] }).sort((a, b) => b.p[1]! - a.p[1]!)
  const inside = at != null && at >= x[0] && at <= x[1]
  const table = () => { const has = named.map((s) => new Map(s.points)); return [...new Set(named.flatMap((s) => s.points.map((p) => p[0])))].sort((a, b) => a - b).map((v) => [xFormat(v), ...has.map((m) => { const q = m.get(v); return q == null ? '–' : format(q) })]) }
  return <div className="chart" ref={ref}>
    <svg viewBox={`0 0 ${w} ${height}`} height={height} role="img" aria-label={label} onPointerMove={(e) => move(toX(e))} onPointerLeave={() => move(null)} onClick={(e) => onPick?.(toX(e))} style={{ cursor: onPick ? 'pointer' : undefined }}>
      {ticks(Math.min(y0, y1), Math.max(y0, y1), 4).map((v) => <g key={v}><path d={`M${L} ${Y(v)}H${w - R}`} stroke="var(--line)" strokeOpacity={zero && v === 0 ? 1 : 0.55} /><text x={L - 7} y={Y(v) + 4} textAnchor="end">{format(v)}</text></g>)}
      {ticks(x[0], x[1], w < 480 ? 4 : 8).map((v) => <text key={v} x={X(v)} y={height - B + 17} textAnchor="middle">{xFormat(v)}</text>)}
      <text x={(L + w - R) / 2} y={height - 3} textAnchor="middle">{xLabel}</text>
      <svg x={L - 2} y={T - 2} width={w - L - R + 4} height={height - T - B + 4} viewBox={`${L - 2} ${T - 2} ${w - L - R + 4} ${height - T - B + 4}`}>
        {series.map((s) => <path key={s.name} d={path(s)} fill="none" stroke={s.color} strokeWidth={s.quiet ? 1 : 2} strokeOpacity={s.quiet ? 0.45 : 1} strokeLinejoin="round" strokeDasharray={s.dash ? '5 4' : undefined} />)}
        {cursor !== undefined && <path d={`M${X(cursor)} ${T}V${height - B}`} stroke="var(--ink)" strokeOpacity=".55" />}
      </svg>
      {tags.map((t) => <text key={t.s.name} x={Math.min(t.x + 7, w - R + 7)} y={t.y + 4} style={{ fill: 'var(--ink)', fontWeight: 600 }}>{t.s.name}</text>)}
      {inside && <path d={`M${X(at)} ${T}V${height - B}`} stroke="var(--soft)" strokeDasharray="2 3" />}
      {inside && rows.filter(({ p }) => inY(p[1]!)).map(({ s, p }) => <circle key={s.name} cx={X(p[0])} cy={Y(p[1]!)} r="4" fill={s.color} stroke="var(--panel)" strokeWidth="2" />)}
    </svg>
    {inside && rows.length > 0 && hover === undefined && <div className="tip" style={{ top: 4, ...(X(at) > w / 2 ? { right: w - X(at) + 12 } : { left: X(at) + 12 }) }}>
      <div className="soft">{xLabel} {xFormat(Math.round(rows[0].p[0]))}</div>{rows.map(({ s, p }) => <div key={s.name}><span className="chip" style={{ background: s.color }} /><b>{format(p[1]!)}</b> {s.name}</div>)}
    </div>}
    <Numbers label={label} head={[xLabel, ...named.map((s) => s.name)]} rows={table} />
  </div>
}

export const Legend = ({ series }: { series: Series[] }) => <div className="legend">{series.filter((s) => !s.quiet).map((s) => <span key={s.name}><i style={{ background: s.color }} />{s.name}</span>)}</div>
export const Prob = ({ v }: { v: number }) => <div className="prob"><span><i style={{ width: `${v * 100}%` }} /></span><b style={{ fontWeight: 560 }}>{pct(v)}</b></div>
export const Tyre = ({ c }: { c: string }) => <span className={'t ' + c[0]} title={c.toLowerCase()} role="img" aria-label={c.toLowerCase()}>{c[0]}</span>
