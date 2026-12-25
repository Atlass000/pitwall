import assert from 'node:assert/strict'
import test from 'node:test'
import { GONE, createNet, type Env } from '../src/net.ts'

/** A server whose answers come when the test says so, in any order. */
function world() {
  const calls: { url: string; done: (body: unknown, status?: number) => void; fail: (e?: Error) => void; signal?: AbortSignal | null }[] = [], waits: { f: () => void; ms: number; off?: boolean }[] = []
  const env: Env = {
    fetch: (url, init) => new Promise((ok, no) => {
      init.signal?.addEventListener('abort', () => no(new DOMException('stopped', 'AbortError')))
      calls.push({ url, signal: init.signal, done: (body, status = 200) => ok(new Response(typeof body === 'string' ? body : JSON.stringify(body), { status })), fail: (e = new TypeError('no route')) => no(e) })
    }),
    later: (f, ms) => { waits.push({ f, ms }); return waits.length - 1 },
    never: (id) => { waits[id as number].off = true },
  }
  return { env, calls, waits, open: () => calls.filter((c) => !c.signal?.aborted), pending: () => waits.filter((w) => !w.off) }
}
const settle = () => new Promise((f) => setTimeout(f, 0))
const random = (seed: number) => () => ((seed = (seed * 16807) % 2147483647) - 1) / 2147483646

test('an overtaken answer is never read, whatever order the answers come in', async () => {
  for (let seed = 1; seed <= 30; seed++) {
    const r = random(seed), w = world(), net = createNet(w.env), painted: [string, unknown][] = []
    let asked = '', drop = () => {}, off = () => {}
    const page = () => { const a = net.peek(asked); if (a.data) painted.push([asked, a.data]) } // what a page does on every render
    const choose = (key: string) => { off(); drop(); asked = key; off = net.watch(key, page); drop = net.want(key, { url: key }); page() }
    for (let k = 0; k < 40; k++) {
      choose(`/races/2025/${1 + Math.floor(r() * 6)}`)
      const waiting = w.open()
      if (r() < 0.6 && waiting.length) { const c = waiting[Math.floor(r() * waiting.length)]; c.done({ for: c.url }); await settle() }
    }
    for (const c of w.calls) c.done({ for: c.url })
    await settle()
    assert.ok(painted.length > 5)
    for (const [key, data] of painted) assert.deepEqual(data, { for: '/api/v1' + key }) // an answer is only ever shown under its own question
    assert.deepEqual(net.peek(asked).data, { for: '/api/v1' + asked })
  }
})

test('leaving a question stops its request, and two readers share one', async () => {
  const w = world(), net = createNet(w.env), a = net.want('/a', { url: '/a' }), b = net.want('/a', { url: '/a' })
  assert.equal(w.calls.length, 1)
  a()
  assert.equal(w.calls[0].signal!.aborted, false) // the other reader still waits
  b()
  assert.equal(w.calls[0].signal!.aborted, true)
  await settle()
  assert.equal(net.size(), 0)
  assert.equal(net.up(), true) // hanging up on purpose is not an outage
})

test('one question of a kind at a time, then only the newest wish', async () => {
  const w = world(), net = createNet(w.env)
  let drop = net.want('/explain?lap=1', { url: '/explain?lap=1', slot: 'explain' })
  for (let lap = 2; lap <= 30; lap++) { drop(); drop = net.want(`/explain?lap=${lap}`, { url: `/explain?lap=${lap}`, slot: 'explain' }) }
  assert.equal(w.calls.length, 1)
  w.calls[0].done({ lap: 1 }); await settle()
  assert.deepEqual(w.calls.map((c) => c.url), ['/api/v1/explain?lap=1', '/api/v1/explain?lap=30'])
  assert.equal(net.peek('/explain?lap=30').data, undefined)
  w.calls[1].done({ lap: 30 }); await settle()
  assert.deepEqual(net.peek('/explain?lap=30').data, { lap: 30 })
})

test('answers are kept for a return, but only a few', async () => {
  const w = world(), net = createNet(w.env)
  for (let k = 0; k < 300; k++) { const drop = net.want(`/laps/${k}`, { url: `/laps/${k}` }); w.calls[k].done({ k }); await settle(); drop() }
  assert.equal(net.size(), 16)
  net.want('/laps/299', { url: '/laps/299' })
  assert.equal(w.calls.length, 300) // still there
  assert.deepEqual(net.peek('/laps/299').data, { k: 299 })
  assert.equal(net.peek('/laps/0').data, undefined)
})

test('an answer read all the time outlives the many read in between', async () => {
  const w = world(), net = createNet(w.env), drop = net.want('/race', { url: '/race' })
  w.calls[0].done({ race: 1 }); await settle()
  for (let k = 1; k <= 40; k++) { const d = net.want(`/laps/${k}`, { url: `/laps/${k}` }); w.calls[k].done({ k }); await settle(); d() }
  drop() // the reader opens another page, which asks for the same race again
  net.want('/race', { url: '/race' })
  assert.equal(w.calls.length, 41)
  assert.deepEqual(net.peek('/race').data, { race: 1 })
})

test('the server goes away and comes back', async () => {
  const w = world(), net = createNet(w.env), said: boolean[] = []
  net.watch('', () => said.push(net.up()))
  net.want('/races', { url: '/races' }); net.want('/data', { url: '/data' })
  w.calls[0].fail(); w.calls[1].fail(); await settle()
  assert.equal(net.peek('/races').error, GONE)
  assert.deepEqual(said, [false])
  assert.equal(w.pending().length, 1) // one probe, not one for each question
  const waits: number[] = []
  for (let k = 0; k < 6; k++) { const p = w.pending()[0]; p.off = true; waits.push(p.ms); p.f(); w.calls.at(-1)!.fail(); await settle(); assert.equal(w.pending().length, 1) }
  assert.deepEqual(waits, [1000, 2000, 3000, 5000, 8000, 8000])
  const p = w.pending()[0]; p.off = true; p.f()
  assert.equal(w.calls.at(-1)!.url, '/api/v1/health')
  w.calls.at(-1)!.done({ status: 'ok' }); await settle()
  assert.deepEqual(said, [false, true])
  assert.equal(w.pending().length, 0)
  const again = w.calls.slice(-2)
  assert.deepEqual(again.map((c) => c.url).sort(), ['/api/v1/data', '/api/v1/races']) // asked again without the reader doing anything
  again.forEach((c) => c.done({ ok: c.url })); await settle()
  assert.deepEqual(net.peek('/races').data, { ok: '/api/v1/races' })
})

test('errors of the server are shown as it wrote them, broken answers are named', async () => {
  const w = world(), net = createNet(w.env)
  net.want('/a', { url: '/a' }); net.want('/b', { url: '/b' }); net.want('/c', { url: '/c' })
  w.calls[0].done({ detail: 'No such race in the archive' }, 404); w.calls[1].done({ detail: [{ msg: 'x' }] }, 422); w.calls[2].done('<html>', 502); await settle()
  assert.equal(net.peek('/a').error, 'No such race in the archive')
  assert.equal(net.peek('/b').error, 'The request was not valid.')
  assert.match(net.peek('/c').error!, /cannot read/)
  assert.equal(net.up(), true)
  net.again('/a'); w.calls[3].done({ fine: 1 }); await settle()
  assert.deepEqual(net.peek('/a').data, { fine: 1 })
})
