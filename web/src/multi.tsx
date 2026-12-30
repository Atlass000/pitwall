import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react'
import { Gaps, Places, Stints } from './charts'
import { CircuitBox } from './circuit'
import { Clock, RacePicker, lettersOn, useRace } from './clock'
import { chosen, running, type Facts, type RaceData, type RaceItem } from './data'
import { lapRange, within } from './laps'
import { EVEN, LEAST, MOST, PANELS, START, clean, count, drop, keep, load, name, put, save, share, type Layout, type PanelId, type Saved } from './layout'
import { Compare, Control, Engineer, Grid, Official, Order, Weather, WinChart, useResult } from './panels'
import { useClock } from './store'
import { Advised } from './strategy'
import { Pick, State, Tag, useSize, type Kind } from './ui'

const KINDS: Record<PanelId, Kind[]> = { order: ['measured', 'predicted'], win: ['predicted'], circuit: ['estimated'], strategy: ['simulated'], control: ['measured'], compare: ['measured'], stints: ['measured'], places: ['measured'], gaps: ['measured'], engineer: [] }
const READY: [string, Layout][] = [['Overview', START], ['Tyres and stops', { panels: ['stints', 'strategy', 'order', 'gaps'], split: [55, 60, 50] }], ['Two drivers', { panels: ['compare', 'gaps', 'engineer'], split: [50, 50, 60] }], ['Whole field', { panels: ['places', 'order'], split: [68, 50, 50] }]]
const box = () => localStorage

