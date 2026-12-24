import assert from 'node:assert/strict'
import test from 'node:test'
import { KEY, PANELS, START, clean, count, drop, keep, load, name, put, save, share, type PanelId } from '../src/layout.ts'

const memory = (text: string | null = null) => { let kept = text; return { getItem: () => kept, setItem: (_: string, v: string) => { kept = v } } }

test('a layout survives the trip through the browser storage', () => {
  const box = memory(), s = keep({ now: { panels: ['stints', 'gaps', 'circuit'], split: [33.3, 61, 50] }, named: [] }, 'Tyres')
  assert.equal(save(() => box, s), true)
  assert.deepEqual(load(() => box), s)
  assert.deepEqual(drop(s, 'Tyres').named, [])
})

test('whatever stands in the storage, the page gets a layout it can draw', () => {
  const junk = ['', '{', 'null', '[]', '7', '"x"', '{"now":null}', '{"now":{"panels":["order"],"split":[1,2,3]}}', '{"now":{"panels":["order","order"],"split":[1,2,3]}}', '{"now":{"panels":["order","win"],"split":[1,2]}}', '{"now":{"panels":["order","win"],"split":[null,2,3]}}',
    '{"now":{"panels":["toString","__proto__"],"split":[50,50,50]}}', '{"named":[["x"],[1,2],["",{}],null]}', '{"named":{"a":1}}']
  for (const text of junk) assert.deepEqual(load(() => memory(text)), { now: START, named: [] }, text)
  assert.deepEqual(clean({ panels: ['order', 'evil', 'win', 'gaps', 'stints', 'places'], split: [-5, 500, 50] }), { panels: ['order', 'win', 'gaps', 'stints'], split: [20, 80, 50] })
})

test('a browser without storage still works', () => {
  const none = () => { throw new DOMException('denied', 'SecurityError') }
  assert.deepEqual(load(none), { now: START, named: [] })
  assert.equal(save(none, load(none)), false)
  const full = { setItem: () => { throw new DOMException('full', 'QuotaExceededError') } }
  assert.equal(save(() => full, load(none)), false)
})

test('panels change places instead of showing twice', () => {
  const l = { panels: ['order', 'win', 'gaps'] as PanelId[], split: START.split }
  assert.deepEqual(put(l, 0, 'gaps').panels, ['gaps', 'win', 'order'])
  assert.deepEqual(put(l, 1, 'circuit').panels, ['order', 'circuit', 'gaps'])
  for (const n of [2, 3, 4]) { const c = count(l, n); assert.equal(c.panels.length, n); assert.equal(new Set(c.panels).size, n); assert.ok(c.panels.every((p) => p in PANELS)) }
  assert.deepEqual([share(1), share(99), share(44.44)], [20, 80, 44.4])
})

test('names are tidy and the list stays short', () => {
  assert.equal(name('  My   race  '), 'My race')
  let s = load(() => memory())
  for (let k = 0; k < 50; k++) s = keep(s, `Layout ${k}`)
  assert.equal(s.named.length, 20)
  s = keep(s, 'Layout 45'); assert.equal(s.named.filter(([n]) => n === 'Layout 45').length, 1)
  assert.match(KEY, /^pitwall/)
})
