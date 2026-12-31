/** The arithmetic and the wording behind the page "Next race". Nothing here touches the page, so all of it is tested on its own.
 * The shapes follow docs/CONTRACT_V72.md. Two things the contract leaves open are marked "open". */
export type StageId = 'before_weekend' | 'after_practice' | 'after_qualifying' | 'on_the_grid'
export type Session = { name: string; start_utc: string | null; state: 'done' | 'waiting' | 'cancelled' | 'unknown' }
export type Chances = { win: number; podium: number; points: number }
export type Driver = Chances & { driver_id: string; name: string; code: string; team: string; retire: number | null; grid: { middle: number; low: number; high: number; known: boolean } | null; without_news: Chances | null }
export type Forecast = { stage: StageId; made_utc: string; known_until_utc: string; model: string; version: string; from_lock?: boolean; sha256?: string | null; drivers: Driver[]; used: { fact_id: string; driver_id: string | null; effect: string }[]; ignored: { fact_id: string; why: string }[]; missing: string[] }
export type Fact = { id: string; kind: string; driver_id: string | null; constructor_id: string | null; places: number | null; title: string; source: { name: string; url: string } | null; published_utc: string | null; read_utc: string | null; status: 'official' | 'reported'; usable: boolean; why_not: string | null }
export type Source = { name: string; url: string | null; read_utc: string | null; state: 'ok' | 'failed' | 'refused'; note: string | null }
export type Weather = { source: string; read_utc: string | null; race: { rain_chance: number | null; rain_mm: number | null; air_c: number | null; wind_ms: number | null } | null }
/** Open: the contract lists a lock without its forecast. The page draws how the chances moved only when `forecast` comes along, as it stands in locks.jsonl. */
export type Lock = { seq: number; stage: StageId; made_utc: string; sha256: string; forecast?: { drivers: { driver_id: string; code: string; win: number }[] } | null }
export type Race = { season: number; round: number; name: string; circuit_id: string; circuit: string | null; race_utc: string | null; sprint: boolean; sessions: Session[] }
export type Planned = { season: number; round: number; name: string; circuit_id: string; race_utc: string | null; sprint: boolean; has_state: boolean }
export type Answer = { race: Race | null; forecast: Forecast | null; facts: Fact[]; weather: Weather | null; sources: Source[]; locks: Lock[]; circuit_history: { year: number; winner: string | null; pole: string | null }[]; calendar: Planned[]; note: string | null }

const MINUTE = 60_000, HOUR = 60 * MINUTE, DAY = 24 * HOUR
export const words = (s: string) => s.replace(/[-_]/g, ' ').replace(/^\w/, (m) => m.toUpperCase())
/** An id such as lando-norris becomes a name. A name stays as it is. */
export const person = (s: string | null) => (!s ? '–' : /^[a-z0-9]+(-[a-z0-9]+)*$/.test(s) ? s.replace(/-/g, ' ').replace(/\b\w/g, (m) => m.toUpperCase()) : s)
const many = (n: number, one: string) => `${n} ${one}${n === 1 ? '' : 's'}`

