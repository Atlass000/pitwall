import type { Facts, RaceData } from './data'
import { and } from './format.ts'

/** The part of the race the timeline shows, from one lap to another. */
export type Span = [number, number]
export const NARROW = 8 // laps. Closer than this shows nothing new.

export const whole = (total: number): Span => [0, total]
const fit = (a: number, size: number, total: number): Span => { const s = Math.min(total, Math.max(Math.min(NARROW, total), size)), from = Math.min(total - s, Math.max(0, a)); return [from, from + s] }
/** Zoom around a lap that stays where it is on the screen. `by` above 1 goes closer. */
export const zoom = ([a, b]: Span, by: number, centre: number, total: number): Span => {
  const size = Math.min(total, Math.max(Math.min(NARROW, total), (b - a) / by)), part = (Math.min(b, Math.max(a, centre)) - a) / (b - a)
  return fit(a + part * (b - a) - part * size, size, total)
}
export const pan = ([a, b]: Span, laps: number, total: number): Span => fit(a + laps, b - a, total)
/** Bring a lap back into sight, with some room ahead of it. Nothing moves while it is in sight. */
export const follow = (v: Span, lap: number, total: number): Span => { const size = v[1] - v[0]; return size >= total || (lap >= v[0] && lap <= v[1]) ? v : fit(lap - size * (lap > v[1] ? 0.25 : 0.75), size, total) }

/** The closest steps between marks and between numbers that can still be told apart at so many pixels a lap. */
export const steps = (px: number) => ({ mark: [1, 2, 5, 10].find((s) => s * px >= 3) ?? 10, number: [1, 5, 10, 20, 50].find((s) => s * px >= 30) ?? 100 })

export type Mark = { lap: number; text: string }
export const JUMPS = { any: 'Pit stop, any car', mine: 'Pit stop', caution: 'Caution', lead: 'New leader', place: 'Change of place' } as const
export type Jump = keyof typeof JUMPS
export const CAUTION = { SC: 'Safety car', VSC: 'Virtual safety car', RED: 'Red flag' } as const

/** Cautions as the page knows them: from the first lap that shows one to the first lap that shows its end. */
export const cautions = (d: Pick<RaceData, 'timeline' | 'neutral'>) => {
  const rows = d.timeline.rows, first = (s: number) => { const k = rows.findIndex((r) => r.at != null && r.at >= s); return k < 0 ? rows.length : k }
  return d.neutral.filter((n) => n.end == null || n.end > 0).map((n) => ({ kind: n.kind, from: first(n.start), to: n.end == null ? rows.length : first(n.end) })).filter((n) => n.from < rows.length)
}

/** Every event of one kind, in order. The caller shows only those up to the chosen lap. */
export function events(d: RaceData, r: Facts | undefined, kind: Jump, car: number): Mark[] {
  const o = d.order, code = d.codes
  const stops = (i: number) => (r?.pits[i] ?? []).map((p) => { const t = r!.tyres[i].find((x) => x.known === p.known); return { lap: p.known, text: `${code[i]} left the pits${t && t.known ? ` on ${t.compound.toLowerCase()} tyres` : ''}` } })
  if (kind === 'caution') return cautions(d).map((c) => ({ lap: c.from, text: CAUTION[c.kind] }))
  if (kind === 'mine') return stops(car)
  if (kind === 'lead') return o.flatMap((x, t) => (t && x.indexOf(1) !== o[t - 1].indexOf(1) ? [{ lap: t + 1, text: `${code[x.indexOf(1)]} leads` }] : []))
  if (kind === 'place') return o.flatMap((x, t) => (t && d.alive[t][car] && x[car] !== o[t - 1][car] ? [{ lap: t + 1, text: `${code[car]} from ${o[t - 1][car]} to ${x[car]}` }] : []))
  const all = new Map<number, string[]>()
  code.forEach((c, i) => stops(i).forEach((m) => all.set(m.lap, [...(all.get(m.lap) ?? []), c])))
  return [...all].sort((a, b) => a[0] - b[0]).map(([lap, who]) => ({ lap, text: `${and(who)} left the pits` }))
}
export const next = (list: Mark[], lap: number, back = false) => (back ? list.findLast((m) => m.lap < lap) : list.find((m) => m.lap > lap))
