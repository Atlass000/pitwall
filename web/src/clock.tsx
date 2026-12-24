import { useEffect, useMemo, useRef, useState, type PointerEvent } from 'react'
import type { Facts, RaceData, RaceItem } from './data'
import { laps } from './format'
import { within, type RaceState } from './laps'
import { SPEEDS, type Sel } from './player'
import { clock, useClock } from './store'
import { CAUTION, JUMPS, cautions, events, follow, next, pan, steps, whole, zoom, type Jump, type Span } from './timeline'
import { Pick, useApi } from './ui'

/** The chosen race, for every page that needs it. The answer is shared, so changing the page does not load it again. */
export function useRace({ season, round }: Sel) {
  const race = useApi<RaceData>(`/races/${season}/${round}`), facts = useApi<Facts>(`/replay/${season}/${round}`), d = race.data
  useEffect(() => { if (d) clock.open(season, round, d.timeline.rows.length - 1) }, [d, season, round])
  return { d, r: facts.data, error: race.error, again: race.again, missing: facts.error }
}

export function RacePicker({ races, sel }: { races: RaceItem[]; sel: Sel }) {
  const seasons = [...new Set(races.map((r) => r.season))].sort((a, b) => b - a), first = (season: number) => races.find((r) => r.season === season)?.round ?? 1
  return <><Pick label="Season" value={sel.season} options={seasons.map((s) => [s, String(s)])} onChange={(v) => clock.pick({ season: +v, round: first(+v) })} />
    <Pick label="Race" value={sel.round} options={races.filter((r) => r.season === sel.season).map((r) => [r.round, `${r.round}. ${r.race}`])} onChange={(v) => clock.pick({ round: +v })} /></>
}

const STATE: Record<RaceState, string> = { PRE_RACE: 'Before the start', FORMATION_LAP: 'Formation lap', RACING: 'Racing', SAFETY_CAR: 'Safety car', VIRTUAL_SAFETY_CAR: 'Virtual safety car', RED_FLAG: 'Red flag', SUSPENDED: 'Race stopped', RESTARTING: 'Restarting', FINAL_LAP: 'Last lap', FINISHED: 'Chequered flag', CLASSIFIED: 'Official result' }
const status = (d: RaceData, lap: number) => {
  const now = d.timeline.rows[lap], left = now.laps_to_go, { scheduled, at_start } = d.timeline
  return STATE[now.state] + (left > 1 && lap > 0 ? `, ${left} laps to go` : left === 1 ? `${now.state === 'FINAL_LAP' ? '' : ', last lap'}, 1 lap to go` : '') + (lap > 0 && now.distance < scheduled ? `. Shortened from ${scheduled} laps${at_start < scheduled ? ' before the start' : ''}` : '')
}

const LETTERS = 'pitwall.letters'
export const lettersOn = () => { try { return localStorage.getItem(LETTERS) !== 'off' } catch { return true } }
const HELP: [string, string][] = [['Space or K', 'play or pause'], ['← →', 'one lap back or forward'], ['Shift and ← →', 'ten laps back or forward'], ['Home, End', 'first lap or flag, with the timeline chosen'], ['G', 'go to a lap by its number'], ['S', 'next pit stop of any car'], ['T', 'next pit stop of the chosen driver'], ['C', 'next caution'], ['L', 'next new leader'], ['P', 'next change of place of the chosen driver'], ['Shift and one of these five', 'the one before'], ['+ and −', 'zoom in or out'], ['0', 'the whole race'], ['< and >', 'slower or faster'], ['?', 'show or hide this list']]
const JUMP: Record<string, Jump> = { s: 'any', t: 'mine', c: 'caution', l: 'lead', p: 'place' }
const PATH = { play: 'M7 4.5v15L19 12z', pause: 'M7 5h3.5v14H7zM13.5 5H17v14h-3.5z', back: 'M16 5v14L6 12z', forward: 'M8 5v14l10-7z', left: 'M14 6l-6 6 6 6', right: 'M10 6l6 6-6 6' }
export const Icon = ({ name }: { name: keyof typeof PATH }) => <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path d={PATH[name]} {...(name === 'left' || name === 'right' ? { fill: 'none', stroke: 'currentColor', strokeWidth: 2 } : { fill: 'currentColor' })} /></svg>

