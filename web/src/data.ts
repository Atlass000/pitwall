import { contenders, type Timeline } from './laps.ts'

/** What the server sends about one race. Rows are laps of the first car, columns are cars in the order of `codes`. The page holds the whole race at once,
 * so whatever is shown must be cut at the chosen lap. */
export type RaceItem = { season: number; round: number; race: string; date: string; forecast: boolean; circuit: string }
export type Entrant = { code: string; driver: string; constructor: string; driver_number: number; grid: number; team_colour: string | null }
export type RaceData = {
  season: number; round: number; race: string; circuit: string; date: string; laps: number; timeline: Timeline; codes: string[]; order: number[][]; gap: number[][]; alive: boolean[][]; untimed: [number, string][]; stops: number[][]; tyre_age: number[][]; cuts: number[]
  entrants: Entrant[]
  stints: { driver_number: number; lap_start: number; lap_end: number; compound: string; tyre_age_at_start: number }[]; messages: { date: number; lap_number: number | null; category: string; flag: string | null; message: string }[]
  weather: { date: number; air_temperature: number; track_temperature: number; rainfall: number }[]; neutral: { kind: 'SC' | 'VSC' | 'RED'; start: number; end: number | null }[]
  forecast: null | { model: string; win: number[][]; podium: number[][]; points: number[][]; position: number[][]; baseline_win: number[][]; pit: number[][] }
}
/** What was known about each car. `known` is the first lap that may show it, `start` and `after` count the car's own laps. */
export type Tyres = { start: number; known: number; compound: string; age: number }
export type Pit = { after: number; known: number; lane: number | null; still: number | null }
export type Facts = { codes: string[]; done: number[][]; down: number[][]; pits: Pit[][]; tyres: Tyres[][] }

/** The last row that is a picture of the race. The one at the flag is the result, which comes from elsewhere. */
export const row = (d: RaceData, lap: number) => Math.min(lap, d.cuts.length) - 1
export const seen = <T extends { known: number }>(list: T[] | undefined, lap: number) => (list ?? []).filter((x) => x.known <= lap)
export const tyreAt = (r: Facts | undefined, car: number, lap: number) => seen(r?.tyres[car], lap).at(-1)
export const leader = (d: RaceData, lap: number) => d.order[row(d, lap)].indexOf(1)
/** Laps on the present tyres. Without a tyre record: laps since the car last left the pits. */
export function tyreAge(d: RaceData, r: Facts, car: number, lap: number) {
  const done = r.done[row(d, lap)][car], set = tyreAt(r, car, lap)
  return set ? done - set.start + 1 + set.age : done - (seen(r.pits[car], lap).at(-1)?.after ?? 0)
}
/** The driver a page is about. Without a choice it is the leader of lap 1, so it stays the same while the replay runs, or the present leader if that car is out. */
export function chosen(d: RaceData, code: string, lap: number) {
  const i = d.codes.indexOf(code), first = d.order[0].indexOf(1)
  return i >= 0 ? i : d.alive[row(d, lap || 1)][first] ? first : leader(d, lap || 1)
}
/** Cars as they run after a lap, the ones without times at the end. */
export const running = (d: RaceData, lap: number) => { const o = d.order[row(d, lap)]; return d.codes.map((_, i) => i).sort((a, b) => o[a] - o[b]) }
/** Laps a car had completed when the leader finished `lap`. At the flag all its laps are known. */
export const doneBy = (d: RaceData, r: Facts, car: number, lap: number) => (lap > d.cuts.length ? Infinity : lap < 1 ? 0 : r.done[row(d, lap)][car])
export const colour = (d: RaceData, car: number) => { const c = d.entrants.find((e) => e.code === d.codes[car])?.team_colour; return c ? '#' + c : 'var(--line)' }

/** A driver has one colour in every chart: the main contenders their own, the chosen one white if it has none. */
const HUES = ['var(--c1)', 'var(--c2)', 'var(--c3)', 'var(--c4)', 'var(--c5)', 'var(--c6)'], mixed = new WeakMap<RaceData, { lap: number; slots: (number | null)[] }>()
export function slots(d: RaceData, lap: number) {
  const old = mixed.get(d), upto = Math.min(lap, d.cuts.length)
  if (old?.lap === upto) return old.slots
  const now = { lap: upto, slots: d.forecast && upto > 0 ? contenders(d.forecast.win, upto, HUES.length) : [] }
  mixed.set(d, now)
  return now.slots
}
export const hue = (d: RaceData, lap: number, car: number, none = 'var(--ink)') => { const k = slots(d, lap).indexOf(car); return k < 0 ? none : HUES[k] }
