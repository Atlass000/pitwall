import assert from 'node:assert/strict'
import test from 'node:test'
import { ago, aimOf, chance, countdown, daysTo, doubts, freshness, gathered, link, missing, moves, origin, person, phase, reasons, shifts, shiftText, stages, sums, track, use, utc, when, type Answer, type Driver, type Fact, type Forecast, type Lock, type Session, type Source } from '../src/nextrace.ts'

// All names and numbers here are invented.
const M = 60_000, H = 60 * M, D = 24 * H, START = '2027-03-07T15:00:00Z', T = Date.parse(START)
const driver = (id: string, win: number, podium: number, points: number, without: Driver['without_news'] = null): Driver => ({ driver_id: id, name: id, code: id.toUpperCase(), team: 'Team', win, podium, points, retire: 0.1, grid: { middle: 5, low: 2, high: 9, known: false }, without_news: without })
const forecast = (more: Partial<Forecast> = {}): Forecast => ({ stage: 'before_weekend', made_utc: START, known_until_utc: START, model: 'm', version: '1', drivers: [], used: [], ignored: [], missing: [], ...more })
const fact = (more: Partial<Fact> = {}): Fact => ({ id: 'f1', kind: 'grid_penalty', driver_id: 'a', constructor_id: null, places: 5, title: 't', source: null, published_utc: null, read_utc: null, status: 'official', usable: true, why_not: null, ...more })
const session = (name: string, state: Session['state'] = 'waiting'): Session => ({ name, state, start_utc: START })

test('the countdown keeps two units and shows seconds only in the last hour', () => {
  assert.equal(countdown(66 * D + 4 * H + 59 * M), '66 days 4 hours')
  assert.equal(countdown(D + H), '1 day 1 hour')
  assert.equal(countdown(D - 1), '23 hours 59 minutes')
  assert.equal(countdown(H), '1 hour 0 minutes')
  assert.equal(countdown(H - 1000), '59 minutes 59 seconds')
  assert.equal(countdown(61_999), '1 minute 1 second')
  for (const ms of [0, -1, -5 * D]) assert.equal(countdown(ms), '0 minutes 0 seconds')
})

test('a time is the same moment in every zone, across midnight and summer time', () => {
  assert.equal(when(START, 'UTC'), 'Sun, 7 Mar 2027, 15:00')
  assert.equal(when(START, 'Europe/Istanbul'), 'Sun, 7 Mar 2027, 18:00')
  assert.equal(when(START, 'Pacific/Auckland'), 'Mon, 8 Mar 2027, 04:00')
  assert.equal(when('2027-03-28T00:30:00Z', 'Europe/Berlin'), 'Sun, 28 Mar 2027, 01:30')
  assert.equal(when('2027-03-28T01:30:00Z', 'Europe/Berlin'), 'Sun, 28 Mar 2027, 03:30')
  assert.equal(when('2027-03-07T00:00:00Z', 'UTC'), 'Sun, 7 Mar 2027, 00:00') // never 24:00
})

test('a time without a zone is UTC, and a bare day stays that day everywhere', () => {
  assert.equal(utc('2027-03-07T15:00:00')?.ms, T)
  assert.equal(utc('2027-03-07T18:00:00+03:00')?.ms, T)
  for (const zone of ['America/Los_Angeles', 'Pacific/Auckland']) assert.equal(when('2027-03-07', zone), 'Sun, 7 Mar 2027')
  for (const bad of [null, undefined, '', 'soon', '2027-13-45T00:00:00Z']) { assert.equal(utc(bad), null); assert.equal(when(bad), 'not known') }
  assert.equal(daysTo(Date.parse('2027-03-07'), T - D), 1)
  assert.equal(daysTo(Date.parse('2027-03-07'), T), 0)
})

test('ages are whole units and never negative', () => {
  assert.equal(ago(START, T + 30_000), 'just now')
  assert.equal(ago(START, T - H), 'just now') // the clocks of two computers differ
  assert.equal(ago(START, T + 90 * M), '1 hour ago')
  assert.equal(ago(START, T + 3 * D), '3 days ago')
  assert.equal(ago(null, T), 'at an unknown time')
})

