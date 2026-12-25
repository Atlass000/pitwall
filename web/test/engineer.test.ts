import assert from 'node:assert/strict'
import test from 'node:test'
import { QUESTIONS, answer, type Question } from '../src/engineer.ts'
import { race, spliced } from './race.ts'

const ASKED = Object.keys(QUESTIONS) as Question[], LABELS = ['measured', 'estimated', 'predicted', 'simulated']
const all = ({ d, r }: ReturnType<typeof race>, lap: number, code: string) => ASKED.map((q) => answer(q, d, r, lap, code))

test('every sentence names its kind and its evidence, and none claims a cause', () => {
  for (let seed = 1; seed <= 60; seed++) for (const [laps, cars] of [[44, 18], [78, 22], [150, 26]]) for (const kind of [{}, { recorded: false }, { recorded: false, forecast: false }]) {
    const a = race(laps, cars, seed, kind)
    for (const lap of [1, 2, 7, 30, laps - 1]) for (const lines of all(a, lap, a.d.codes[(seed + lap) % cars])) {
      assert.ok(lines.length > 0)
      for (const x of lines) {
        assert.ok(LABELS.includes(x.label) && x.from.length > 3, JSON.stringify(x))
        assert.doesNotMatch(x.text, /because|caused|due to|thanks to|NaN|undefined|null|Infinity/i, x.text)
        assert.match(x.text, /^[A-Z+−].*\.$/)
      }
    }
  }
})

test('the rest of the race cannot change an answer', () => {
  for (let seed = 1; seed <= 40; seed++) {
    const a = race(78, 22, seed), b = race(78, 22, seed + 500)
    for (const lap of [1, 6, 30, 77]) { const c = spliced(a, b, lap), code = a.d.codes[seed % 22]; assert.deepEqual(all(c, lap, code), all(a, lap, code), `seed ${seed}, lap ${lap}`) }
  }
})

/** Three cars over 30 laps, made by hand so the right answers are known. BBB comes 0.8 s closer to AAA on every lap. */
function small() {
  const { d, r } = race(30, 3, 1)
  const gap = Array.from({ length: 29 }, (_, k) => [0, 20 - k * 0.8, 40])
  Object.assign(d, { codes: ['AAA', 'BBB', 'CCC'], order: gap.map(() => [1, 2, 3]), gap, alive: gap.map(() => [true, true, true]), neutral: [], season: 2025 })
  Object.assign(d.forecast!, { win: gap.map((_, k) => [0.7 - 0.02 * k, 0.2 + 0.02 * k, 0.1]), pit: gap.map(() => [0.02, 0.4, 0.1]) })
  Object.assign(r, { codes: d.codes, done: gap.map((_, k) => [k + 1, k + 1, k + 1]), down: gap.map(() => [0, 0, 0]), pits: [[], [{ after: 7, known: 8, lane: 20, still: 2 }], []], tyres: [[{ start: 1, known: 0, compound: 'HARD', age: 0 }], [{ start: 1, known: 0, compound: 'HARD', age: 0 }, { start: 8, known: 8, compound: 'SOFT', age: 1 }], [{ start: 1, known: 0, compound: 'MEDIUM', age: 5 }]] })
  return { d, r }
}

test('the right answers for a race made by hand', () => {
  const { d, r } = small(), text = (q: Question, lap = 15, code = 'BBB', moved?: Parameters<typeof answer>[5]) => answer(q, d, r, lap, code, moved).map((x) => x.text)
  assert.equal(text('stand')[0], 'AAA leads after lap 15, 8.8 s ahead of BBB. 15 laps are left.')
  assert.equal(text('stand', 15, 'CCC')[1], 'CCC is 3rd, 31.2 s behind BBB and last of the running cars.')
  assert.deepEqual(text('gain'), ['BBB came 4.0 s closer to AAA since lap 10 and is 8.8 s behind.', 'The tyres of BBB are 6 laps younger than those of AAA.', 'At this rate BBB would reach AAA in 11 laps.', 'No other car came 0.5 s or more closer to the one ahead since lap 10, leaving out cars that stopped.'])
  assert.deepEqual(text('gain', 9), ['BBB left the pits in these laps, so its gaps are not compared.', 'No car came 0.5 s or more closer to the one ahead since lap 4, leaving out cars that stopped.'])
  assert.equal(text('gain', 15, 'CCC')[0], 'CCC fell 4.0 s further behind BBB since lap 10 and is 31.2 s behind.')
  assert.equal(text('stop')[0], 'AAA and CCC have used only one dry compound so far. The usual rule of a dry race asks for two.')
  assert.equal(text('stop')[1], 'CCC has gone longest on one set, 20 laps.')
  assert.equal(text('stop')[2], 'The pit model sees the best chance of a stop on the next lap for BBB, 40% and CCC, 10%.')
  assert.equal(text('moved')[0], 'The win chance of BBB went from 42% to 48% between lap 12 and lap 15.')
  assert.ok(text('moved', 15, 'BBB', { before: 0.42, after: 0.48, since: 12, effects: [{ group: 'Recent pace', effect: 0.041 }, { group: 'Race stage', effect: 0.001 }] }).includes('+4.1 points go with the inputs on recent pace.'))
  assert.ok(text('moved').includes('In the same laps BBB came 2.4 s closer to the leader.'))
})

test('missing data is named, not filled in', () => {
  const { d, r } = race(78, 20, 4, { recorded: false, forecast: false }), text = answer('unknown', d, r, 30, d.codes[0]).map((x) => x.text).join(' ')
  for (const part of ['Tyre compounds', 'Race control messages', 'weather', 'no forecast', 'Fuel, damage']) assert.ok(text.includes(part), part)
  assert.ok(answer('stop', d, r, 30, d.codes[0]).some((x) => x.text.includes('cannot be checked')))
  assert.ok(answer('moved', d, r, 30, d.codes[0])[0].text.includes('no forecast'))
})
