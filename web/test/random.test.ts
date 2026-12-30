import assert from 'node:assert/strict'
import test from 'node:test'
import fc from 'fast-check'
import { contenders, lapRange, within, type Timeline } from '../src/laps.ts'
import { KEY, LEAST, MOST, PANELS, load } from '../src/layout.ts'
import { NARROW, follow, pan, whole, zoom } from '../src/timeline.ts'

// Random input instead of chosen examples. fast-check looks for the smallest input that breaks a rule.
const length = fc.integer({ min: 2, max: 200 })
const chances = fc.integer({ min: 2, max: 26 }).chain((cars) => fc.array(fc.array(fc.double({ min: 0, max: 1, noNaN: true }), { minLength: cars, maxLength: cars }), { minLength: 2, maxLength: 40 }))

test('later laps never change which cars an earlier picture shows', () => {
  fc.assert(fc.property(chances, fc.nat(), (win, k) => {
    const upto = 1 + (k % win.length)
    assert.deepEqual(contenders(win, upto), contenders(win.slice(0, upto), upto))
  }))
})

test('contenders are different cars that exist', () => {
  fc.assert(fc.property(chances, (win) => {
    const shown = contenders(win, win.length).filter((x) => x != null)
    assert.equal(new Set(shown).size, shown.length)
    assert.equal(shown.length, Math.min(6, win[0].length))
    assert.ok(shown.every((i) => i >= 0 && i < win[0].length))
  }))
})

test('a page can only stand on a lap that exists, for any race length', () => {
  fc.assert(fc.property(length, fc.double({ noNaN: true }), fc.constantFrom('replay' as const, 'forecast' as const, 'track' as const), (laps, wanted, part) => {
    const rows = Array.from({ length: laps + 1 }, (_, lap) => ({ lap })) as Timeline['rows']
    const range = lapRange({ rows } as Timeline, part), lap = within(wanted, range)
    assert.ok(lap >= range[0] && lap <= range[1] && range[0] >= 0 && range[1] <= laps)
    if (part === 'forecast') assert.ok(range[1] < laps || laps === 1)
  }))
})

test('whatever is done to the timeline, it shows a part of the race', () => {
  const move = fc.oneof(
    fc.record({ kind: fc.constant('zoom' as const), by: fc.double({ min: 0.05, max: 20, noNaN: true }), at: fc.double({ min: 0, max: 1, noNaN: true }) }),
    fc.record({ kind: fc.constant('pan' as const), by: fc.integer({ min: -400, max: 400 }), at: fc.constant(0) }),
    fc.record({ kind: fc.constant('follow' as const), by: fc.constant(0), at: fc.double({ min: 0, max: 1, noNaN: true }) }))
  fc.assert(fc.property(length, fc.array(move, { maxLength: 30 }), (total, moves) => {
    let v = whole(total)
    for (const m of moves) {
      const lap = Math.round(m.at * total)
      v = m.kind === 'zoom' ? zoom(v, m.by, lap, total) : m.kind === 'pan' ? pan(v, m.by, total) : follow(v, lap, total)
      const why = `${JSON.stringify(m)} gave ${v} of ${total}`
      assert.ok(v[0] >= -1e-9 && v[1] <= total + 1e-9, why)
      assert.ok(v[1] - v[0] >= Math.min(NARROW, total) - 1e-9, why)
      if (m.kind === 'follow') assert.ok(lap >= v[0] - 1e-9 && lap <= v[1] + 1e-9, why)
    }
  }))
})

test('no text in the browser storage can break the layout', () => {
  const shaped = fc.record({ now: fc.record({ panels: fc.array(fc.oneof(fc.constantFrom(...Object.keys(PANELS)), fc.string())), split: fc.array(fc.oneof(fc.double(), fc.string())) }), named: fc.anything() }, { requiredKeys: [] })
  fc.assert(fc.property(fc.oneof(fc.string(), fc.json(), shaped.map((x) => JSON.stringify(x))), (text) => {
    const s = load(() => ({ getItem: (k: string) => (k === KEY ? text : null), setItem: () => undefined }))
    for (const l of [s.now, ...s.named.map((x) => x[1])]) {
      assert.ok(l.panels.length >= 1 && l.panels.every((p) => Object.hasOwn(PANELS, p)) && new Set(l.panels).size === l.panels.length)
      assert.ok(l.split.length === 3 && l.split.every((x) => x >= LEAST && x <= MOST))
    }
  }), { numRuns: 500 })
})
