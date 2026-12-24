import { useState } from 'react'
import { COLOURS, Legend, Lines, Panel, Pick, Prob, State, pct, signed, useApi } from './ui'

type Seasons = { seasons: { year: number; driver: string; constructor: string | null; points: number; races: number; winners: number }[] }
type Season = { drivers: { position_text: string; driver: string; points: number }[]; constructors: { position_text: string; constructor: string; points: number }[]; races: { round: number; date: string; grand_prix_id: string; circuit_id: string; winner: string | null; pole: string | null; retired: number | null; forecast: boolean }[] }
type Race = { name: string; date: string; results: { position_text: string; driver: string; constructor: string; grid_position_text: string | null; laps: number | null; points: number | null; reason_retired: string | null; win?: number | null; podium?: number | null; retire?: number | null }[]; forecast: { trained_on: string } | null }
type Title = { after: number; remaining: number; max_points: number; note: string; drivers: { driver: string; points: number; chance: number; simulated: number; low: number; high: number; can_win: boolean }[] }
const words = (s: string) => s.replace(/-/g, ' ').replace(/\b\w/g, (m) => m.toUpperCase())
/** A chance shown while others can still win is never written as a certainty. */
export const open = (v: number, sure: boolean) => (sure ? pct(v) : v > 0.99 ? '>99%' : v < 0.01 ? '<1%' : pct(v))

export function HistoryView() {
  const [year, setYear] = useState(2021), [round, setRound] = useState(22)
  const all = useApi<Seasons>('/history/seasons'), one = useApi<Season>(`/history/seasons/${year}`), race = useApi<Race>(`/history/races/${year}/${round}`)
  if (!all.data) return <State error={all.error} what="Loading 77 seasons" />
  const s = one.data, r = race.data
  const go = (y: number) => { setYear(y); setRound(1) }
  return <><div className="bar"><Pick label="Season" value={year} options={all.data.seasons.map((x) => [x.year, String(x.year)] as [number, string]).reverse()} onChange={(v) => go(+v)} />
    {s && <Pick label="Race" value={round} options={s.races.map((x) => [x.round, `${x.round}. ${words(x.grand_prix_id)}`])} onChange={(v) => setRound(+v)} />}</div>
    <div className="race">
      <div className="stack">
        <Panel title={`Final standings ${year}`} kind="measured" note="Before 1991 only the best results counted, so race points can add up to more than the total.">{!s ? <State error={one.error} what="Loading the season" /> : <div className="scroll" style={{ maxHeight: 340, overflowY: 'auto' }}><table><thead><tr><th>Driver</th><th>Position</th><th>Points</th></tr></thead><tbody>{s.drivers.map((d) => <tr key={d.driver}><td>{d.driver}</td><td>{d.position_text}</td><td>{d.points}</td></tr>)}</tbody></table></div>}</Panel>
        <Panel title="Every champion" kind="measured"><div className="scroll" style={{ maxHeight: 340, overflowY: 'auto' }}><table><thead><tr><th>Season</th><th className="l">Driver</th><th className="l hide">Constructor</th><th>Races</th><th>Different winners</th></tr></thead><tbody>{all.data.seasons.slice().reverse().map((x) => <tr key={x.year} className={'pick' + (x.year === year ? ' on' : '')} onClick={() => go(x.year)}><td><button className="code" onClick={() => go(x.year)}>{x.year}</button></td><td className="l">{x.driver}</td><td className="l hide">{x.constructor ?? 'not awarded'}</td><td>{x.races}</td><td>{x.winners}</td></tr>)}</tbody></table></div></Panel>
      </div>
      <Panel title={r ? r.name : 'Race result'} kind={r?.forecast ? ['measured', 'predicted'] : 'measured'} note={r?.forecast ? `The two chances were computed from what was known on the grid, by models trained on ${r.forecast.trained_on}.` : r ? 'Forecasts start in 2004, after ten seasons of training data.' : undefined}>
        {!r ? <State error={race.error} what="Loading the race" /> : <div className="scroll"><table><thead><tr><th>Finish</th><th className="l">Driver</th><th className="l hide">Team</th><th>Grid</th>{r.forecast && <><th className="l">Chance to win</th><th>Chance to retire</th></>}<th className="l">Ended by</th></tr></thead><tbody>{r.results.map((x, i) => <tr key={x.driver + i} className={x.reason_retired ? 'out' : ''}><td>{x.position_text}</td><td className="l">{x.driver}</td><td className="l hide">{x.constructor}</td><td>{x.grid_position_text ?? '–'}</td>{r.forecast && <><td>{x.win != null && <Prob v={x.win} />}</td><td>{x.retire != null ? pct(x.retire) : '–'}</td></>}<td className="l">{x.reason_retired ?? 'the flag'}</td></tr>)}</tbody></table></div>}</Panel>
    </div>
    {year >= 2004 && s && <TitlePanel key={year} year={year} last={s.races.length} start={Math.min(round, s.races.length)} />}
    <p className="note">Data: F1DB, CC BY 4.0.</p></>
}

