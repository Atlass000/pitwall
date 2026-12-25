import type { Facts, RaceData } from '../src/data.ts'

/** Invented races for tests of the page logic. They follow the shape of the server's answers and nothing else. */
export const random = (seed: number) => () => ((seed = (seed * 16807) % 2147483647) - 1) / 2147483646
const TYRES = ['SOFT', 'MEDIUM', 'HARD', 'INTERMEDIATE']

export function race(laps: number, cars: number, seed = 1, { recorded = true, forecast = true, ran = laps } = {}): { d: RaceData; r: Facts } {
  const g = random(seed * 7919 + laps), codes = Array.from({ length: cars }, (_, i) => 'C' + String.fromCharCode(65 + Math.floor(i / 26), 65 + (i % 26)))
  const out = codes.map((_, i) => (i > 3 && g() < 0.15 ? 2 + Math.floor(g() * (ran - 3)) : 999)), speed = codes.map((_, i) => 80 + 0.09 * i + g())
  const pits = codes.map((_, i) => { const at = new Set<number>(); for (let k = 0; k < 3; k++) if (g() < 0.7) at.add(3 + Math.floor(g() * (ran - 4))); return [...at].filter((k) => k < out[i]).sort((a, b) => a - b).map((known) => ({ after: known - 1, known, lane: 20 + g(), still: 2 + g() })) })
  const tyres = codes.map((_, i) => (recorded ? [{ start: 1, known: 0, compound: TYRES[Math.floor(g() * 3)], age: 0 }, ...pits[i].map((p) => ({ start: p.known, known: p.known, compound: TYRES[Math.floor(g() * (seed % 3 ? 3 : 4))], age: Math.floor(g() * 4) }))] : []))
  const order: number[][] = [], gap: number[][] = [], alive: boolean[][] = [], done: number[][] = [], down: number[][] = [], total = codes.map((_, i) => 0.3 * i)
  for (let lap = 1; lap < ran; lap++) {
    codes.forEach((_, i) => { total[i] += speed[i] + g() * 1.5 + (pits[i].some((p) => p.known === lap) ? 22 : 0) })
    const on = codes.map((_, i) => lap < out[i]), best = Math.min(...total.filter((_, i) => on[i])), rank = codes.map((_, i) => i).sort((a, b) => +on[b] - +on[a] || total[a] - total[b])
    order.push(codes.map((_, i) => rank.indexOf(i) + 1)); alive.push(on); gap.push(total.map((v) => Math.min(300, Math.max(0, +(v - best).toFixed(2)))))
    done.push(codes.map((_, i) => Math.min(lap, out[i] - 1))); down.push(gap.at(-1)!.map((v) => Math.floor(v / 82)))
  }
  const share = (n: number) => order.map((_, t) => { const w = codes.map((_, i) => (alive[t][i] ? g() ** 3 + 1e-4 : 0)), s = w.reduce((a, b) => a + b, 0); return w.map((v) => (n * v) / s) })
  const rows = Array.from({ length: ran + 1 }, (_, lap) => ({ lap, at: lap ? 82 * lap + 30 : null, state: (lap === 0 ? 'PRE_RACE' : lap === ran ? 'FINISHED' : lap === laps - 1 ? 'FINAL_LAP' : 'RACING') as RaceData['timeline']['rows'][0]['state'], distance: lap === ran ? ran : laps, laps_to_go: lap === ran ? 0 : laps - lap, forecast: lap > 0 && lap < ran }))
  const neutral = recorded ? (['SC', 'VSC', 'RED'] as const).flatMap((kind) => { if (g() < 0.4) return []; const start = 60 + g() * 82 * (ran - 2); return [{ kind, start, end: g() < 0.1 ? null : start + 40 + g() * 400 }] }).sort((a, b) => a.start - b.start) : []
  const d: RaceData = {
    season: forecast ? 2025 : 2023, round: 1, race: 'TEST', circuit: 'test', date: '2025-01-01', laps: ran, timeline: { scheduled: laps, at_start: laps, messages: recorded, rows, transitions: [] }, codes, order, gap, alive, untimed: [], stops: [], tyre_age: [], cuts: rows.slice(1, ran).map((r) => r.at!),
    entrants: codes.map((code, i) => ({ code, driver: `Driver ${code}`, constructor: `Team ${i >> 1}`, driver_number: i + 1, grid: i + 1, team_colour: null })), stints: [], weather: recorded ? [{ date: 0, air_temperature: 20, track_temperature: 30, rainfall: 0 }] : [],
    messages: recorded ? neutral.map((n) => ({ date: n.start, lap_number: 1, category: 'SafetyCar', flag: null, message: n.kind })) : [], neutral,
    forecast: forecast ? { model: 'test model', win: share(1), podium: share(1), points: share(1), position: order, baseline_win: share(1), pit: share(1) } : null,
  }
  return { d, r: { codes, done, down, pits, tyres } }
}

/** The first `lap` laps of one race, with the rest of another. Nothing that a page shows up to that lap may notice. */
export function spliced(a: ReturnType<typeof race>, b: ReturnType<typeof race>, lap: number): ReturnType<typeof race> {
  const rows = <T>(x: T[], y: T[]) => [...x.slice(0, lap), ...y.slice(lap)], known = <T extends { known: number }>(x: T[], y: T[]) => [...x.filter((v) => v.known <= lap), ...y.filter((v) => v.known > lap)]
  const cut = a.d.cuts[lap - 1], f = a.d.forecast, e = b.d.forecast, later = b.d.neutral.filter((n) => n.start > cut)
  return {
    d: {
      ...a.d, laps: b.d.laps, order: rows(a.d.order, b.d.order), gap: rows(a.d.gap, b.d.gap), alive: rows(a.d.alive, b.d.alive), cuts: rows(a.d.cuts, b.d.cuts), messages: [...a.d.messages.filter((m) => m.date <= cut), ...b.d.messages.filter((m) => m.date > cut)],
      neutral: [...a.d.neutral.filter((n) => n.start <= cut).map((n) => (n.end != null && n.end <= cut ? n : { ...n, end: cut + 1000 * (1 + lap) })), ...later],
      timeline: { ...a.d.timeline, rows: [...a.d.timeline.rows.slice(0, lap + 1), ...b.d.timeline.rows.slice(lap + 1)] },
      forecast: f && e ? { ...f, win: rows(f.win, e.win), podium: rows(f.podium, e.podium), points: rows(f.points, e.points), position: rows(f.position, e.position), baseline_win: rows(f.baseline_win, e.baseline_win), pit: rows(f.pit, e.pit) } : null,
    },
    r: { codes: a.r.codes, done: rows(a.r.done, b.r.done), down: rows(a.r.down, b.r.down), pits: a.r.pits.map((p, i) => known(p, b.r.pits[i])), tyres: a.r.tyres.map((p, i) => known(p, b.r.tyres[i])) },
  }
}
