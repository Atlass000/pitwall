import { Clock, RacePicker, useRace } from './clock'
import { chosen, row, type RaceItem } from './data'
import { lapRange, within } from './laps'
import { Compare, Control, Driver, Engineer, Grid, Official, Order, Weather, WinChart, useBefore, useResult } from './panels'
import type { Sel } from './player'
import { useClock } from './store'
import { Panel, State } from './ui'

export { Clock, RacePicker } from './clock'
export type { RaceData, RaceItem } from './data'
export type { Sel } from './player'
export const ENGINEER = 'Fixed rules over the data on this page. There is no language model behind it. Facts that stand side by side happened in the same laps, which does not prove that one caused the other.'

function BeforeRace({ sel, toStandings }: { sel: Sel; toStandings: (after: number) => void }) {
  const b = useBefore(sel).data
  return <Panel title="The grid" kind={b?.forecast ? ['measured', 'predicted'] : 'measured'} note={!b ? undefined : b.forecast ? 'Forecast made on the grid from earlier races. It is a different model from the one that runs during the race.' : 'There is no forecast from before the start in this copy.'}>
    <Grid sel={sel} />{sel.round > 1 && <div><button onClick={() => toStandings(sel.round - 1)}>Standings before this race</button></div>}</Panel>
}

function OfficialResult({ sel, toStandings }: { sel: Sel; toStandings: (after: number) => void }) {
  const { data: r, error, again } = useResult(sel, true)
  if (!r) return <State error={error} what="Loading the official result" again={again} />
  return <Panel title="Official result" kind="measured" note={`${r.changed.length ? `${r.changed.join(', ')} finished in another place on the road. ` : ''}${r.note}`}><Official r={r} /><div><button onClick={() => toStandings(sel.round)}>Standings after this race</button></div></Panel>
}

export function RaceView({ races, toStrategy, toStandings }: { races: RaceItem[]; toStrategy: () => void; toStandings: (after: number) => void }) {
  const { sel, playing, view } = useClock(), { d, r, error, again, missing } = useRace(sel)
  const head = <div className="bar"><RacePicker races={races} sel={sel} /><a className="note" href={`/api/v1/export/laps.csv?season=${sel.season}&rd=${sel.round}`}>Download lap data as CSV</a></div>
  if (!d) return <>{head}<State error={error} what="Loading the race" again={again} /></>
  const range = lapRange(d.timeline, 'replay'), lap = within(sel.lap, range), car = chosen(d, sel.code, lap), at = { d, r, lap, car, sel, playing }, f = d.forecast, person = d.entrants.find((e) => e.code === d.codes[car])!
  const clock = <Clock key={`${sel.season}/${sel.round}`} d={d} r={r} range={range} car={car} />
  if (lap === 0) return <>{head}{clock}<BeforeRace sel={sel} toStandings={toStandings} /></>
  if (lap === range[1]) return <>{head}{clock}<OfficialResult sel={sel} toStandings={toStandings} /></>
  return <>{head}{clock}
    <div className="race">
      <div className="stack">
        <Panel title={`Running order after lap ${lap}`} kind={f ? ['measured', 'predicted'] : 'measured'} note={`Rebuilt from archived lap times, as known 30 seconds after the leader crossed the line. A gap is the time behind the leader at the car's own last completed lap.${f ? '' : ' There are no forecasts for 2023, because those races only trained the model.'}${missing ? ` Tyres and stops could not be loaded: ${missing}` : ''}`}><Order d={d} r={r} lap={lap} car={car} /></Panel>
        <div className="stack later-on"><Panel title="Race control" kind="measured"><Control d={d} lap={lap} /></Panel><Panel title="Weather" kind="measured"><Weather d={d} lap={lap} /></Panel></div>
      </div>
      <div className="stack">
        {f && <Panel title="Win probability by lap" kind="predicted" note={<>Select a lap on the chart to jump to it. {f.model}.</>}><WinChart d={d} lap={lap} car={car} view={view} /></Panel>}
        {f && <Panel title={`${person.driver}, ${person.constructor}`} kind={d.alive[row(d, lap)][car] ? 'predicted' : undefined}><Driver {...at} toStrategy={toStrategy} /></Panel>}
        <Panel title="Race engineer" note={ENGINEER}><Engineer {...at} /></Panel>
        <Panel title="Lap times against another driver" kind="measured" note="Cumulative lap time difference. Above zero means more time spent on track. Missing lap times are skipped, and only laps that both cars had finished count."><Compare {...at} /></Panel>
      </div>
    </div>
  </>
}
