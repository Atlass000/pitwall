import type { Facts, RaceData } from './data'
import { row, seen, tyreAge } from './data.ts'
import { and, laps, ordinal, pct, signed } from './format.ts'
import { CAUTION, cautions } from './timeline.ts'

/** Answers to five fixed questions, built by rules from what the page already holds. There is no language model.
 * A sentence says what the data shows, which kind of number it is and where it comes from. Two facts may stand side by side,
 * but no sentence claims that one caused the other. Nothing after the chosen lap is read. */
export type Line = { text: string; label: 'measured' | 'estimated' | 'predicted' | 'simulated'; from: string }
export type Moved = { before: number; after: number; since: number; effects: { group: string; effect: number }[] }
export const QUESTIONS = { stand: 'Where do things stand?', gain: 'Who is gaining?', stop: 'Who has to stop?', moved: 'What moved the forecast?', unknown: 'What is not known?' } as const
export type Question = keyof typeof QUESTIONS
const BACK = 5, NEAR = 30, CLOSER = 0.5 // laps to look back, seconds within which a car counts as near, seconds that count as closing in
const DRY = ['SOFT', 'MEDIUM', 'HARD'], LINE = 'gaps at the line', TAPE = 'tyre record', EXIT = 'pit exits'

export function answer(q: Question, d: RaceData, r: Facts, lap: number, code: string, moved?: Moved): Line[] {
  const t = row(d, lap), old = Math.max(1, lap - BACK), o = row(d, old), name = d.codes, me = name.indexOf(code), f = d.forecast, now = d.timeline.rows[lap]
  const measured = (text: string, from: string): Line => ({ text, label: 'measured', from }), predicted = (text: string, from = f!.model): Line => ({ text, label: 'predicted', from })
  const running = name.map((_, i) => i).filter((i) => d.alive[t][i]).sort((a, b) => d.order[t][a] - d.order[t][b])
  const far = (i: number, k = t) => d.gap[k][i] >= 300 // the archive stops counting there
  const gap = (a: number, b: number, k = t) => d.gap[k][a] - d.gap[k][b], out = (i: number) => seen(r.pits[i], lap).some((p) => p.known > old)
  const behind = running.slice(1).map((i, k) => ({ i, j: running[k] })), recent = cautions(d).filter((c) => c.from <= lap && c.to > old)
  const names = (list: number[]) => and(list.map((i) => name[i]))

  if (q === 'stand') {
    const [a, b] = running, lines = [measured(`${name[a]} leads after lap ${lap}${b === undefined ? '' : `, ${gap(b, a).toFixed(1)} s ahead of ${name[b]}`}. ${now.laps_to_go === 1 ? 'One lap is' : `${laps(now.laps_to_go)} are`} left.`, LINE)]
    const on = recent.find((c) => c.to > lap)
    if (on) lines.push(measured(`${CAUTION[on.kind]} since lap ${on.from}.`, 'race control messages'))
    const k = running.indexOf(me)
    if (k > 1) lines.push(measured(`${code} is ${ordinal(k + 1)}, ${gap(me, running[k - 1]).toFixed(1)} s behind ${name[running[k - 1]]}${running[k + 1] === undefined ? ' and last of the running cars' : ` and ${gap(running[k + 1], me).toFixed(1)} s ahead of ${name[running[k + 1]]}`}.${r.down[t][me] ? ` It is ${laps(r.down[t][me])} behind the leader.` : ''}`, LINE))
    if (f) { const [x, y] = [...running].sort((p, s) => f.win[t][s] - f.win[t][p]); lines.push(predicted(`The forecast gives ${name[x]} ${pct(f.win[t][x])} to win${y === undefined ? '' : `, then ${name[y]} ${pct(f.win[t][y])}`}.`)) }
    return lines
  }

  if (q === 'gain') {
    if (lap <= 1) return [measured('One lap is not enough to see who is gaining.', LINE)]
    const lines: Line[] = [], since = `since lap ${old}`, held = `${LINE}, laps ${old} and ${lap}`, both = (i: number, j: number) => d.alive[o][i] && d.alive[o][j] && !far(i) && !far(i, o) && !out(i) && !out(j)
    const pairs = behind.filter(({ i, j }) => both(i, j)).map((p) => ({ ...p, by: gap(p.i, p.j, o) - gap(p.i, p.j), left: gap(p.i, p.j) }))
    const soon = (p: (typeof pairs)[0]) => (p.left * (lap - old)) / p.by // laps until it arrives, if it goes on like this
    const mine = pairs.find((p) => p.i === me), closing = pairs.filter((p) => p !== mine && p.left <= NEAR && p.by >= CLOSER).sort((a, b) => soon(a) - soon(b)).slice(0, mine ? 2 : 3)
    if (out(me)) lines.push(measured(`${code} left the pits in these laps, so its gaps are not compared.`, EXIT))
    for (const p of mine ? [mine, ...closing] : closing) {
      const { i, j, by, left } = p, younger = tyreAge(d, r, j, lap) - tyreAge(d, r, i, lap)
      lines.push(measured(Math.abs(by) < CLOSER ? `${name[i]} kept its gap to ${name[j]} ${since}, ${left.toFixed(1)} s.` : `${name[i]} ${by > 0 ? 'came' : 'fell'} ${Math.abs(by).toFixed(1)} s ${by > 0 ? `closer to ${name[j]}` : `further behind ${name[j]}`} ${since} and is ${left.toFixed(1)} s behind.`, held))
      if (by >= CLOSER && Math.abs(younger) >= BACK) lines.push(measured(`The tyres of ${name[i]} are ${laps(Math.abs(younger))} ${younger > 0 ? 'younger' : 'older'} than those of ${name[j]}.`, r.tyres[i].length && r.tyres[j].length ? TAPE : EXIT))
      if (by >= CLOSER && left > 1 && !recent.length && soon(p) <= Math.min(15, now.laps_to_go)) lines.push({ text: `At this rate ${name[i]} would reach ${name[j]} in ${laps(Math.ceil(soon(p)))}.`, label: 'estimated', from: `the change ${since}, continued in a straight line` })
    }
    if (!closing.length) lines.push(measured(`No ${mine ? 'other ' : ''}car came ${CLOSER} s or more closer to the one ahead ${since}, leaving out cars that stopped.`, held))
    const up = running.filter((i) => d.alive[o][i]).map((i) => ({ i, by: d.order[o][i] - d.order[t][i] })).filter((x) => x.by > 1).sort((a, b) => b.by - a.by).slice(0, 2)
    for (const { i, by } of up) {
      const passed = name.map((_, j) => j).filter((j) => d.order[o][j] < d.order[o][i] && d.order[t][j] > d.order[t][i]), stopped = passed.filter(out), gone = passed.filter((j) => !d.alive[t][j])
      lines.push(measured(`${name[i]} is ${by} places further up than on lap ${old}.${stopped.length ? ` Of the cars it is now ahead of, ${names(stopped)} stopped in these laps.` : ''}${gone.length ? ` ${names(gone)} ${gone.length > 1 ? 'have' : 'has'} no more lap times.` : ''}`, stopped.length ? `running order and ${EXIT}` : 'running order'))
    }
    if (recent.length) lines.push(measured(`Part of these laps ran under caution: ${and([...new Set(recent.map((c) => CAUTION[c.kind].toLowerCase()))])}.`, 'race control messages'))
    return lines
  }

  if (q === 'stop') {
    const lines: Line[] = [], sets = (i: number) => new Set(seen(r.tyres[i], lap).map((s) => s.compound))
    const known = running.filter((i) => sets(i).size && !sets(i).has('UNKNOWN')), wet = known.filter((i) => [...sets(i)].some((c) => !DRY.includes(c))), one = known.filter((i) => !wet.includes(i) && sets(i).size === 1)
    if (known.length) {
      const whom = one.length === known.length && one.length > 3 ? `All ${one.length} running cars` : names(one)
      if (one.length) lines.push(measured(`${whom} ${one.length > 1 ? 'have' : 'has'} used only one dry compound so far. The usual rule of a dry race asks for two.`, `${TAPE} up to lap ${lap}. A rule made for a single race is not in the data`))
      else if (!wet.length) lines.push(measured('Every running car has used two dry compounds. The usual rule asks for no further stop.', `${TAPE} up to lap ${lap}. A rule made for a single race is not in the data`))
      if (wet.length) lines.push(measured(`${wet.length === known.length ? 'All running cars have' : `${names(wet)} ${wet.length > 1 ? 'have' : 'has'}`} used wet-weather tyres. The usual rule does not ask them for two dry compounds.`, TAPE))
    } else {
      const none = running.filter((i) => !seen(r.pits[i], lap).length)
      lines.push(measured('Tyres were not recorded for this race, so the two-compound rule cannot be checked.', 'contents of the archive'))
      lines.push(measured(none.length ? `${none.length === running.length ? 'No running car' : names(none)} ${none.length === running.length ? 'has stopped yet' : `${none.length > 1 ? 'have' : 'has'} not stopped yet`}.` : 'Every running car has stopped at least once.', EXIT))
    }
    const oldest = [...running].sort((a, b) => tyreAge(d, r, b, lap) - tyreAge(d, r, a, lap))[0]
    if (oldest !== undefined) lines.push(measured(`${name[oldest]} has gone longest on one set, ${laps(tyreAge(d, r, oldest, lap))}.`, known.length ? TAPE : EXIT))
    if (f) {
      const likely = [...running].sort((a, b) => f.pit[t][b] - f.pit[t][a]).filter((i) => f.pit[t][i] >= 0.1).slice(0, 3)
      lines.push(predicted(likely.length ? `The pit model sees the best chance of a stop on the next lap for ${and(likely.map((i) => `${name[i]}, ${pct(f.pit[t][i])}`))}.` : 'The pit model gives no car a chance of 10% or more to stop on the next lap.', 'pit model'))
    }
    return lines
  }

  if (q === 'moved') {
    if (!f) return [measured('There is no forecast for this race. The races of 2023 only trained the model.', 'contents of the archive')]
    if (!d.alive[t][me]) return [measured(`${code} has no ${r.done[t][me] ? 'more lap times' : 'finished lap yet'}, so there is no forecast for it.`, 'lap times')]
    if (lap < 2) return [predicted(`The first forecast gives ${code} ${pct(f.win[t][me])} to win. There is no earlier one to compare it with.`)]
    const since = moved?.since ?? Math.max(1, lap - 3), b = row(d, since), lines: Line[] = []
    lines.push(predicted(`The win chance of ${code} went from ${pct(f.win[b][me])} to ${pct(f.win[t][me])} between lap ${since} and lap ${lap}.`))
    const parts = (moved?.effects ?? []).filter((e) => Math.abs(e.effect) >= 0.005).slice(0, 2)
    for (const e of parts) lines.push(predicted(`${signed(100 * e.effect, 1)} points go with the inputs on ${e.group.toLowerCase()}.`, `this group of inputs set back to lap ${since}, and the model run again`))
    if (moved && !parts.length) lines.push(predicted('No group of inputs moved it by half a point or more.', `each group of inputs set back to lap ${since}, and the model run again`))
    if (d.season < 2025) lines.push(predicted('There is no breakdown by input for 2024, the season the model learned from.', 'model test plan'))
    const [p0, p1] = [d.order[b][me], d.order[t][me]], left = seen(r.pits[me], lap).filter((p) => p.known > since).length
    const facts = [p0 !== p1 && `went from ${ordinal(p0)} to ${ordinal(p1)}`, left > 0 && 'left the pits', p1 > 1 && Math.abs(d.gap[b][me] - d.gap[t][me]) >= CLOSER && `${d.gap[t][me] < d.gap[b][me] ? 'came' : 'fell'} ${Math.abs(d.gap[b][me] - d.gap[t][me]).toFixed(1)} s ${d.gap[t][me] < d.gap[b][me] ? 'closer to' : 'further behind'} the leader`].filter((x): x is string => !!x)
    lines.push(measured(facts.length ? `In the same laps ${code} ${and(facts)}.` : `In the same laps ${code} kept its place and its gap.`, `running order and ${LINE}`))
    const jump = running.map((i) => ({ i, by: f.win[t][i] - f.win[t - 1][i] })).sort((x, y) => Math.abs(y.by) - Math.abs(x.by))[0]
    if (jump && Math.abs(jump.by) >= 0.01) lines.push(predicted(`The largest change on the last lap is ${name[jump.i]}, ${signed(100 * jump.by, 1)} points.`))
    return lines
  }

  const lines: Line[] = [], held = 'contents of the archive', late = running.filter((i) => r.done[t][i] < lap), waiting = d.untimed.filter(([k]) => k === lap).map(([, c]) => c), gone = name.filter((c, i) => !d.alive[t][i] && !waiting.includes(c))
  if (!r.tyres.some((x) => x.length)) lines.push(measured('Tyre compounds were not recorded for this race.', held))
  if (!d.timeline.messages) lines.push(measured('Race control messages are missing, so cautions and penalties are not shown.', held))
  if (!d.weather.length) lines.push(measured('The weather was not recorded for this race.', held))
  if (!f) lines.push(measured('There is no forecast. The races of 2023 only trained the model.', held))
  if (waiting.length) lines.push(measured(`${and(waiting)} ${waiting.length > 1 ? 'have' : 'has'} no finished lap yet.`, 'lap times'))
  if (gone.length) lines.push(measured(`There are no more lap times from ${and(gone)}. The reason is part of the official result, which this page shows at the flag.`, 'lap times'))
  if (late.length) lines.push(measured(`${late.length === 1 ? `The gap of ${name[late[0]]} is` : `${late.length} gaps are`} one lap old or older, because the car had not finished lap ${lap} at this moment, 30 s after the leader.`, LINE))
  lines.push(measured('Fuel, damage, tyre temperature, engine settings, team radio and team plans are not in the archive.', held))
  return lines
}