test('a race is ahead, running or over, and a finished session decides before the clock', () => {
  const r = { race_utc: START, sessions: [session('race')] }
  assert.deepEqual([T - 1, T, T + 5 * H, T + 6 * H].map((t) => phase(r, t)), ['before', 'running', 'running', 'over'])
  assert.equal(phase({ ...r, sessions: [session('race', 'done')] }, T + 2 * H), 'over')
  assert.equal(phase({ race_utc: null, sessions: [] }, T), 'no date')
  const day = { race_utc: '2027-03-07', sessions: [] }
  assert.deepEqual([T - D, T, T + D].map((t) => phase(day, t)), ['before', 'before', 'over'])
})

test('data grow old faster close to the race, and a failed reading does not make them new', () => {
  const read = (ms: number, state: Source['state'] = 'ok'): Source => ({ name: 's', url: null, read_utc: new Date(ms).toISOString(), state, note: null }), race = { race_utc: START }
  assert.equal(freshness([read(T - 10 * D)], race, T - 10 * D + 23 * H).old, false)
  assert.equal(freshness([read(T - 10 * D)], race, T - 10 * D + 25 * H).old, true)
  assert.equal(freshness([read(T - D)], race, T - D + 2 * H).old, false)
  assert.equal(freshness([read(T - D)], race, T - D + 4 * H).old, true)
  assert.equal(freshness([read(T - D), read(T - 20 * H, 'failed')], race, T - 20 * H).old, true)
  assert.deepEqual(freshness([], race, T), { read: null, old: false })
})

test('the stages before the reached one are passed and the next one names the session it waits for', () => {
  const week = ['fp1', 'fp2', 'fp3', 'qualifying', 'race'].map((n) => session(n)), of = (r: Parameters<typeof stages>[0], s = week) => stages(r, s)
  assert.deepEqual(of(null).map((s) => s.state), ['next', 'later', 'later', 'later'])
  assert.deepEqual(of('after_practice').map((s) => s.state), ['passed', 'now', 'next', 'later'])
  assert.deepEqual(of('on_the_grid').map((s) => s.state), ['passed', 'passed', 'passed', 'now'])
  assert.deepEqual(of('before_weekend').map((s) => s.opens?.name), [undefined, 'fp3', 'qualifying', 'race'])
  const sprint = ['fp1', 'sprint_qualifying', 'sprint', 'qualifying', 'race'].map((n) => session(n))
  assert.deepEqual(of('before_weekend', sprint).map((s) => s.opens?.name), [undefined, 'fp1', 'qualifying', 'race'])
  assert.equal(of('before_weekend', [session('fp1'), session('fp2', 'cancelled')])[1].opens?.name, 'fp1')
  assert.equal(of('before_weekend', [])[1].opens, null)
})

test('a chance before the race is never written as certain', () => {
  assert.deepEqual([0, 0.004, 0.005, 0.314, 0.994, 0.996, 1, null, NaN].map((v) => chance(v)), ['<1%', '<1%', '1%', '31%', '99%', '>99%', '>99%', '–', '–'])
  assert.notEqual(chance(0.995), '100%')
})

test('a change by news is told in percentage points, the largest first, and rounding is no change', () => {
  const d = driver('a', 0.31, 0.6, 0.9, { win: 0.36, podium: 0.72, points: 0.903 })
  assert.deepEqual(shifts(d).map(shiftText), ['podium −12.0', 'win −5.0'])
  assert.deepEqual(shifts(driver('b', 0.2, 0.4, 0.8, { win: 0.1, podium: 0.4, points: 0.8 })).map(shiftText), ['win +10.0'])
  assert.deepEqual(shifts(driver('b', 0.2, 0.4, 0.8, { win: 0.196, podium: 0.4, points: 0.8 })), [])
  assert.deepEqual(shifts(driver('b', 0.2, 0.4, 0.8)), [])
})

