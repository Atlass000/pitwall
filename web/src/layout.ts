/** The side by side page: which panels the reader placed, and how large. The browser keeps it, so whatever comes back is checked before use. */
export const PANELS = { order: 'Running order', win: 'Win chances', circuit: 'Circuit in 3D', strategy: 'Pit strategy', control: 'Race control and weather', compare: 'Lap comparison', stints: 'Tyre stints', places: 'Positions by lap', gaps: 'Gaps', engineer: 'Race engineer' } as const
export type PanelId = keyof typeof PANELS
/** Shares in per cent: the width of the left column, then the height of the upper panel on the left and on the right. */
export type Layout = { panels: PanelId[]; split: [number, number, number] }
export type Saved = { now: Layout; named: [string, Layout][] }
export const LEAST = 20, MOST = 80, NAMES = 20, KEY = 'pitwall.layouts.1'

export const EVEN: Layout['split'] = [50, 50, 50]
export const START: Layout = { panels: ['order', 'win', 'circuit', 'control'], split: [42, 50, 50] }
export const share = (v: number) => Math.round(10 * Math.min(MOST, Math.max(LEAST, v))) / 10
const fresh = (): Saved => ({ now: START, named: [] })

export function clean(x: unknown): Layout | null {
  const { panels, split } = (x ?? {}) as Partial<Layout>
  if (!Array.isArray(panels) || !Array.isArray(split) || split.length !== 3 || !split.every((v) => Number.isFinite(v))) return null
  const known = [...new Set(panels)].filter((p) => Object.hasOwn(PANELS, p))
  return known.length < 2 ? null : { panels: known.slice(0, 4), split: split.map(share) as Layout['split'] }
}

/** Show `id` in one place. If it stands somewhere else, the two change places. */
export const put = (l: Layout, at: number, id: PanelId): Layout => ({ ...l, panels: l.panels.map((p, k) => (k === at ? id : p === id ? l.panels[at] : p)) })
/** More or fewer panels. New ones are the first that are not on the page yet. */
export const count = (l: Layout, n: number): Layout => ({ ...l, panels: [...l.panels, ...(Object.keys(PANELS) as PanelId[]).filter((p) => !l.panels.includes(p))].slice(0, n) })

export const name = (text: string) => text.trim().replace(/\s+/g, ' ').slice(0, 40)
export const keep = (s: Saved, title: string): Saved => ({ ...s, named: [...s.named.filter(([n]) => n !== title), [title, s.now] as [string, Layout]].slice(-NAMES) })
export const drop = (s: Saved, title: string): Saved => ({ ...s, named: s.named.filter(([n]) => n !== title) })

/** `store` is a function because a browser may refuse even to name its storage. */
export function load(store: () => Pick<Storage, 'getItem'>): Saved {
  try {
    const x = JSON.parse(store().getItem(KEY) ?? 'null')
    const named = (Array.isArray(x?.named) ? x.named : []).flatMap((e: unknown) => { const l = Array.isArray(e) && typeof e[0] === 'string' && name(e[0]) ? clean(e[1]) : null; return l ? [[name((e as [string])[0]), l] as [string, Layout]] : [] })
    return { now: clean(x?.now) ?? START, named: named.slice(-NAMES) }
  } catch { return fresh() }
}
export function save(store: () => Pick<Storage, 'setItem'>, s: Saved) {
  try { store().setItem(KEY, JSON.stringify(s)); return true } catch { return false }
}
