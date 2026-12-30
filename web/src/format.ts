export const pct = (v: number) => (v > 0 && v < 0.01 ? '<1%' : v > 0.99 && v < 1 ? '>99%' : `${Math.round(v * 100)}%`)
export const signed = (v: number, d = 2) => (+v.toFixed(d) > 0 ? '+' : +v.toFixed(d) < 0 ? '−' : '') + Math.abs(v).toFixed(d)
export const lapTime = (s: number | null) => (s == null ? '–' : `${Math.floor(s / 60)}:${(s % 60).toFixed(3).padStart(6, '0')}`)
export const ordinal = (n: number) => `${n}${n % 100 > 10 && n % 100 < 14 ? 'th' : (['th', 'st', 'nd', 'rd'][n % 10] ?? 'th')}`
export const and = (list: string[]) => (list.length < 2 ? (list[0] ?? '') : `${list.slice(0, -1).join(', ')} and ${list.at(-1)}`)
export const laps = (n: number) => `${n} lap${n === 1 ? '' : 's'}`