test('the reason for a change is the news about the driver, or about others', () => {
  const f = forecast({ used: [{ fact_id: 'f1', driver_id: 'a', effect: 'Five places back.' }, { fact_id: 'f2', driver_id: 'a', effect: 'New engine.' }] })
  assert.deepEqual(reasons(f, 'a'), ['Five places back.', 'New engine.'])
  assert.match(reasons(f, 'b')[0], /other drivers/)
})

test('chances add up to one winner, three podium places and ten in the points', () => {
  const field = Array.from({ length: 22 }, (_, k) => driver(`d${k}`, 1 / 22, 3 / 22, 10 / 22))
  assert.equal(sums(field).right, true)
  assert.equal(sums([{ ...field[0], win: 0.2 }, ...field.slice(1)]).right, false)
  assert.equal(sums(field.slice(1)).right, false)
  assert.equal(sums([]).right, false)
})

test('every fact says whether it was used, or why not', () => {
  const f = forecast({ used: [{ fact_id: 'f1', driver_id: 'a', effect: 'Five places back.' }], ignored: [{ fact_id: 'f2', why: 'The driver is not named.' }] })
  assert.deepEqual(use(fact(), f), { used: true, text: 'Used: Five places back.' })
  assert.deepEqual(use(fact({ id: 'f2' }), f), { used: false, text: 'Not used: The driver is not named.' })
  assert.equal(use(fact({ id: 'f3', usable: false, why_not: 'Upgrades have no measured effect.' }), f).text, 'Not used: Upgrades have no measured effect.')
  assert.match(use(fact({ id: 'f4' }), f).text, /after this forecast/)
  assert.match(use(fact(), null).text, /no forecast yet/)
})

test('only plain https addresses become links', () => {
  assert.equal(link('https://example.org/a?b=1'), 'https://example.org/a?b=1')
  for (const bad of ['http://example.org', 'javascript:alert(1)', 'JaVaScRiPt:alert(1)', ' data:text/html,x', '//example.org', '/local', 'https://user:pw@example.org', '', null, undefined]) assert.equal(link(bad), null, String(bad))
})

test('the lines from lock to lock hold the leaders, in order, with holes where a driver was missing', () => {
  const lock = (seq: number, drivers: [string, number][] | null): Lock => ({ seq, stage: 'before_weekend', made_utc: START, sha256: 'x', ...(drivers ? { forecast: { drivers: drivers.map(([id, win]) => ({ driver_id: id, code: id, win })) } } : {}) })
  const m = moves([lock(3, [['a', 0.1], ['b', 0.5]]), lock(1, [['a', 0.6], ['c', 0.2]]), lock(2, null)], 2)
  assert.deepEqual(m.seqs, [1, 3])
  assert.deepEqual(m.lines, [{ code: 'a', points: [[1, 0.6], [3, 0.1]] }, { code: 'b', points: [[1, null], [3, 0.5]] }])
  assert.deepEqual(moves([lock(1, null)]), { seqs: [], lines: [] })
})

test('what is missing names the start time, the weather and every source that did not answer, once', () => {
  const race = { season: 2027, round: 1, name: 'x', circuit_id: 'x', circuit: null, race_utc: null, sprint: false, sessions: [] }
  const a: Answer = { race, forecast: forecast({ missing: ['No practice yet.', 'No practice yet.'] }), facts: [], weather: null, sources: [{ name: 'One', url: null, read_utc: null, state: 'refused', note: null }, { name: 'Two', url: null, read_utc: null, state: 'failed', note: null }, { name: 'Three', url: null, read_utc: null, state: 'ok', note: null }], locks: [], circuit_history: [], calendar: [], note: null }
  assert.deepEqual(missing(a), ['No practice yet.', 'The start time of the race is not published yet.', 'There is no weather forecast for the race yet.', 'One refused to answer.', 'Two could not be read.'])
})

test('ids become names and names stay', () => {
  assert.deepEqual(['lando-norris', 'Nyck de Vries', null].map(person), ['Lando Norris', 'Nyck de Vries', '–'])
})