/** Two to four panels next to each other. They all read the one clock, so they always show the same lap of the same race. */
export function MultiView({ races }: { races: RaceItem[] }) {
  const { sel } = useClock(), { d, r, error, again, missing } = useRace(sel), root = useRef<HTMLDivElement>(null)
  const [saved, set] = useState<Saved>(() => load(box)), [kept, setKept] = useState(true), [title, setTitle] = useState(''), [solo, setSolo] = useState<number | null>(null), [full, setFull] = useState(false), [said, say] = useState('')
  const layout = saved.now, change = (s: Saved) => { set(s); setKept(save(box, s)) }, arrange = (l: Layout) => { setSolo(null); change({ ...saved, now: l }) }, split = (k: number) => (v: number) => change({ ...saved, now: { ...layout, split: layout.split.map((x, j) => (j === k ? share(v) : x)) as Layout['split'] } })

  // Full screen is asked of the browser. If it refuses, or cannot do it, as on some phones, the page fills the window instead.
  const enter = (k: number | null) => { setSolo(k); setFull(true); if (!document.fullscreenElement) root.current?.requestFullscreen?.().catch(() => {}) }
  const leave = () => { setSolo(null); setFull(false); if (document.fullscreenElement) document.exitFullscreen().catch(() => {}) }
  const keys = useRef((_: globalThis.KeyboardEvent) => {})
  keys.current = (e) => {
    if (e.key === 'Escape' && full) return leave()
    if (e.key.toLowerCase() !== 'f' || e.ctrlKey || e.metaKey || e.altKey || !lettersOn() || (e.target as HTMLElement).closest('input, select, textarea')) return
    e.preventDefault(); full ? leave() : enter(null)
  }
  useEffect(() => {
    const key = (e: globalThis.KeyboardEvent) => keys.current(e), over = () => { if (!document.fullscreenElement) { setSolo(null); setFull(false) } }
    document.addEventListener('keydown', key); document.addEventListener('fullscreenchange', over)
    return () => { document.removeEventListener('keydown', key); document.removeEventListener('fullscreenchange', over) }
  }, [])

  const pick = <RacePicker races={races} sel={sel} />
  if (!d) return <><div className="bar">{pick}</div><State error={error} what="Loading the race" again={again} /></>
  const range = lapRange(d.timeline, 'replay'), lap = within(sel.lap, range), car = chosen(d, sel.code, lap), all = [...READY, ...saved.named], same = all.find(([, l]) => JSON.stringify(l) === JSON.stringify(layout))
  const slot = (k: number) => k < layout.panels.length && <Slot key={k} id={layout.panels[k]} at={k} choose={(id) => change({ ...saved, now: put(layout, k, id) })} solo={solo === k} zoom={() => (solo === k ? leave() : enter(k))} d={d} r={r} missing={missing} lap={lap} car={car} />
  const column = (own: number[], k: number) => own.length > 1 ? <>{slot(own[0])}<Splitter label={`Height of ${PANELS[layout.panels[own[0]]]}`} value={layout.split[k]} change={split(k)} />{slot(own[1])}</> : slot(own[0])
  const n = layout.panels.length, [left, right] = n === 4 ? [[0, 2], [1, 3]] : n === 3 ? [[0], [1, 2]] : [[0], [1]], [wide, upper, lower] = layout.split, height = (own: number[], v: number) => ({ '--upper': own.length > 1 ? v : 1, '--lower': 100 - v }) as React.CSSProperties
  return <>
    <div className="bar">{pick}
      <div className="count" role="group" aria-label="Number of panels"><span className="soft">Panels</span>{[2, 3, 4].map((k) => <button key={k} aria-pressed={n === k} onClick={() => arrange(count(layout, k))}>{k}</button>)}</div>
      <Pick label="Layout" value={same?.[0] ?? ''} options={[...(same ? [] : [['', 'Not saved'] as [string, string]]), ...all.map(([t]) => [t, t] as [string, string])]} onChange={(t) => { const l = all.find(([x]) => x === t); if (l) { arrange(clean(l[1]) ?? START); say(`Layout ${t} is on.`) } }} />
      <form className="save" onSubmit={(e) => { e.preventDefault(); const t = name(title); if (!t) return; if (READY.some(([x]) => x === t)) return say(`${t} is a ready-made layout. Choose another name.`); change(keep(saved, t)); setTitle(''); say(`Layout ${t} is saved in this browser.`) }}><label className="field">Save as<input value={title} maxLength={40} required placeholder="My layout" onChange={(e) => setTitle(e.target.value)} /></label><button>Save</button></form>
      {same && !READY.includes(same) && <button onClick={() => { change(drop(saved, same[0])); say(`Layout ${same[0]} is deleted.`) }}>Delete {same[0]}</button>}
      <button onClick={() => { arrange(START); say('The panels are as they were at first. Saved layouts are still there.') }}>Reset</button>
      <button onClick={() => arrange({ ...layout, split: EVEN })}>Even sizes</button>
      <button onClick={() => enter(null)}>Full screen</button>
      <span className="note" role="status">{said}{!kept && ' This browser does not let Pitwall store layouts, so they last until you close the page.'}</span>
    </div>
    <div ref={root} className={'multi' + (full ? ' full' : '')}>
      {full && <button className="leave" onClick={leave}>Leave full screen</button>}
      <Clock key={`${sel.season}/${sel.round}`} d={d} r={r} range={range} car={car} />
      {solo !== null ? <div className="wall one">{slot(solo)}</div> : <div className={`wall n${n}`} style={{ '--left': wide, '--right': 100 - wide } as React.CSSProperties}>
        <div className="part" style={height(left, upper)}>{column(left, 1)}</div>
        <Splitter label={`Size of the first column`} value={wide} change={split(0)} across />
        <div className="part" style={height(right, lower)}>{column(right, 2)}</div>
      </div>}
    </div></>
}

/** The bar between two panels. Drag it, or choose it and use the arrow keys. Enter makes both sides even. */
function Splitter({ label, value, change, across }: { label: string; value: number; change: (v: number) => void; across?: boolean }) {
  const ref = useRef<HTMLDivElement>(null), held = useRef(false)
  // On a narrow screen the columns stand on top of each other, and this bar lies down with them.
  const lies = () => !across || getComputedStyle(ref.current!.parentElement!).flexDirection === 'column'
  const move = (e: PointerEvent) => {
    if (!held.current) return
    const r = ref.current!.parentElement!.getBoundingClientRect()
    change(lies() ? (100 * (e.clientY - r.top)) / r.height : (100 * (e.clientX - r.left)) / r.width)
  }
  const key = (e: KeyboardEvent) => {
    const by = (e.shiftKey ? 10 : 2) * ({ ArrowLeft: -1, ArrowUp: -1, ArrowRight: 1, ArrowDown: 1 }[e.key] ?? 0), to = by ? value + by : e.key === 'Home' ? LEAST : e.key === 'End' ? MOST : e.key === 'Enter' ? 50 : null
    if (to !== null) { e.preventDefault(); change(to) }
  }
  return <div ref={ref} className={'splitter' + (across ? ' across' : '')} role="separator" tabIndex={0} aria-label={label} aria-orientation={across ? 'vertical' : 'horizontal'} aria-valuemin={LEAST} aria-valuemax={MOST} aria-valuenow={Math.round(value)} aria-valuetext={`${Math.round(value)} per cent`} onKeyDown={key} onDoubleClick={() => change(50)}
    onPointerDown={(e) => { if (e.button) return; held.current = true; e.currentTarget.setPointerCapture(e.pointerId) }} onPointerMove={move} onPointerUp={() => (held.current = false)} onPointerCancel={() => (held.current = false)} />
}

