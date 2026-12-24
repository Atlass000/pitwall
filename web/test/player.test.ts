import assert from 'node:assert/strict'
import test from 'node:test'
import { SPEEDS, createPlayer } from '../src/player.ts'

/** A screen that draws when the test says so. It counts how many frames were ordered at once. */
function screen(hz = 60) {
  let time = 0, id = 0, most = 0, seen = true
  const due = new Map<number, (at: number) => void>()
  const env = { now: () => time, awake: () => seen, cancel: (n: number) => { due.delete(n) }, frame: (f: (at: number) => void) => { due.set(++id, f); most = Math.max(most, due.size); return id } }
  const draw = (ms = 1000 / hz) => { time += ms; const now = [...due.values()]; due.clear(); now.forEach((f) => f(time)) }
  return { env, draw, look: (v: boolean) => { seen = v }, idle: (ms: number) => { time += ms }, get most() { return most }, get due() { return due.size } }
}
const at = (lap = 1) => ({ season: 2025, round: 8, lap, code: 'NOR' })
const random = (seed: number) => () => ((seed = (seed * 16807) % 2147483647) - 1) / 2147483646

test('every lap comes once and in order, at every speed and length, and it stops at the flag', () => {
  for (const [speed] of SPEEDS.filter(([v]) => v >= 0.5)) for (const last of [44, 78, 90, 150]) for (const hz of [60, 7]) {
    const s = screen(hz), p = createPlayer(at(), s.env), laps = [1]
    p.watch(() => { const { lap } = p.get().sel; if (lap !== laps.at(-1)) laps.push(lap) })
    p.open(2025, 8, last); p.speed(speed); p.play()
    let frames = 0
    while (p.get().playing) { s.draw(); if (++frames > 1e5) assert.fail('it never ends') }
    assert.deepEqual(laps, Array.from({ length: last }, (_, k) => k + 1))
    assert.equal(s.due, 0)
    if (hz === 60) assert.ok(Math.abs(s.env.now() / 1000 - (last - 1) / speed) < 0.05 * last, `${last} laps at ${speed}`)
  }
})

test('there is never more than one timer', () => {
  for (let seed = 1; seed <= 60; seed++) {
    const r = random(seed), s = screen(), p = createPlayer(at(), s.env)
    p.open(2025, 8, 78)
    for (let k = 0; k < 400; k++) {
      const n = Math.floor(r() * 11)
      if (n === 0) p.play()
      else if (n === 1) p.pause()
      else if (n === 2) p.pick({ lap: Math.floor(r() * 79) })
      else if (n === 3) { p.pick({ round: 1 + Math.floor(r() * 5) }); if (r() < 0.7) p.open(2025, p.get().sel.round, 40 + Math.floor(r() * 111)) }
      else if (n === 4) p.speed(SPEEDS[Math.floor(r() * SPEEDS.length)][0])
      else if (n === 5) { s.look(r() < 0.5); p.wake() }
      else if (n === 6) p.pick({ code: 'LEC' })
      else s.draw(r() * 200)
      assert.ok(s.due <= 1)
      const { sel, last, playing } = p.get()
      if (playing) assert.ok(last > 0 && p.at() <= last && Math.floor(p.at()) === sel.lap)
    }
    p.pause()
    assert.equal(s.due, 0)
    assert.equal(s.most <= 1, true)
  }
})

test('another race starts at lap 1, stopped, and cannot play before its length is known', () => {
  const s = screen(), p = createPlayer(at(60), s.env)
  p.open(2025, 8, 78); p.rival('LEC'); p.look([10, 30]); p.play(); s.draw(); s.draw()
  p.pick({ round: 9 })
  assert.deepEqual(p.get(), { sel: { season: 2025, round: 9, lap: 1, code: '' }, rival: '', playing: false, speed: 1, last: 0, view: null })
  assert.equal(s.due, 0)
  p.play(); assert.equal(p.get().playing, false)
  p.open(2025, 8, 78); assert.equal(p.get().last, 0) // the length of the race left behind arrives late
  p.open(2025, 9, 66); p.play(); assert.equal(p.get().playing, true)
})

test('a hidden window stops the clock and it does not catch up', () => {
  const s = screen(), p = createPlayer(at(10), s.env)
  p.open(2025, 8, 78); p.play(); for (let k = 0; k < 30; k++) s.draw()
  const before = p.at()
  s.look(false); p.wake(); assert.equal(s.due, 0)
  s.idle(3600e3); s.look(true); p.wake()
  assert.equal(s.due, 1); s.draw()
  assert.ok(p.at() - before < 0.05 && p.get().playing)
})

test('a lap the race does not have becomes its last one', () => {
  const s = screen(), p = createPlayer(at(400), s.env)
  p.open(2025, 8, 78); assert.equal(p.get().sel.lap, 78)
  p.pick({ lap: 90 }); assert.equal(p.get().sel.lap, 78); assert.equal(p.at(), 78)
})

test('playing from the flag begins again, and a choice during play is kept', () => {
  const s = screen(), p = createPlayer(at(78), s.env)
  p.open(2025, 8, 78); p.play()
  assert.equal(p.get().sel.lap, 1)
  p.pick({ lap: 50 }); s.draw(); assert.equal(Math.floor(p.at()), 50); assert.equal(p.get().playing, true)
  p.pick({ code: 'VER' }); assert.equal(p.get().sel.code, 'VER'); assert.equal(p.get().sel.lap, 50)
})

test('a page may suggest a speed until the reader chooses one', () => {
  const s = screen(), p = createPlayer(at(), s.env)
  p.speed(0.125, true); assert.equal(p.get().speed, 0.125)
  p.speed(5); p.speed(0.125, true); assert.equal(p.get().speed, 5)
})
