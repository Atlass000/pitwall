/** Every question to the server goes through here.
 *
 * An answer is filed under its own question, and a page reads only the question it asks now. So an answer that was overtaken by a newer
 * choice cannot be painted, whenever it arrives. The rest is thrift: equal questions share one request, a few answers are kept, and a
 * question with a `slot` waits until the one before it is answered, because the server goes on computing after the page has hung up. */
export type Answer = { readonly data?: unknown; readonly error?: string; readonly down?: boolean; readonly busy?: boolean }
export type Ask = { url: string; init?: RequestInit; slot?: string }
export type Env = { fetch: (url: string, init: RequestInit) => Promise<Response>; later: (f: () => void, ms: number) => unknown; never: (id: unknown) => void }
type Entry = Ask & { answer: Answer; users: number; stop?: AbortController }

export const GONE = 'The Pitwall server does not answer. Start it again with START.cmd. This page keeps trying and goes on by itself.'
const NONE: Answer = {}, BUSY: Answer = { busy: true }, KEEP = 16, WAIT = [1000, 2000, 3000, 5000, 8000]

export function createNet(env: Env) {
  const files = new Map<string, Entry>(), readers = new Map<string, Set<() => void>>(), running = new Map<string, string>()
  let up = true, tries = 0, probe: unknown = null
  const tell = (key: string) => [...(readers.get(key) ?? [])].forEach((f) => f())
  const file = (key: string, e: Entry, answer: Answer) => { e.answer = answer; tell(key) }

  async function read(e: Entry, signal: AbortSignal): Promise<Answer> {
    try {
      const r = await env.fetch('/api/v1' + e.url, { ...e.init, signal })
      const body = await r.json()
      return r.ok ? { data: body } : { error: typeof body?.detail === 'string' ? body.detail : 'The request was not valid.' }
    } catch (x) {
      if (x instanceof SyntaxError) return { error: 'The server sent an answer this page cannot read.' }
      return { error: GONE, down: true } // fetch gives no reason, but nothing else ends here
    }
  }

  function start(key: string, e: Entry) {
    if (e.answer.busy || (e.slot && running.has(e.slot))) return // its turn comes when the running one ends
    if (e.slot) running.set(e.slot, key)
    const stop = (e.stop = new AbortController())
    file(key, e, BUSY)
    read(e, stop.signal).then((answer) => {
      if (stop.signal.aborted) return
      file(key, e, answer)
      if (e.slot) {
        running.delete(e.slot)
        const next = [...files].findLast(([, x]) => x.slot === e.slot && x.users > 0 && x.answer === NONE) // the newest wish, older ones are over
        if (next) start(...next)
      }
      answer.down ? lost() : found()
      tidy()
    })
  }

  function lost() {
    if (up) { up = false; tell('') }
    if (probe === null) probe = env.later(look, WAIT[Math.min(tries++, WAIT.length - 1)])
  }
  function found() {
    if (probe !== null) env.never(probe)
    probe = null; tries = 0
    if (up) return
    up = true; tell('')
    for (const [key, e] of [...files]) if (e.answer.down) { file(key, e, NONE); e.users ? start(key, e) : files.delete(key) }
  }
  function look() {
    probe = null
    env.fetch('/api/v1/health', {}).then((r) => (r.ok || r.status === 503 ? found() : lost()), lost)
  }

  /** Forget the oldest answers nobody reads. */
  const tidy = () => { const idle = [...files].filter(([, e]) => !e.users && !e.answer.busy); idle.slice(0, Math.max(0, idle.length - KEEP)).forEach(([key]) => files.delete(key)) }

  return {
    peek: (key: string) => files.get(key)?.answer ?? NONE,
    up: () => up,
    /** Tells `f` when the answer changes. The key '' stands for the connection itself. */
    watch(key: string, f: () => void) {
      const set = readers.get(key) ?? new Set()
      readers.set(key, set.add(f))
      return () => { set.delete(f); if (!set.size && readers.get(key) === set) readers.delete(key) }
    },
    /** Ask, and return a function that says the answer is no longer wanted. */
    want(key: string, ask: Ask) {
      const e: Entry = files.get(key) ?? { ...ask, answer: NONE, users: 0 }
      files.delete(key); files.set(key, e) // the newest wish stands last
      e.users++
      if (e.answer === NONE || (e.answer.down && up)) start(key, e)
      return () => {
        if (--e.users) return
        if (e.answer.busy && !e.slot) { e.stop!.abort(); files.delete(key) } else if (e.answer === NONE || e.answer.error) files.delete(key)
        else { files.delete(key); files.set(key, e) } // read until just now, so it is the last to be forgotten
        tidy()
      }
    },
    again(key: string) { const e = files.get(key); if (e?.answer.error) { file(key, e, NONE); start(key, e) } },
    try: () => { if (!up) { if (probe !== null) env.never(probe); look() } },
    size: () => files.size,
  }
}
