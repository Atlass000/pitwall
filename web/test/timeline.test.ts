import assert from 'node:assert/strict'
import test from 'node:test'
import { JUMPS, NARROW, cautions, events, follow, next, pan, steps, whole, zoom, type Jump, type Span } from '../src/timeline.ts'
import { race, random, spliced } from './race.ts'

const LENGTHS = [44, 50, 58, 60, 70, 71, 72, 78, 90, 100, 150], KINDS = Object.keys(JUMPS) as Jump[]

test('every lap has its own mark and numbers never touch, from a phone to a wide screen', () => {
  for (const laps of LENGTHS) for (const width of [290, 620, 1180, 1700]) for (const span of [laps, NARROW]) {
    const px = width / span, { mark, number } = steps(px)
    assert.ok(mark * px >= 3 && number * px >= 30 && number % mark === 0, `${laps} laps at ${width} px`)
    if (laps <= 78 || width >= 620) assert.equal(mark, 1) // a race of 78 laps shows each of them even on a phone
  }
  assert.equal(steps(290 / 150).mark, 2) // 150 laps on a phone: every second one, and all of them after one step closer
  assert.equal(steps((2 * 290) / 150).mark, 1)
})

test('zoom and pan stay inside the race and inside sensible sizes', () => {
  const r = random(5)
  for (const laps of [...LENGTHS, 3]) {
    let v: Span = whole(laps)
    for (let k = 0; k < 500; k++) {
      v = r() < 0.5 ? zoom(v, 0.3 + 3 * r(), r() * laps, laps) : pan(v, 60 * (r() - 0.5), laps)
      assert.ok(v[0] >= 0 && v[1] <= laps + 1e-9 && v[1] - v[0] >= Math.min(NARROW, laps) - 1e-9, String(v))
      const lap = Math.floor(r() * (laps + 1)), f = follow(v, lap, laps)
      assert.ok(lap >= f[0] - 1e-9 && lap <= f[1] + 1e-9)
      if (lap >= v[0] && lap <= v[1]) assert.deepEqual(f, v) // no movement while the lap is in sight
    }
  }
  const near = zoom([0, 78], 2, 30, 78)
  assert.ok(Math.abs((30 - near[0]) / (near[1] - near[0]) - 30 / 78) < 1e-9) // the lap under the pointer stays under it
  assert.deepEqual(zoom([20, 40], 1e-6, 30, 78), [0, 78])
})

test('an event is known only from its own lap on, and the rest of the race cannot change it', () => {
  for (let seed = 1; seed <= 40; seed++) {
    const a = race(78, 22, seed), b = race(78, 22, seed + 100)
    for (const lap of [1, 5, 30, 60, 77]) {
      const c = spliced(a, b, lap)
      for (const kind of KINDS) for (const car of [0, 7, 21]) {
        const shown = (x: typeof a) => events(x.d, x.r, kind, car).filter((m) => m.lap <= lap)
        assert.deepEqual(shown(c), shown(a), `${kind} to lap ${lap}`)
      }
      const bands = (x: typeof a) => cautions(x.d).filter((n) => n.from <= lap).map((n) => ({ ...n, to: Math.min(n.to, lap + 1) }))
      assert.deepEqual(bands(c), bands(a))
    }
  }
})

test('jumps go to the nearest event on either side and say nothing when there is none', () => {
  const list = [{ lap: 4, text: 'a' }, { lap: 9, text: 'b' }, { lap: 9, text: 'c' }]
  assert.equal(next(list, 1)!.lap, 4); assert.equal(next(list, 4)!.lap, 9); assert.equal(next(list, 9), undefined)
  assert.equal(next(list, 9, true)!.lap, 4); assert.equal(next(list, 4, true), undefined); assert.equal(next(list, 100, true)!.lap, 9)
})

test('events agree with the race they come from', () => {
  const { d, r } = race(78, 22, 3)
  assert.deepEqual(events(d, r, 'mine', 4).map((m) => m.lap), r.pits[4].map((p) => p.known))
  assert.deepEqual(events(d, r, 'any', 0).map((m) => m.lap), [...new Set(r.pits.flat().map((p) => p.known))].sort((a, b) => a - b))
  for (const m of events(d, r, 'lead', 0)) assert.notEqual(d.order[m.lap - 1].indexOf(1), d.order[m.lap - 2].indexOf(1))
  for (const m of events(d, r, 'place', 5)) assert.equal(m.text, `${d.codes[5]} from ${d.order[m.lap - 2][5]} to ${d.order[m.lap - 1][5]}`)
  for (const c of cautions(d)) { const at = d.neutral.find((n) => n.kind === c.kind)!; assert.ok(d.timeline.rows[c.from].at! >= at.start && (c.from < 2 || d.timeline.rows[c.from - 1].at! < at.start)) }
  assert.deepEqual(cautions({ ...d, neutral: [{ kind: 'RED', start: -4682, end: 0 }] }), []) // a stop before the start is not a caution of the race
})