function TitlePanel({ year, last, start }: { year: number; last: number; start: number }) {
  const [after, setAfter] = useState(Math.max(1, start - 1))
  const { data, last: old, error } = useApi<Title>(`/history/title/${year}/${after}`)
  const d = data ?? old
  return <Panel title={`Who would win the ${year} title, judged after round ${after}?`} kind={['predicted', 'simulated']} note={d?.note}>
    <label className="field" style={{ maxWidth: 420 }}>After round {after} of {last}<input type="range" min={1} max={last} value={after} onChange={(e) => setAfter(+e.target.value)} /></label>
    {!d ? <State error={error} what="Working out the title chances" /> : <div className="scroll"><table><thead><tr><th>Driver</th><th>Points then</th><th className="l">Points-gap rule</th><th>Simulation</th><th>Simulated final points, 90% range</th></tr></thead><tbody>{d.drivers.slice(0, 6).map((x) => { const sure = d.remaining === 0 || !x.can_win; return <tr key={x.driver}><td>{x.driver}</td><td>{x.points}</td><td>{x.can_win ? <div className="prob"><span><i style={{ width: `${100 * x.chance}%` }} /></span><b style={{ fontWeight: 560 }}>{open(x.chance, sure)}</b></div> : <span className="soft">cannot catch up</span>}</td><td>{x.can_win ? open(x.simulated, sure) : '–'}</td><td>{Math.round(x.low)} to {Math.round(x.high)}</td></tr> })}</tbody></table></div>}
    {d && d.remaining > 0 && <p className="soft">{d.remaining} {d.remaining === 1 ? 'race' : 'races'} left, {d.max_points} points still available.</p>}</Panel>
}

type Vs = { mean: number; low: number; high: number; races_better: number; races: number }
type Block = { winner: Record<string, { nll: number; top1: number; podium: number; vs_baseline: Vs }>; winner_vs_form: Record<string, { vs_baseline: Vs }>; retirement: Record<string, { nll: number; auc: number; vs_baseline: Vs }>; title_vs_leader: Record<string, { brier: number; vs_baseline: Vs }>; title_vs_gap: Record<string, { vs_baseline: Vs }>; title_by_stage: Record<string, Record<string, number>>; races: { year: number; nll: number }[] }
type Report = { test: Block; development: Block; seen: Block; decision: { note: string } }
export const Range = ({ v, d = 3 }: { v: Vs; d?: number }) => <>{signed(v.mean, d)} <span className="soft">({signed(v.low, d)} to {signed(v.high, d)})</span></>
const TITLE: Record<string, string> = { Leader: 'The leader wins', Gap: 'Points-gap rule', Simulation: 'Season simulation' }