type SlotProps = { id: PanelId; at: number; choose: (id: PanelId) => void; solo: boolean; zoom: () => void; d: RaceData; r?: Facts; missing?: string; lap: number; car: number }
function Slot({ id, at, choose, solo, zoom, d, r, missing, lap, car }: SlotProps) {
  const [body, w, h] = useSize(), kinds = KINDS[id].filter((k) => k !== 'predicted' || (d.forecast && !(id === 'order' && lap > d.cuts.length))) // the official result is no forecast
  return <section className="panel slot" aria-label={PANELS[id]}>
    <div className="head"><select aria-label={`Panel ${at + 1}`} value={id} onChange={(e) => choose(e.target.value as PanelId)}>{(Object.keys(PANELS) as PanelId[]).map((k) => <option key={k} value={k}>{PANELS[k]}</option>)}</select><span className="tags">{kinds.map((k) => <Tag key={k} kind={k} />)}</span><button className="icon" aria-pressed={solo} aria-label={`${solo ? 'Leave full screen' : 'Full screen'}: ${PANELS[id]}`} title={solo ? 'Leave full screen' : 'Full screen'} onClick={zoom}><svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d={solo ? 'M9 4v5H4M15 4v5h5M9 20v-5H4M15 20v-5h5' : 'M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5'} fill="none" stroke="currentColor" strokeWidth="2" /></svg></button></div>
    <div className={'body' + (id === 'circuit' ? ' still' : '')} ref={body}>{w > 0 && <Inside id={id} d={d} r={r} missing={missing} lap={lap} car={car} w={w} h={h} />}</div>
  </section>
}

function Inside({ id, d, r, missing, lap, car, w, h }: { id: PanelId; d: RaceData; r?: Facts; missing?: string; lap: number; car: number; w: number; h: number }) {
  const { sel, view, playing, rival } = useClock(), flag = lap > d.cuts.length, { data: result, error, again } = useResult(sel, flag && (id === 'order' || id === 'stints' || id === 'places')), at = { d, r, lap, car }
  const other = d.codes.indexOf(rival) >= 0 && d.codes[car] !== rival ? d.codes.indexOf(rival) : running(d, lap || 1).find((i) => i !== car)!, needs = <State error={missing} what="Loading tyres and stops" />, tall = Math.max(150, h - 32)
  if (id === 'order') return lap === 0 ? <Grid sel={sel} /> : !flag ? <Order {...at} /> : result ? <><h3>Official result</h3><Official r={result} /></> : <State error={error} what="Loading the official result" again={again} />
  if (id === 'win') return <WinChart d={d} lap={lap} car={car} tall={tall} view={view} />
  if (id === 'circuit') return <CircuitBox circuit={d.circuit} season={sel.season} round={sel.round} lap={within(lap, [1, d.cuts.length + 1])} code={d.codes[car]} />
  if (id === 'strategy') return flag ? <p className="note">The race is over. The plans end one lap before the flag.</p> : <Advised d={d} sel={sel} />
  if (id === 'control') return <><Weather d={d} lap={lap} /><Control d={d} lap={lap} /></>
  if (id === 'compare') return <Compare {...at} sel={sel} tall={Math.max(150, h - 208)} />
  if (id === 'stints') return r ? <Stints d={d} r={r} lap={lap} car={car} view={view} tall={tall} result={result} /> : needs
  if (id === 'places') return <Places {...at} view={view} tall={tall} result={result} />
  if (id === 'gaps') return <div className={w > 720 ? 'cols' : 'stack'}><Gaps d={d} lap={lap} car={car} rival={other} view={view} tall={Math.max(130, w > 720 ? h - 62 : (h - 136) / 2)} /></div>
  return <Engineer {...at} sel={sel} playing={playing} />
}
