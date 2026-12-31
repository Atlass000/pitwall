import assert from 'node:assert/strict'
import test from 'node:test'
import { age, createLive, merge, type Picture } from '../src/livestate.ts'

const car = (code: string, place: number) => ({ code, place }) as never
const picture = (seq = 3): Picture => ({ stream: 'a', seq, source: { name: 'recorded', label: '', recording: true, speed: 1, faults: false, delay: 30, wait: 10 }, feed: { state: 'connected', why: '' }, board: [car('AAA', 1), car('BBB', 2)], control: [], laps: [] })

/** A server and a clock in one. */
function world() {
  const open: { path: string; onmessage: ((e: { data: string }) => void) | null; onclose: (() => void) | null; close: () => void; closed: boolean }[] = [], jobs = new Map<number, { f: () => void; at: number }>()
  let now = 0, id = 0
  const live = createLive({
    open: (path) => { const s = { path, onmessage: null, onclose: null, closed: false, close: () => { s.closed = true } }; open.push(s); return s },
    later: (f, ms) => (jobs.set(++id, { f, at: now + ms }), id), never: (i) => { jobs.delete(i as number) }, now: () => now,
  })
  const pass = (ms: number) => { const end = now + ms; for (;;) { const next = [...jobs].filter(([, j]) => j.at <= end).sort((a, b) => a[1].at - b[1].at)[0]; if (!next) break; jobs.delete(next[0]); now = next[1].at; next[1].f() } now = end }
  return { live, open, pass, say: (m: unknown) => open.at(-1)!.onmessage!({ data: JSON.stringify(m) }), jobs }
}

test('a change updates single cars, sets the order and adds laps and messages', () => {
  const p = merge(picture(), { type: 'change', seq: 4, board: [car('BBB', 1), car('CCC', 3)], line: ['BBB', 'AAA', 'CCC'], control: [{ message: 'x' }] as never, laps: [{ lap: 1 }] as never })!
  assert.deepEqual(p.board.map((c) => [c.code, c.place]), [['BBB', 1], ['AAA', 1], ['CCC', 3]])
  assert.equal(p.control.length + p.laps.length, 2)
  assert.deepEqual(merge(p, { type: 'change', seq: 5, control: [], control_again: true })!.control, [])
  assert.equal(merge(p, { type: 'change', seq: 6 }), null)
})

test('a lost connection comes back with the last number, and a missing change asks again', () => {
  const w = world(), stop = w.live.watch(() => {})
  assert.equal(w.open[0].path, '/api/v1/raceday/stream')
  w.say({ type: 'snapshot', ...picture() })
  w.say({ type: 'change', seq: 4 })
  w.open[0].onclose!()
  assert.equal(w.live.get().link, 'lost')
  assert.equal(w.live.get().picture!.seq, 4) // what was there stays on show
  w.pass(600)
  assert.equal(w.open[1].path, '/api/v1/raceday/stream?stream=a&after=4')
  w.say({ type: 'change', seq: 5 })
  assert.equal(w.live.get().link, 'open')
  w.say({ type: 'change', seq: 7 }) // 6 is missing
  assert.equal(w.open[2].path, '/api/v1/raceday/stream?stream=a&after=5')
  assert.ok(w.open[1].closed)
  w.say({ type: 'beat', seq: 6 }) // the server is further than the page
  assert.equal(w.open.length, 4)
  stop()
  assert.ok(w.open[3].closed && w.jobs.size === 0)
})

test('silence counts as a lost connection', () => {
  const w = world()
  w.live.watch(() => {})
  w.say({ type: 'snapshot', ...picture() })
  w.pass(5900)
  assert.equal(w.live.get().link, 'open')
  w.pass(200)
  assert.equal(w.live.get().link, 'lost')
  assert.ok(w.open[0].closed)
})

test('no race, and the age that goes on without beats', () => {
  const w = world()
  w.live.watch(() => {})
  w.say({ type: 'none' })
  assert.deepEqual([w.live.get().link, w.live.get().picture], ['open', null])
  const beat = { seq: 1, clock: 100, newest: 90, age: 10, data: 'fresh' as const }
  assert.equal(age(beat, 1000, 4000, 2), 16)
  assert.equal(age({ ...beat, data: 'stopped' }, 1000, 4000, 2), 10)
  assert.equal(age(null, 0, 0, 1), null)
})
