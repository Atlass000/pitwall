import assert from 'node:assert/strict'
import test from 'node:test'
import { contenders, lapRange, within, type Timeline } from '../src/laps.ts'

const race = (laps: number): Timeline => ({ scheduled: laps, at_start: laps, messages: true, transitions: [], rows: Array.from({ length: laps + 1 }, (_, lap) => ({ lap, at: lap || null, state: 'RACING', distance: laps, laps_to_go: laps - lap, forecast: lap > 0 && lap < laps })) })

test('every page gets the right laps for any distance', () => {
  for (const n of [44, 50, 58, 60, 70, 71, 72, 78, 90, 100, 150]) {
    assert.deepEqual(lapRange(race(n), 'replay'), [0, n])
    assert.deepEqual(lapRange(race(n), 'track'), [1, n])
    assert.deepEqual(lapRange(race(n), 'forecast'), [1, n - 1])
  }
  assert.equal(within(400, [1, 77]), 77)
  assert.equal(within(0, [1, 77]), 1)
})

// A small deterministic generator, so a failure can be repeated.
const random = (seed: number) => () => ((seed = (seed * 16807) % 2147483647) - 1) / 2147483646

test('contenders never depend on later laps', () => {
  for (let seed = 1; seed <= 40; seed++) {
    const r = random(seed), win = Array.from({ length: 78 }, () => Array.from({ length: 22 }, r))
    for (const lap of [1, 30, 77]) {
      const other = win.map((row, k) => (k < lap ? row : row.map(r)))
      assert.deepEqual(contenders(other, lap), contenders(win, lap))
      assert.deepEqual(contenders(win.slice(0, lap), lap), contenders(win, lap))
    }
  }
})

test('contenders are the six highest so far, and a driver keeps a colour while listed', () => {
  const r = random(7), win = Array.from({ length: 60 }, () => Array.from({ length: 20 }, r))
  let before: (number | null)[] = []
  for (let lap = 1; lap <= 60; lap++) {
    const now = contenders(win, lap), best = win[0].map((_, i) => Math.max(...win.slice(0, lap).map((x) => x[i])))
    const top = best.map((v, i) => [v, i]).sort((a, b) => b[0] - a[0]).slice(0, 6).map((x) => x[1])
    assert.deepEqual([...now].sort(), [...top].sort())
    before.forEach((d, k) => { if (d != null && now.includes(d)) assert.equal(now[k], d) })
    before = now
  }
})