/** `range` holds the laps this page can show. The scale runs to the distance as known at the chosen lap, so an early end stays a surprise. */
export function Clock({ d, r, range, car, usual = 1 }: { d: RaceData; r?: Facts; range: [number, number]; car: number; usual?: number }) {
  const { sel, playing, speed, last, view: near } = useClock(), lap = within(sel.lap, range), rows = d.timeline.rows, flag = rows.length - 1, total = rows[Math.min(lap, flag - 1)].distance, view = near ?? whole(total)
  const [kind, setKind] = useState<Jump>('any'), [said, say] = useState(''), [help, setHelp] = useState(false), [more, setMore] = useState(false), [letters, setLetters] = useState(lettersOn), [typed, setTyped] = useState('')
  const slider = useRef<HTMLInputElement>(null), number = useRef<HTMLInputElement>(null)
  const code = d.codes[car] ?? '', list = useMemo(() => Object.fromEntries((Object.keys(JUMPS) as Jump[]).map((k) => [k, events(d, r, k, car)])) as Record<Jump, ReturnType<typeof events>>, [d, r, car])
  const missing = (k: Jump) => (k === 'caution' ? !d.timeline.messages : k === 'any' || k === 'mine') && (k === 'caution' || !r)
  const title = (k: Jump) => JUMPS[k] + (k === 'mine' || k === 'place' ? ` of ${code}` : '') + (missing(k) ? ', not recorded' : '')

  const setView = (f: (v: Span) => Span) => { const v = f(clock.get().view ?? whole(total)); clock.look(v[1] - v[0] >= total ? null : v) }
  useEffect(() => { clock.speed(usual, true) }, [usual])
  useEffect(() => { if (clock.get().view) setView((v) => follow(v, lap, total)) }, [lap, total])

  const go = (to: number, words = '') => {
    clock.pick({ lap: within(to, range) })
    say(to > flag && to <= total ? `There is no lap ${to}. The race ended after lap ${flag}.` : to > total || to < 0 ? `There is no lap ${to}. This race has ${laps(total)}.` : to > range[1] ? `This page ends at lap ${range[1]}, the last one before the flag.` : words)
  }
  const step = (by: number) => { clock.pause(); by > 0 && lap >= range[1] && range[1] < flag ? say('The flag comes next. It is on the page Race replay.') : go(within(lap + by, [range[0], total])) }
  const jump = (k: Jump, back: boolean) => {
    if (missing(k)) return say(`${JUMPS[k]}: not recorded for this race.`)
    const to = next(list[k], lap, back)
    to ? go(to.lap, `Lap ${to.lap}: ${to.text}.`) : say(`${JUMPS[k]}${k === 'mine' || k === 'place' ? ` of ${code}` : ''}: none ${back ? 'before' : 'after'} lap ${lap}.`)
  }
  const toggle = () => (playing ? clock.pause() : (say(''), clock.play()))
  const faster = (by: number) => { const k = SPEEDS.findIndex(([v]) => v === speed); clock.speed(SPEEDS[within(k + by, [0, SPEEDS.length - 1])][0]) }

  const act = (e: KeyboardEvent) => {
    const el = e.target as HTMLElement, own = el === slider.current, key = e.key.length === 1 ? e.key.toLowerCase() : e.key
    if (e.defaultPrevented || e.ctrlKey || e.altKey || e.metaKey || (!own && el.closest('input, select, textarea, [role=separator], [role=scrollbar], [data-scroll]'))) return
    const done = () => {
      if (key === 'ArrowLeft' || key === 'ArrowRight') return step((key === 'ArrowLeft' ? -1 : 1) * (e.shiftKey ? 10 : 1)), true
      if (own && (key === 'ArrowDown' || key === 'ArrowUp')) return step(key === 'ArrowDown' ? -1 : 1), true
      if (own && (key === 'PageDown' || key === 'PageUp')) return step(key === 'PageDown' ? -10 : 10), true
      if (own && (key === 'Home' || key === 'End')) return go(key === 'Home' ? range[0] : range[1] < flag ? range[1] : total), true
      if (key === ' ') return !el.closest('button, a, summary') && (toggle(), true)
      if (key === '?') return setHelp((v) => !v), true
      if (!letters) return false
      if (JUMP[key]) return setKind(JUMP[key]), jump(JUMP[key], e.shiftKey), true
      if (key === 'k') return toggle(), true
      if (key === 'g') return setMore(true), setTimeout(() => number.current?.select()), true
      if (key === '+' || key === '=') return setView((v) => zoom(v, 2, lap, total)), true
      if (key === '-') return setView((v) => zoom(v, 0.5, lap, total)), true
      if (key === '0') return setView(() => whole(total)), true
      if (key === '<' || key === '>') return faster(key === '<' ? -1 : 1), true
      return false
    }
    if (done()) e.preventDefault()
  }
  const latest = useRef(act)
  latest.current = act
  useEffect(() => { const f = (e: KeyboardEvent) => latest.current(e); document.addEventListener('keydown', f); return () => document.removeEventListener('keydown', f) }, [])

  const size = view[1] - view[0], close = size < total, end = last > 0 && sel.lap >= last
  return <section className={'panel clock' + (help ? ' open' : '') + (more ? ' more' : '')} aria-label="Race clock">
    <div className="lapno">{lap === 0 ? 'Grid' : lap} <small>{lap === 0 ? `${total} laps` : `of ${lap === flag ? flag : total}`}</small></div>
    <p className="note status" role="status" aria-live={playing ? 'off' : 'polite'} data-state={rows[lap].state}>{status(d, lap)}</p>
    <Track d={d} lap={lap} range={range} total={total} flag={flag} car={car} list={list} missing={missing} view={view} setView={setView} go={go} slider={slider} />
    <div className="zoom" role="group" aria-label="Part of the race in view">
      <button className="icon" aria-label="Zoom out" title="Zoom out" disabled={!close} onClick={() => setView((v) => zoom(v, 0.5, lap, total))}>−</button><button className="icon" aria-label="Zoom in" title="Zoom in" disabled={size <= 8} onClick={() => setView((v) => zoom(v, 2, lap, total))}>+</button>
      <button className="icon" aria-label="Show earlier laps" title="Show earlier laps" disabled={view[0] <= 0} onClick={() => setView((v) => pan(v, -size / 2, total))}><Icon name="left" /></button><button className="icon" aria-label="Show later laps" title="Show later laps" disabled={view[1] >= total} onClick={() => setView((v) => pan(v, size / 2, total))}><Icon name="right" /></button>
      <button aria-label="All laps" title="Show the whole race" disabled={!close} onClick={() => setView(() => whole(total))}>All</button></div>
    <div className="controls"><div className="keys">
      <button className="icon" aria-label="Back one lap" title="Back one lap" disabled={lap <= range[0]} onClick={() => step(-1)}><Icon name="back" /></button>
      <button className={'play' + (end && !playing ? ' end' : '')} aria-label={playing ? 'Pause' : end ? 'Play again from lap 1' : 'Play'} disabled={!last} onClick={toggle}><Icon name={playing ? 'pause' : 'play'} /><span>{playing ? 'Pause' : end ? 'Play again' : 'Play'}</span></button>
      <button className="icon" aria-label="Forward one lap" title="Forward one lap" disabled={lap >= flag} onClick={() => step(1)}><Icon name="forward" /></button>
      <label className="speed"><span className="quiet">Playing speed</span><select aria-label="Playing speed" value={speed} onChange={(e) => clock.speed(+e.target.value)}>{SPEEDS.map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select></label>
      <button className="show" aria-expanded={more} onClick={() => setMore(!more)}>More</button>
    </div>
    <div className="extra">
      <button disabled={lap === 1 && !playing} onClick={() => { clock.pause(); go(1) }}>Restart</button>
      <form onSubmit={(e) => { e.preventDefault(); if (typed.trim()) go(Math.round(+typed)); setTyped(''); slider.current?.focus({ preventScroll: true }) }}><label htmlFor="goto">Go to lap</label><input id="goto" ref={number} type="number" inputMode="numeric" min={range[0]} max={total} required value={typed} onChange={(e) => setTyped(e.target.value)} /><button>Go</button></form>
      <div className="jump" role="group" aria-label="Jump to an event"><label htmlFor="jump">Jump to</label><select id="jump" value={kind} onChange={(e) => setKind(e.target.value as Jump)}>{(Object.keys(JUMPS) as Jump[]).map((k) => <option key={k} value={k} disabled={missing(k)}>{title(k)}</option>)}</select>
        <button aria-label={`Previous: ${title(kind)}`} onClick={() => jump(kind, true)}>Previous</button><button aria-label={`Next: ${title(kind)}`} onClick={() => jump(kind, false)}>Next</button></div>
      <button aria-expanded={help} aria-controls="keyhelp" onClick={() => setHelp(!help)}>Keys</button>
    </div></div>
    <p className="note said" role="status">{said}</p>
    {help && <div id="keyhelp" className="help"><h3>Keys</h3><dl>{HELP.map(([k, t]) => <div key={k}><dt>{k}</dt><dd>{t}</dd></div>)}</dl>
      <p className="note">On the timeline: click or drag to choose a lap, turn the wheel or pinch to zoom, hold Shift and turn the wheel, or drag the bar below it, to move the view. A mark shows only what had happened by the chosen lap.</p>
      <label><input type="checkbox" checked={letters} onChange={(e) => { setLetters(e.target.checked); try { localStorage.setItem(LETTERS, e.target.checked ? 'on' : 'off') } catch { /* it lasts until the page closes */ } }} /> Single letters and signs work as keys. Arrows and Space always do.</label></div>}
  </section>
}

type TrackProps = { d: RaceData; lap: number; range: [number, number]; total: number; flag: number; car: number; list: Record<Jump, { lap: number; text: string }[]>; missing: (k: Jump) => boolean; view: Span; setView: (f: (v: Span) => Span) => void; go: (lap: number) => void; slider: React.RefObject<HTMLInputElement | null> }
const TOP = 30, LANE = 14, GAP = 4, BOX = TOP + 3 * LANE + 2 * GAP // pixels

/** The timeline: a mark for every lap, and three lanes with the events so far. A real slider lies under it for keys and screen readers. */
function Track({ d, lap, range, total, flag, car, list, missing, view, setView, go, slider }: TrackProps) {
  const box = useRef<HTMLDivElement>(null), [w, setW] = useState(0), [hover, setHover] = useState<number | null>(null)
  const fingers = useRef(new Map<number, number>()), begin = useRef<number | null>(null), scrolled = useRef(0)
  const side = w < 520 ? 34 : 74, px = Math.max(0.1, (w - side - 26) / (view[1] - view[0])), X = (k: number) => 13 + (k - view[0]) * px, size = steps(px)
  const lapAt = (x: number) => view[0] + (x - (box.current?.getBoundingClientRect().left ?? 0) - side - 13) / px
  const cap = (v: number) => within(Math.round(v), [range[0], total])

  useEffect(() => { const o = new ResizeObserver(([e]) => setW(e.contentRect.width)); o.observe(box.current!); return () => o.disconnect() }, [])
  // The wheel zooms here, unless it is already scrolling the page or there is nothing left to zoom. React cannot stop the page from scrolling, so this one is added by hand.
  const turn = (e: WheelEvent) => {
    if (e.timeStamp - scrolled.current < 250) return
    const sideways = e.shiftKey ? e.deltaY || e.deltaX : Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : 0, whole = view[1] - view[0] >= total
    if (sideways ? whole : whole && e.deltaY > 0) return
    e.preventDefault()
    setView((v) => (sideways ? pan(v, (sideways * (v[1] - v[0])) / 1200, total) : zoom(v, Math.exp(-e.deltaY / 400), lapAt(e.clientX), total)))
  }
  const wheel = useRef(turn)
  wheel.current = turn
  useEffect(() => {
    const el = box.current!, f = (e: WheelEvent) => wheel.current(e), s = () => { scrolled.current = performance.now() }
    el.addEventListener('wheel', f, { passive: false }); addEventListener('scroll', s, { passive: true })
    return () => { el.removeEventListener('wheel', f); removeEventListener('scroll', s) }
  }, [])

  const down = (e: PointerEvent<HTMLDivElement>) => {
    if (e.button) return
    e.currentTarget.setPointerCapture(e.pointerId)
    fingers.current.set(e.pointerId, e.clientX)
    begin.current = fingers.current.size === 1 ? e.clientX : null // a second finger means zoom, not a lap
    slider.current?.focus({ preventScroll: true })
    if (e.pointerType === 'mouse') go(cap(lapAt(e.clientX)))
  }
  const move = (e: PointerEvent<HTMLDivElement>) => {
    const f = fingers.current
    setHover(e.pointerType === 'mouse' || f.size === 1 ? cap(lapAt(e.clientX)) : null)
    if (!f.has(e.pointerId)) return
    const was = [...f.values()]
    f.set(e.pointerId, e.clientX)
    if (f.size === 1 && begin.current != null && (e.pointerType === 'mouse' || Math.abs(e.clientX - begin.current) > 6)) { const to = cap(lapAt(e.clientX)); if (to !== lap) go(to) }
    if (f.size !== 2) return
    const is = [...f.values()], middle = (was[0] + was[1]) / 2, shift = (is[0] + is[1]) / 2 - middle
    setView((v) => pan(zoom(v, Math.max(20, Math.abs(is[0] - is[1])) / Math.max(20, Math.abs(was[0] - was[1])), lapAt(middle), total), -shift / px, total))
  }
  const up = (e: PointerEvent<HTMLDivElement>) => {
    if (begin.current != null && e.type === 'pointerup' && e.pointerType !== 'mouse' && Math.abs(e.clientX - begin.current) <= 6) go(cap(lapAt(e.clientX))) // a tap
    fingers.current.delete(e.pointerId)
    begin.current = null
    if (e.pointerType !== 'mouse') setHover(null)
  }

  const from = Math.floor(view[0]), to = Math.ceil(view[1]), every = (n: number) => Array.from({ length: Math.floor(to / n) - Math.ceil(from / n) + 1 }, (_, k) => (Math.ceil(from / n) + k) * n)
  const ticks = (low: number, high: number) => every(size.mark).filter((k) => k >= low && k <= high).map((k) => `M${X(k).toFixed(1)} ${k % size.number ? 21 : 16}V26`).join('')
  const numbers = every(size.number).filter((k) => k <= total && (total - k) * px >= 24).concat(total <= to ? [total] : [])
  const y = (lane: number) => TOP + lane * (LANE + GAP), code = d.codes[car], shown = Math.min(lap, d.cuts.length), narrow = w < 520
  const led = d.order.slice(0, shown).reduce<{ who: string; a: number; b: number }[]>((o, x, t) => { const who = d.codes[x.indexOf(1)], e = o.at(-1); e?.who === who ? (e.b = t + 1) : o.push({ who, a: t + 1, b: t + 1 }); return o }, [])
  const out = d.alive.slice(0, shown).findLastIndex((x) => x[car]) + 2, here = hover == null || hover > lap ? [] : [...new Set((['caution', 'lead', 'mine', 'place', 'any'] as Jump[]).flatMap((k) => list[k].filter((m) => m.lap === hover).map((m) => m.text)))]
  return <div className="line" id="timeline" ref={box} data-from={view[0].toFixed(2)} data-to={view[1].toFixed(2)} onMouseDown={(e) => e.preventDefault()} onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up} onPointerLeave={() => setHover(null)}>
    <input ref={slider} className="ghost" type="range" aria-label="Lap" min={range[0]} max={range[1] < flag ? total - 1 : total} value={lap} aria-valuetext={lap === 0 ? 'Before the start' : `Lap ${lap} of ${lap === flag ? flag : total}, ${status(d, lap).toLowerCase()}`} onChange={(e) => go(+e.target.value)} />
    {w > 0 && <svg width={w} height={BOX} aria-hidden="true">
      {[narrow ? 'SC' : 'Cautions', narrow ? '1st' : 'Leader', code].map((t, k) => <text key={k} x="0" y={y(k) + 11}>{t}</text>)}
      <svg x={side} width={w - side} height={BOX}>
        {[0, 1, 2].map((k) => <g key={k}><rect x={X(0)} y={y(k)} width={total * px} height={LANE} fill="var(--ground)" />{k !== 1 && <rect x={X(0)} y={y(k)} width={Math.min(lap, k === 2 ? Math.max(1, out) : lap) * px} height={LANE} fill="var(--raised)" />}</g>)}
        <path d={ticks(0, lap)} stroke="var(--soft)" /><path d={ticks(lap + 1, total)} stroke="var(--later)" />
        {numbers.map((k) => <text key={k} x={X(k)} y="11" textAnchor="middle" className={k <= lap ? '' : 'later'}>{k}</text>)}
        {missing('caution') ? <text x={X(Math.max(0, view[0])) + 6} y={y(0) + 11}>not recorded for this race</text> : cautions(d).filter((c) => c.from <= lap).map((c) => { const a = X(c.from - 0.5), b = Math.max(a + Math.max(4, px / 2), X(Math.min(c.to - 0.5, lap))); return <g key={c.kind + c.from} className={c.kind}><rect x={a} y={y(0)} width={b - a} height={LANE} rx="2" />{b - a > (c.kind === 'VSC' ? 30 : 62) && <text x={(a + b) / 2} y={y(0) + 11} textAnchor="middle">{c.kind === 'VSC' ? 'VSC' : CAUTION[c.kind]}</text>}</g> })}
        {led.map((s) => { const a = X(s.a === 1 ? 0 : s.a - 0.5) + 1, b = X(Math.min(s.b + 0.5, lap)) - 1; return b > a && <g key={s.a}><rect x={a} y={y(1)} width={b - a} height={LANE} rx="2" fill="var(--line)" />{b - Math.max(a, 13) > 32 && <text x={Math.max(a, 13) + 4} y={y(1) + 11} className="on">{s.who}</text>}</g> })}
        {list.place.filter((m) => m.lap <= shown).map((m) => { const up = d.order[m.lap - 1][car] < d.order[m.lap - 2][car]; return <path key={m.lap} d={up ? `M${X(m.lap)} ${y(2) + 1}v6` : `M${X(m.lap)} ${y(2) + LANE - 1}v-6`} stroke={up ? 'var(--ink)' : 'var(--soft)'} strokeWidth="2" /> })}
        {list.mine.filter((m) => m.lap <= lap).map((m) => <path key={m.lap} className="stop" d={`M${X(m.lap)} ${y(2) + 1}l6 6-6 6-6-6z`} />)}
        {out <= shown && <text x={X(out) + 4} y={y(2) + 11}>{d.untimed.some(([k, c]) => k === shown && c === code) ? 'no lap yet' : 'no more lap times'}</text>}
        {lap === flag && total > flag && <g><rect x={X(flag)} y={TOP} width={(total - flag) * px} height={BOX - TOP} fill="var(--panel)" /><text x={X(flag) + 6} y={y(1) + 11}>not run</text></g>}
        {hover != null && hover !== lap && <path d={`M${X(hover)} 14V${BOX}`} stroke="var(--soft)" strokeDasharray="2 3" />}
        <path d={`M${X(lap)} 22V${BOX}`} stroke="var(--ink)" strokeWidth="2" /><path d={`M${X(lap) - 6} 13h12v6l-6 6-6-6z`} fill="var(--ink)" />
      </svg>
    </svg>}
    <Strip view={view} total={total} lap={lap} setView={setView} side={side} />
    {hover != null && <div className="tip" style={X(hover) > (w - side) / 2 ? { right: w - side - X(hover) + 10 } : { left: side + X(hover) + 10 }}><b>{hover === 0 ? 'Grid' : `Lap ${hover}`}</b>{hover > lap ? <span className="soft"> not played yet</span> : here.map((t) => <div key={t}>{t}</div>)}</div>}
  </div>
}

