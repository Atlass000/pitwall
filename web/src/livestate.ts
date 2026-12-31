/** What the page Live knows, and how it stays connected. No React here, so that it can be tested alone.
 *
 * The server sends the whole picture once and then numbered changes. After a break the page names the last number it has. The server sends what
 * was missed, or the whole picture again when it cannot. A number that does not follow the last one means that something is missing, so the page asks again. */
import type { RaceState } from './laps'

export type Car = { code: string; number: number; driver: string; team: string; colour: string | null; grid: number | null; place: number | null; gap: number | string | null; laps: number; last: number | null; stops: number; tyre: string | null; age: number | null; now: 'running' | 'out' | 'absent' }
export type Forecast = { model: string; win: number[]; podium: number[]; points: number[]; position: number[]; baseline_win: number[] }
/** The race after one lap of the leader. `waited` is how many seconds after the cut the forecast was made. */
export type Lap = { lap: number; cut: number; state: RaceState; distance: number | null; laps_to_go: number | null; flag: boolean; codes: string[]; running: boolean[]; absent: string[]; quiet: boolean; waited: number; forecast: Forecast | null }
export type Word = { date: string; at: number | null; flag: string | null; message: string }
export type Picture = {
  stream: string; seq: number
  source: { name: 'recorded' | 'openf1'; label: string; recording: boolean; speed: number; faults: boolean; delay: number; wait: number }
  feed: { state: 'connecting' | 'connected' | 'lost' | 'waiting' | 'refused' | 'over'; why: string }
  race?: { season: number; round: number; race: string; circuit: string; date: string; total: number | null; lights: number | null; no_forecast: string | null; form_until: string | null }
  now?: { state: RaceState; lap: number; distance: number | null; over: boolean }
  weather?: { date: string; air_temperature: number | null; track_temperature: number | null; rainfall: number | null; wind_speed: number | null } | null
  board: Car[]; control: Word[]; laps: Lap[]
}
export type Freshness = 'fresh' | 'late' | 'stale' | 'stopped' | 'none'
export type Beat = { seq: number; clock: number; newest: number | null; age: number | null; data: Freshness }
type Change = Partial<Pick<Picture, 'feed' | 'race' | 'now' | 'weather' | 'board' | 'control' | 'laps'>> & { type: 'change'; seq: number; line?: string[]; control_again?: boolean }
export type Message = (Picture & { type: 'snapshot' }) | Change | (Beat & { type: 'beat' }) | { type: 'none' }

/** The picture after one change, or null when a change before it is missing. */
export function merge(p: Picture, c: Change): Picture | null {
  if (c.seq !== p.seq + 1) return null
  const next: Picture = { ...p, seq: c.seq }
  for (const k of ['feed', 'race', 'now', 'weather'] as const) if (k in c) Object.assign(next, { [k]: c[k] })
  if (c.board) { const by = new Map([...p.board, ...c.board].map((r) => [r.code, r])); next.board = c.line!.map((code) => by.get(code)!) }
  if (c.control) next.control = c.control_again ? c.control : [...p.control, ...c.control]
  if (c.laps) next.laps = [...p.laps, ...c.laps]
  return next
}

/** How old the data are now. The clock of the feed runs on between two beats, and also when no beat comes any more. */
export const age = (b: Beat | null, heard: number, now: number, speed: number) => (b?.age == null ? null : b.age + (Math.max(0, now - heard) / 1000) * (b.data === 'stopped' ? 0 : speed))

export type Link = 'connecting' | 'open' | 'lost'
export type Now = { readonly link: Link; readonly picture: Picture | null; readonly beat: Beat | null; readonly heard: number; readonly breaks: number }
type Socket = { close: () => void; onmessage: ((e: { data: string }) => void) | null; onclose: (() => void) | null }
export type Env = { open: (path: string) => Socket; later: (f: () => void, ms: number) => unknown; never: (id: unknown) => void; now: () => number }
const PAUSE = [500, 1000, 2000, 3000, 5000], SILENT = 6000 // ms. The server gives a sign of life every second

export function createLive(env: Env) {
  let now: Now = { link: 'connecting', picture: null, beat: null, heard: 0, breaks: 0 }, socket: Socket | null = null, tries = 0, timer: unknown = null, on = false
  const readers = new Set<() => void>()
  const set = (p: Partial<Now>) => { now = { ...now, ...p }; [...readers].forEach((f) => f()) }
  const wait = (f: () => void, ms: number) => { if (timer !== null) env.never(timer); timer = env.later(() => { timer = null; f() }, ms) }

  function connect() {
    const p = now.picture, s = env.open('/api/v1/raceday/stream' + (p ? `?stream=${p.stream}&after=${p.seq}` : ''))
    socket = s
    wait(broken, 2 * SILENT)
    s.onmessage = (e) => {
      if (socket !== s) return
      wait(broken, SILENT)
      tries = 0
      take(JSON.parse(e.data) as Message)
    }
    s.onclose = () => { if (socket === s) broken() }
  }
  function take(m: Message) {
    const heard = env.now()
    if (m.type === 'none') return set({ link: 'open', picture: null, beat: null, heard })
    if (m.type === 'snapshot') { const { type: _, ...picture } = m; return set({ link: 'open', picture, heard }) }
    if (m.type === 'beat') return m.seq && now.picture && m.seq !== now.picture.seq ? again() : set({ link: 'open', beat: m, heard })
    const next = now.picture && merge(now.picture, m)
    next ? set({ link: 'open', picture: next, heard }) : again()
  }
  function drop() { const s = socket; socket = null; s?.close() }
  function again() { drop(); set({ breaks: now.breaks + 1 }); connect() }
  function broken() {
    drop()
    if (!on) return
    set({ link: 'lost', breaks: now.breaks + (now.link === 'open' ? 1 : 0) })
    wait(connect, PAUSE[Math.min(tries++, PAUSE.length - 1)])
  }
  return {
    get: () => now,
    watch(f: () => void) {
      readers.add(f)
      if (!on) { on = true; connect() }
      return () => { readers.delete(f); if (!readers.size) { on = false; if (timer !== null) env.never(timer); timer = null; drop() } } // nobody looks any more
    },
  }
}