/** Times are UTC, also when the text does not say so. A text without a clock time is a day, and `day` says so. */
export function utc(text: string | null | undefined): { ms: number; day: boolean } | null {
  if (!text) return null
  const day = !text.includes('T'), ms = Date.parse(day || /(Z|[+-]\d\d:?\d\d)$/i.test(text) ? text : text + 'Z')
  return Number.isFinite(ms) ? { ms, day } : null
}
/** The same moment in a time zone, for example "Sun, 7 Mar 2027, 18:00". A bare day is never moved into another zone. */
export function when(text: string | null | undefined, zone?: string): string {
  const t = utc(text)
  if (!t) return 'not known'
  const date = new Intl.DateTimeFormat('en-GB', { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric', timeZone: t.day ? 'UTC' : zone }).format(t.ms)
  return t.day ? date : `${date}, ${new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit', hourCycle: 'h23', timeZone: zone }).format(t.ms)}`
}
/** Two units are enough. Seconds count only in the last hour. */
export function countdown(ms: number): string {
  const s = Math.max(0, Math.floor(ms / 1000)), d = Math.floor(s / 86400), h = Math.floor(s / 3600) % 24, m = Math.floor(s / 60) % 60
  return d ? `${many(d, 'day')} ${many(h, 'hour')}` : h ? `${many(h, 'hour')} ${many(m, 'minute')}` : `${many(m, 'minute')} ${many(s % 60, 'second')}`
}
/** Whole days until a day without a clock time, both counted in UTC. */
export const daysTo = (t: number, now: number) => Math.round((t - Math.floor(now / DAY) * DAY) / DAY)
export function ago(text: string | null | undefined, now: number): string {
  const t = utc(text)
  if (!t) return 'at an unknown time'
  const d = now - t.ms
  return d < MINUTE ? 'just now' : d < HOUR ? `${many(Math.floor(d / MINUTE), 'minute')} ago` : d < DAY ? `${many(Math.floor(d / HOUR), 'hour')} ago` : `${many(Math.floor(d / DAY), 'day')} ago`
}

/** #next/2027/3 names a race of this page. Longer addresses belong to the clock of the Race area and name none here. */
export type Aim = { season: number; round: number } | null
export function aimOf(hash: string): Aim {
  const m = /^#?next\/(\d{4})\/(\d{1,2})\/?$/.exec(hash)
  return m && +m[2] > 0 ? { season: +m[1], round: +m[2] } : null
}

export type Phase = 'no date' | 'before' | 'running' | 'over'
/** A race without a finished session counts as over six hours after its start. That is longer than any race may last. */
export function phase(race: Pick<Race, 'race_utc' | 'sessions'>, now: number): Phase {
  if (race.sessions.some((s) => s.name === 'race' && s.state === 'done')) return 'over'
  const t = utc(race.race_utc)
  if (!t) return 'no date'
  if (t.day) return daysTo(t.ms, now) < 0 ? 'over' : 'before'
  return now < t.ms ? 'before' : now < t.ms + 6 * HOUR ? 'running' : 'over'
}
/** The newest reading that worked. It is old after a day, and after three hours when the race is less than two days away. */
export function freshness(sources: Source[], race: Pick<Race, 'race_utc'>, now: number): { read: string | null; old: boolean } {
  const good = sources.filter((s) => s.state === 'ok' && utc(s.read_utc)).sort((a, b) => utc(b.read_utc)!.ms - utc(a.read_utc)!.ms)[0]
  if (!good) return { read: null, old: false }
  const start = utc(race.race_utc), near = !!start && start.ms - now < 2 * DAY
  return { read: good.read_utc, old: now - utc(good.read_utc)!.ms > (near ? 3 * HOUR : DAY) }
}

export const STAGES: { id: StageId; name: string; adds: string }[] = [
  { id: 'before_weekend', name: 'Before the weekend', adds: 'Results of earlier races, the entry list and the news so far.' },
  { id: 'after_practice', name: 'After practice', adds: 'Lap times from practice.' },
  { id: 'after_qualifying', name: 'After qualifying', adds: 'The qualifying result, and with it most of the starting order.' },
  { id: 'on_the_grid', name: 'On the grid', adds: 'The official grid with all penalties.' },
]
/** Where the forecast stands. `opens` is the session that has to end before the next stage can come. Cancelled sessions open nothing. */
export function stages(reached: StageId | null, sessions: Session[]) {
  const at = STAGES.findIndex((s) => s.id === reached), live = sessions.filter((s) => s.state !== 'cancelled'), last = (test: (n: string) => boolean) => live.findLast((s) => test(s.name)) ?? null
  const opens = [null, last((n) => /^fp\d$/.test(n)), last((n) => n === 'qualifying'), last((n) => n === 'race')]
  return STAGES.map((s, k) => ({ ...s, state: k < at ? ('passed' as const) : k === at ? ('now' as const) : k === at + 1 ? ('next' as const) : ('later' as const), opens: opens[k] }))
}

/** A chance before the race is never written as a certainty. */
export const chance = (v: number | null | undefined) => (v == null || !Number.isFinite(v) ? '–' : v < 0.005 ? '<1%' : v >= 0.995 ? '>99%' : `${Math.round(100 * v)}%`)
const PARTS = ['win', 'podium', 'points'] as const
export type Shift = { part: (typeof PARTS)[number]; from: number; to: number; by: number }
/** What the news did to one driver, in percentage points. Less than half a point is rounding and not a change. The largest comes first. */
export const shifts = (d: Driver): Shift[] => (d.without_news ? PARTS.map((part) => ({ part, from: d.without_news![part], to: d[part], by: 100 * (d[part] - d.without_news![part]) })).filter((s) => Math.abs(s.by) >= 0.5).sort((a, b) => Math.abs(b.by) - Math.abs(a.by)) : [])
export const points = (by: number) => `${by < 0 ? '−' : '+'}${Math.abs(by).toFixed(1)}`
export const shiftText = (s: Shift) => `${s.part} ${points(s.by)}`
/** Why a driver moved: the facts about the driver, or the facts about others. */
export function reasons(f: Forecast, driver_id: string): string[] {
  const own = f.used.filter((u) => u.driver_id === driver_id).map((u) => u.effect)
  return own.length ? own : ['News about other drivers. The chances of a race share one total.']
}

/** One winner, three on the podium, ten in the points. A forecast that breaks this is shown with a warning. */
export function sums(drivers: Driver[]): { win: number; podium: number; points: number; right: boolean } {
  const [win, podium, points] = PARTS.map((p) => drivers.reduce((n, d) => n + (d[p] ?? 0), 0))
  return { win, podium, points, right: Math.abs(win - 1) < 0.01 && Math.abs(podium - Math.min(3, drivers.length)) < 0.03 && Math.abs(points - Math.min(10, drivers.length)) < 0.1 }
}

/** What became of a fact in this forecast. */
export function use(fact: Fact, f: Forecast | null): { used: boolean; text: string } {
  const u = f?.used.filter((x) => x.fact_id === fact.id) ?? [], i = f?.ignored.find((x) => x.fact_id === fact.id)
  if (u.length) return { used: true, text: `Used: ${u.map((x) => x.effect).join(' ')}` }
  const why = i?.why ?? fact.why_not
  if (why) return { used: false, text: `Not used: ${why}` }
  return { used: false, text: !f ? 'Not used: there is no forecast yet.' : fact.usable ? 'Not used: it came after this forecast was made.' : 'Not used: no reason was given.' }
}
/** Only a plain https address becomes a link. */
export function link(url: string | null | undefined): string | null {
  try { const u = new URL(url ?? ''); return u.protocol === 'https:' && !u.username && !u.password ? u.href : null } catch { return null }
}

/** The win chance from lock to lock for the drivers who led at any time, at most five. Locks without a forecast are left out. */
export function moves(locks: Lock[], most = 5): { seqs: number[]; lines: { code: string; points: [number, number | null][] }[] } {
  const has = locks.filter((l) => l.forecast?.drivers.length).sort((a, b) => a.seq - b.seq), best = new Map<string, { code: string; top: number }>()
  for (const l of has) for (const d of l.forecast!.drivers) best.set(d.driver_id, { code: d.code, top: Math.max(d.win, best.get(d.driver_id)?.top ?? 0) })
  const ids = [...best].sort((a, b) => b[1].top - a[1].top || a[0].localeCompare(b[0])).slice(0, most)
  return { seqs: has.map((l) => l.seq), lines: ids.map(([id, b]) => ({ code: b.code, points: has.map((l) => [l.seq, l.forecast!.drivers.find((d) => d.driver_id === id)?.win ?? null]) })) }
}

/** Where the forecast of a started race comes from. Exactly one of two sentences. Without a word of the server it counts as worked out later. */
export const origin = (f: Forecast) => (f.from_lock ? `This forecast was locked before the start${f.sha256 ? `, checksum ${f.sha256.slice(0, 12)}` : ''}.` : 'This forecast was worked out later from what was known before the start, so it proves nothing.')
/** What speaks against the model itself, for example its record in the first rounds. This stands next to the forecast. */
export const doubts = (f: Forecast) => f.missing.filter((m) => /\brounds?\b.*\bmodel\b|\bmodel\b.*\brounds?\b|baseline|simple (rule|table)|scores of this model|chances .*too (high|low)/i.test(m))
/** News and weather count as read only when the data of the weekend were read. The calendar alone has sources too. */
export const gathered = (a: Answer) => { const c = a.calendar.find((x) => x.season === a.race?.season && x.round === a.race.round); return a.sources.length > 0 && (c?.has_state ?? true) }

/** What is missing, in plain words: what the model says, and what the page can see by itself. */
export function missing(a: Answer, over = false): string[] {
  const out = [...(a.forecast?.missing ?? [])]
  if (a.race && !utc(a.race.race_utc)) out.push('The start time of the race is not published yet.')
  if (!a.weather?.race) out.push(over ? 'No weather forecast was stored before the race.' : 'There is no weather forecast for the race yet.')
  for (const s of a.sources) if (s.state !== 'ok') out.push(`${s.name} ${s.state === 'refused' ? 'refused to answer' : 'could not be read'}.`)
  return [...new Set(out)]
}

export type Value = { value: number; low: number | null; high: number | null }
const SCORED = ['nll', 'top1', 'podium', 'points', 'grid_inside'] as const
export type Measure = (typeof SCORED)[number]
export type Score = { stage: StageId; races: number | null; values: Partial<Record<Measure, Value>>; against: { name: string; mean: number; low: number; high: number } | null }
export type Track = { study: Score[]; period: string | null; later: Score[]; laterPeriod: string | null; locks: Score[]; note: string | null }
const num = (x: unknown): x is number => typeof x === 'number' && Number.isFinite(x)
/** Open: the contract does not fix the shape of the report. This is what the page reads:
 * {note, period, stages: [{stage, races, scores: {nll, top1, podium, points, grid_inside}, vs_baseline: {name, nll: {mean, low, high}}}], later: {period, stages}, locks: {stages}}
 * where a score is {value, low, high} or a number. The names are those of docs/PROTOCOL_V72.md: podium and points are Brier scores. `stages` may also be an object with the stage as its key. Anything else is left out. */
export function track(x: unknown): Track {
  const o = (v: unknown) => (v && typeof v === 'object' ? (v as Record<string, unknown>) : {})
  const read = (list: unknown): Score[] => STAGES.flatMap(({ id }) => {
    const raw = Array.isArray(list) ? list.find((s) => o(s).stage === id) : o(list)[id]
    if (!raw) return []
    const s = o(raw), from = o(s.scores ?? s), values: Score['values'] = {}, all = o(s.vs_baseline), b = o(all.nll ?? all)
    for (const m of SCORED) { const v = from[m], w = o(v); if (num(v)) values[m] = { value: v, low: null, high: null }; else if (num(w.value)) values[m] = { value: w.value, low: num(w.low) ? w.low : null, high: num(w.high) ? w.high : null } }
    return Object.keys(values).length ? [{ stage: id, races: num(s.races) ? s.races : null, values, against: num(b.mean) && num(b.low) && num(b.high) ? { name: typeof all.name === 'string' ? all.name : 'the simple rule', mean: b.mean, low: b.low, high: b.high } : null }] : []
  })
  const r = o(x), later = o(r.later), years = (v: unknown) => (typeof v === 'string' ? v.replace(/^(\d{4})-(\d{4})$/, '$1 to $2') : null)
  return { study: read(r.stages), period: years(r.period), later: read(later.stages), laterPeriod: years(later.period), locks: read(o(r.locks).stages), note: typeof r.note === 'string' ? r.note : null }
}
