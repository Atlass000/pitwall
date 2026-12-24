export type RaceState = 'PRE_RACE' | 'FORMATION_LAP' | 'RACING' | 'SAFETY_CAR' | 'VIRTUAL_SAFETY_CAR' | 'RED_FLAG' | 'SUSPENDED' | 'RESTARTING' | 'FINAL_LAP' | 'FINISHED' | 'CLASSIFIED'
/** Row k belongs to lap k. Row 0 is the grid and the last row is the flag. `distance` is the race length as known at that moment. */
export type Timeline = { scheduled: number; at_start: number; messages: boolean; rows: { lap: number; at: number | null; state: RaceState; distance: number; laps_to_go: number; forecast: boolean }[]; transitions: { at: number; state: RaceState; why: string }[] }

/** The laps a page may show. Only the replay has the grid and the flag, because nothing can be predicted there. */
export const lapRange = (t: Timeline, part: 'replay' | 'forecast' | 'track'): [number, number] => {
  const last = t.rows.length - 1
  return part === 'replay' ? [0, last] : part === 'track' ? [1, last] : [1, Math.max(1, last - 1)]
}
export const within = (lap: number, [a, b]: [number, number]) => Math.min(b, Math.max(a, lap))

/** Colour slots for the main contenders. Lap by lap and never looking ahead, so a later lap cannot change an earlier picture. */
export function contenders(win: number[][], upto: number, n = 6) {
  const best: number[] = [], slots: (number | null)[] = Array(n).fill(null)
  for (const row of win.slice(0, upto)) {
    row.forEach((v, i) => { best[i] = Math.max(best[i] ?? 0, v) })
    const top = best.map((v, i) => [v, i]).sort((a, b) => b[0] - a[0] || a[1] - b[1]).slice(0, n).map((x) => x[1])
    slots.forEach((s, k) => { if (s != null && !top.includes(s)) slots[k] = null })
    for (const i of top) if (!slots.includes(i)) slots[slots.indexOf(null)] = i
  }
  return slots
}