export function ForecastsView() {
  const { data, error } = useApi<Report>('/history/forecast-report')
  const [set, setSet] = useState<'test' | 'development' | 'seen'>('test')
  if (!data) return <State error={error} what="Loading the test results" />
  const b = data[set], years = [...new Set(b.races.map((r) => r.year))]
  const stage = Object.entries(b.title_by_stage).map(([m, v], i) => ({ name: TITLE[m], color: COLOURS[i], points: Object.values(v).map((y, k) => [k + 1, y] as [number, number]) }))
  return <><div className="bar"><Pick label="Races scored" value={set} options={[['test', '2014 to 2022, the clean test'], ['development', '2004 to 2013, used to choose settings'], ['seen', '2023 to 2026, already seen by version 5']]} onChange={(v) => setSet(v as 'test')} /></div>
    <Panel title="Who will win, forecast from the grid" kind="predicted" note={`Error is log loss over ${b.races.length} races. Lower is better. Brackets hold 95% intervals from resampling whole races. The blend was chosen on 2004 to 2013 before the clean test was scored.`}><div className="scroll"><table><thead><tr><th>Model</th><th>Error</th><th>Right favourite</th><th>Against grid position alone</th><th>Against grid and form</th><th>Better than the grid in</th></tr></thead><tbody>{Object.entries(b.winner).map(([m, x]) => <tr key={m} className={m === 'Blend' ? 'on' : ''}><td>{m}</td><td>{x.nll.toFixed(3)}</td><td>{pct(x.top1)}</td><td>{m === 'Grid' ? '–' : <Range v={x.vs_baseline} />}</td><td>{m === 'Grid + form' ? '–' : <Range v={b.winner_vs_form[m].vs_baseline} />}</td><td>{m === 'Grid' ? '–' : `${x.vs_baseline.races_better} of ${x.vs_baseline.races}`}</td></tr>)}</tbody></table></div></Panel>
    <div className="cols">
      <Panel title="Who will win the title" kind={['predicted', 'simulated']} note={`${data.decision.note} In 2020, 2021, 2023 and 2026 the calendar changed during the season. These scores use the races planned at each date.`}><Legend series={stage} /><Lines series={stage} x={[1, 3]} height={220} xLabel="Third of the season" format={(v) => v.toFixed(2)} label="Title forecast error by stage of the season" zero /><div className="scroll"><table><thead><tr><th>Method</th><th>Error</th><th>Against the leader rule</th></tr></thead><tbody>{Object.entries(b.title_vs_leader).map(([m, x]) => <tr key={m}><td>{TITLE[m]}</td><td>{x.brier.toFixed(3)}</td><td>{m === 'Leader' ? '–' : <Range v={x.vs_baseline} />}</td></tr>)}</tbody></table></div></Panel>
      <div className="stack"><Panel title="Who will retire" kind="predicted" note="A small but reliable gain. The model separates cars poorly: 0.5 is a coin toss and 1 is perfect."><div className="scroll"><table><thead><tr><th>Model</th><th>Error</th><th>Ranking skill</th><th>Against the average rate</th></tr></thead><tbody>{Object.entries(b.retirement).map(([m, x]) => <tr key={m}><td>{m}</td><td>{x.nll.toFixed(4)}</td><td>{x.auc.toFixed(2)}</td><td>{m === 'Field rate' ? '–' : <Range v={x.vs_baseline} />}</td></tr>)}</tbody></table></div></Panel>
        <Panel title="Error of the blend by season" kind="predicted" note="Seasons with one dominant car are easier to call."><Lines series={[{ name: 'Blend', color: 'var(--predicted)', points: years.map((y) => [y, b.races.filter((r) => r.year === y).reduce((a, r, _, l) => a + r.nll / l.length, 0)]) }]} x={[years[0], years.at(-1)!]} height={190} xLabel="Season" format={(v) => v.toFixed(1)} label="Winner forecast error by season" zero /></Panel></div>
    </div></>
}