test('the report is read by stage, in order, and what does not fit is left out', () => {
  const value = { value: 1.5, low: 1.2, high: 1.8 }, row = { races: 40, scores: { nll: value, top1: 0.4, podium: 'high' }, vs_baseline: { name: 'grid', nll: { mean: -0.1, low: -0.2, high: 0 } } }
  const t = track({ note: 'n', stages: [{ stage: 'on_the_grid', ...row }, { stage: 'before_weekend', ...row }, { stage: 'other', ...row }], locks: { stages: { after_practice: { races: 1, scores: { nll: 2 } } } } })
  assert.deepEqual(t.study.map((s) => s.stage), ['before_weekend', 'on_the_grid'])
  assert.deepEqual(t.study[0], { stage: 'before_weekend', races: 40, values: { nll: value, top1: { value: 0.4, low: null, high: null } }, against: { name: 'grid', mean: -0.1, low: -0.2, high: 0 } })
  assert.deepEqual(track({ stages: { on_the_grid: { ...row, vs_baseline: { mean: 1, low: 0, high: 2 } } } }).study[0].against, { name: 'the simple rule', mean: 1, low: 0, high: 2 })
  assert.deepEqual(t.locks, [{ stage: 'after_practice', races: 1, values: { nll: { value: 2, low: null, high: null } }, against: null }])
  for (const junk of [null, undefined, 3, 'x', [], {}, { stages: null, locks: [] }]) assert.deepEqual(track(junk), { study: [], period: null, later: [], laterPeriod: null, locks: [], note: null })
})

test('the report keeps the two periods apart', () => {
  const row = { races: 3, scores: { nll: 1 } }, t = track({ period: '2014-2022', stages: { after_practice: row }, later: { period: '2023-2026', stages: { after_practice: { ...row, scores: { nll: 2 } }, on_the_grid: row } } })
  assert.deepEqual([t.period, t.laterPeriod], ['2014 to 2022', '2023 to 2026'])
  assert.deepEqual([t.study.length, t.later.length, t.study[0].values.nll?.value, t.later[0].values.nll?.value], [1, 2, 1, 2])
})

test('a started race has one origin of its forecast and never two', () => {
  assert.equal(origin(forecast({ from_lock: true, sha256: 'a'.repeat(64) })), 'This forecast was locked before the start, checksum aaaaaaaaaaaa.')
  assert.equal(origin(forecast({ from_lock: true })), 'This forecast was locked before the start.')
  for (const from_lock of [false, undefined]) { const t = origin(forecast({ from_lock, sha256: null })); assert.match(t, /worked out later/); assert.doesNotMatch(t, /locked|checksum/) }
})

test('doubts about the model are told apart from missing data', () => {
  const bad = ['In the first 3 rounds of a season the model was not shown to be better than its simple baseline.', 'In rounds 1 to 3 of 2023 to 2026 the model was worse.', 'High chances of points are too high.', 'The scores of this model are not here.']
  assert.deepEqual(doubts(forecast({ missing: ['The cars of the last race in the history are used (2026, round 24).', ...bad, 'No practice yet.'] })), bad)
})

test('an address with two numbers names a race of this page, and all others do not', () => {
  assert.deepEqual(aimOf('#next/2027/3'), { season: 2027, round: 3 })
  for (const other of ['', '#next', '#next/2027', '#next/2027/0', '#next/2026/7/30/', '#race/2027/3', '#next/x/3']) assert.equal(aimOf(other), null, other)
})

test('a calendar alone is not a reading of the weekend', () => {
  const race = { season: 2027, round: 1, name: 'x', circuit_id: 'x', circuit: null, race_utc: START, sprint: false, sessions: [] }, source: Source = { name: 'Calendar', url: null, read_utc: START, state: 'ok', note: null }
  const a = (has_state?: boolean): Answer => ({ race, forecast: null, facts: [], weather: null, sources: [source], locks: [], circuit_history: [], calendar: has_state === undefined ? [] : [{ ...race, has_state }], note: null })
  assert.deepEqual([a(false), a(true), a()].map(gathered), [false, true, true])
})