/** Where the view stands in the race. It works like a scroll bar, and its ends can be pulled. */
function Strip({ view, total, lap, setView, side }: { view: Span; total: number; lap: number; setView: (f: (v: Span) => Span) => void; side: number }) {
  const box = useRef<HTMLDivElement>(null), hold = useRef<{ x: number; part: string } | null>(null), size = view[1] - view[0], pc = (v: number) => `${(100 * v) / total}%`
  const move = (e: PointerEvent) => {
    if (!hold.current) return
    const by = ((e.clientX - hold.current.x) * total) / (box.current!.clientWidth || 1), { part } = hold.current
    hold.current.x = e.clientX
    setView((v) => (part === 'all' ? pan(v, by, total) : zoom(v, (v[1] - v[0]) / Math.max(1, v[1] - v[0] + (part === 'from' ? -by : by)), part === 'from' ? v[1] : v[0], total)))
  }
  const key = (e: React.KeyboardEvent) => {
    const by = { ArrowLeft: -1, ArrowRight: 1, PageUp: -size, PageDown: size, Home: -total, End: total }[e.key]
    if (by) { e.preventDefault(); setView((v) => pan(v, by, total)) }
  }
  const stop = (e: PointerEvent) => { e.stopPropagation(); hold.current = null }
  return <div className="strip" ref={box} style={{ marginLeft: side + 13, marginRight: 13 }} onMouseDown={(e) => e.stopPropagation()}
    onPointerDown={(e) => { e.stopPropagation(); e.currentTarget.setPointerCapture(e.pointerId); const part = (e.target as HTMLElement).dataset.part, r = box.current!.getBoundingClientRect(); hold.current = { x: e.clientX, part: part ?? 'all' }; if (!part) setView((v) => pan(v, ((e.clientX - r.left) / r.width) * total - (v[0] + v[1]) / 2, total)) }}
    onPointerMove={(e) => { e.stopPropagation(); move(e) }} onPointerUp={stop} onPointerCancel={stop}>
    <i style={{ left: pc(lap) }} />
    <div role="scrollbar" tabIndex={0} aria-label="Laps in view" aria-orientation="horizontal" aria-controls="timeline" aria-valuemin={0} aria-valuemax={total} aria-valuenow={Math.round(view[0])} aria-valuetext={`Laps ${Math.round(view[0])} to ${Math.round(view[1])}`} data-part="all" style={{ left: pc(view[0]), width: pc(size) }} onKeyDown={key}><b data-part="from" /><b data-part="to" /></div></div>
}
