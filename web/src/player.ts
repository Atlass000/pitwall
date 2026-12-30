/** The one clock of the Race area: which race, lap and driver are chosen, and whether the replay runs.
 *
 * The pages read it and keep no time of their own. So they cannot drift apart, and the replay goes on when the reader opens another page.
 * There is one timer, `timer` below. It exists only while the replay runs and the window can be seen. */
export type Sel = { season: number; round: number; lap: number; code: string }
/** `last` is the lap of the flag, 0 until the race is loaded. `view` is the part of the race that the timeline and all charts by lap show, null for all of it. */
export type Now = { readonly sel: Sel; readonly rival: string; readonly playing: boolean; readonly speed: number; readonly last: number; readonly view: [number, number] | null }
export type Env = { now: () => number; frame: (f: (at: number) => void) => number; cancel: (id: number) => void; awake: () => boolean }

/** Laps per second. The slow ones are for watching the cars go round. */
export const SPEEDS: [number, string][] = [[0.05, '20 s a lap'], [0.125, '8 s a lap'], [1 / 3, '3 s a lap'], [0.5, '2 s a lap'], [1, '1 lap/s'], [2, '2 laps/s'], [5, '5 laps/s'], [10, '10 laps/s']]

export function createPlayer(start: Sel, env: Env) {
  let now: Now = { sel: start, rival: '', playing: false, speed: 1, last: 0, view: null }
  let at = start.lap, before = 0, timer: number | null = null, chosen = false // at: laps done by the first car, with a fraction while it plays
  const pages = new Set<() => void>(), frames = new Set<(at: number) => void>()
  const set = (p: Partial<Now>) => { now = { ...now, ...p }; [...pages].forEach((f) => f()) }

  function tick(time: number) {
    timer = null
    const lap = Math.floor(at), passed = Math.min(1000, Math.max(0, time - before))
    at = Math.min(now.last, lap + 1, at + (now.speed * passed) / 1000) // one lap a frame at most: a slow computer plays slower, but skips nothing
    before = time
    if (Math.floor(at) !== lap || at >= now.last) set({ sel: { ...now.sel, lap: Math.floor(at) }, playing: at < now.last })
    frames.forEach((f) => f(at))
    run()
  }
  function run() {
    const go = now.playing && env.awake()
    if (go && timer === null) timer = env.frame(tick)
    if (!go && timer !== null) { env.cancel(timer); timer = null }
  }

  return {
    get: () => now,
    at: () => at,
    watch: (f: () => void) => { pages.add(f); return () => { pages.delete(f) } },
    /** For pictures that move between two laps. Nothing else is told about single frames. */
    onFrame: (f: (at: number) => void) => { frames.add(f); return () => { frames.delete(f) } },
    /** A new race starts at lap 1 with the replay stopped, because its length is not known yet. */
    pick(p: Partial<Sel>) {
      const old = now.sel, race = (p.season ?? old.season) !== old.season || (p.round ?? old.round) !== old.round
      const sel = race ? { ...old, lap: 1, code: '', ...p } : { ...old, ...p }
      if (!race && now.last) sel.lap = Math.min(now.last, sel.lap)
      if (race || p.lap !== undefined) at = sel.lap
      set(race ? { sel, rival: '', playing: false, last: 0, view: null } : { sel })
      run()
    },
    rival: (rival: string) => set({ rival }),
    look: (view: Now['view']) => { if (view !== now.view) set({ view }) },
    /** The page that loaded a race says how long it is. A link may name a lap that the race does not have. */
    open(season: number, round: number, last: number) {
      if (season !== now.sel.season || round !== now.sel.round || last === now.last) return
      at = Math.min(at, last)
      set({ last, sel: { ...now.sel, lap: Math.min(last, now.sel.lap) } })
    },
    play() {
      if (!now.last || now.playing) return
      if (at >= now.last) at = 1
      before = env.now()
      set({ playing: true, sel: { ...now.sel, lap: Math.floor(at) } })
      run()
    },
    pause() { if (now.playing) set({ playing: false }); run() },
    /** Each page has a speed that suits it. It counts until the reader chooses one. */
    speed(speed: number, usual = false) {
      if (usual && chosen) return
      if (!usual) chosen = true
      if (speed !== now.speed) set({ speed })
    },
    /** The window was hidden or shown. The replay waits meanwhile and does not catch up. */
    wake() { before = env.now(); run() },
  }
}
export type Player = ReturnType<typeof createPlayer>
