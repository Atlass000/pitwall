import { useEffect, useRef, useState } from 'react'
import { signed } from './format'
import { STAGES, ago, chance, countdown, daysTo, doubts, freshness, gathered, link, missing, moves, origin, person, phase, points, reasons, shifts, shiftText, stages, sums, track, use, utc, when, words, type Aim, type Answer, type Fact, type Forecast, type Lock, type Measure, type Planned, type Race, type Score, type Source, type Weather } from './nextrace'
import { COLOURS, Lines, Panel, Scroll, State, useApi, venue } from './ui'

const ZONE = Intl.DateTimeFormat().resolvedOptions().timeZone
const same = (a: { season: number; round: number }, b: { season: number; round: number } | null) => a.season === b?.season && a.round === b.round

function useNow(every: number) {
  const [now, set] = useState(() => Date.now())
  useEffect(() => { set(Date.now()); const id = setInterval(() => set(Date.now()), every); return () => clearInterval(id) }, [every])
  return now
}
/** A link only for https. The name of the source is text from outside, like every title on this page. */
const Out = ({ name, url }: { name: string; url: string | null | undefined }) => { const to = link(url); return to ? <a href={to} target="_blank" rel="noopener noreferrer">{name}<span className="quiet"> (opens a new tab)</span></a> : <>{name}</> }
const Time = ({ t }: { t: string | null | undefined }) => (utc(t) ? <time dateTime={t!} title={utc(t)!.day ? undefined : `${when(t, 'UTC')} UTC`}>{when(t)}</time> : <>not known</>)

/** `picked` stands in the address, so a link opens the same race. Without it the server says which race is next. */
export function NextView({ picked, pick }: { picked: Aim; pick: (r: Aim) => void }) {
  const top = useRef<HTMLDivElement>(null)
  const { data, last, error, again } = useApi<Answer>(picked ? `/next/${picked.season}/${picked.round}` : '/next')
  const calendar = (data ?? last)?.calendar ?? [], shown = picked ?? data?.race ?? null
  const choose = (r: Aim) => { pick(r); top.current?.focus({ preventScroll: true }); scrollTo(0, 0) }
  return <>
    <div className="bar" ref={top} tabIndex={-1} role="group" aria-label="Which race">
      {calendar.length > 0 && <label className="field">Race<select aria-label="Race" value={shown ? `${shown.season}/${shown.round}` : ''} onChange={(e) => { const [season, round] = e.target.value.split('/').map(Number); choose({ season, round }) }}>
        {!calendar.some((c) => same(c, shown)) && <option value={shown ? `${shown.season}/${shown.round}` : ''}>{shown ? `${shown.season}, round ${shown.round}` : 'Choose a race'}</option>}
        {calendar.map((c) => <option key={`${c.season}/${c.round}`} value={`${c.season}/${c.round}`}>{c.season}, {c.round}. {c.name}</option>)}</select></label>}
      {picked && <button onClick={() => choose(null)}>Back to the next race</button>}</div>
    {data ? data.race ? <Page key={`${data.race.season}/${data.race.round}`} a={data} race={data.race} /> : <Panel title="No race ahead"><p>Every race in the stored calendar has started. The next season appears here once its calendar is stored.</p></Panel> : <State error={error} what="Loading the next race" again={again} />}
    <Record />
    {calendar.length > 0 && <Calendar list={calendar} shown={shown} choose={choose} />}
  </>
}

function Page({ a, race }: { a: Answer; race: Race }) {
  const now = useNow(20_000), at = phase(race, now), f = a.forecast?.drivers.length ? a.forecast : null, gaps = missing(a, at === 'over'), { read, old } = freshness(a.sources, race, now)
  const begun = at === 'over' || at === 'running', ready = gathered(a), stale = old && ready && !begun
  return <>
    <Header race={race} at={at} now={now} f={f} read={read} stale={stale} />
    {begun && f && <p className="warn"><b>This race {at === 'over' ? 'is over' : 'has started'}.</b> {origin(f)}{at === 'over' && ' The result stands on the History page once the archive has it.'}</p>}
    <Stages reached={a.forecast?.stage ?? null} sessions={race.sessions} over={begun} locked={!!f?.from_lock} />
    {f ? <Table f={f} /> : <Panel title="No forecast for this race yet"><p>{ready ? 'The data were read, but no forecast has been made from them. The reasons that are known stand under What is missing.' : at === 'over' ? 'Nothing was gathered before this race, so there is nothing to show. A forecast made now would know the result.' : 'Nothing has been gathered for this race yet. The first forecast appears after the first reading of the sources.'}</p></Panel>}
    {f && <News f={f} />}
    <div className="cols loose"><Facts list={a.facts} f={f} gathered={ready} />
      <div className="stack"><WeatherPanel w={a.weather} now={now} over={at === 'over'} />
        <Panel title="What is missing">{gaps.length ? <ul className="plain">{gaps.map((m) => <li key={m}>{m}</li>)}</ul> : <p>Nothing that this forecast looks for is missing.</p>}</Panel>
        <Sources list={a.sources} now={now} /></div></div>
    <Locks list={a.locks} />
    <Winners list={a.circuit_history} circuit={race.circuit ?? venue(race.circuit_id)} />
    {a.note && <p className="note">{a.note}</p>}
  </>
}

/** Only this part runs every second, and only in the last hour. */
function Countdown({ start }: { start: { ms: number; day: boolean } }) {
  const [quick, set] = useState(false), now = useNow(quick ? 1000 : 10_000), left = start.ms - now
  useEffect(() => set(left < 3_660_000 && left > 0), [left])
  const d = daysTo(start.ms, now)
  return <b role="timer">{start.day ? (d === 0 ? 'today' : `${d} day${d === 1 ? '' : 's'}`) : left > 0 ? countdown(left) : 'now'}</b>
}

const SESSION: Record<string, string> = { fp1: 'Practice 1', fp2: 'Practice 2', fp3: 'Practice 3', sprint_qualifying: 'Sprint qualifying', sprint: 'Sprint', qualifying: 'Qualifying', race: 'Race' }
const HELD = { done: 'finished', waiting: 'to come', cancelled: 'cancelled', unknown: 'not known' }
function Header({ race, at, now, f, read, stale }: { race: Race; at: ReturnType<typeof phase>; now: number; f: Forecast | null; read: string | null; stale: boolean }) {
  const start = utc(race.race_utc)
  return <section className="panel next-head"><div className="head"><h2>{race.name} {race.season}</h2><span className="tags">{race.sprint && <span className="badge">Sprint weekend</span>}<span className="soft">Round {race.round}, {race.circuit ?? venue(race.circuit_id)}</span></span></div>
    <div className="facts">
      {at === 'before' && start && <div><Countdown start={start} /><span>until {start.day ? 'race day' : 'the start'}</span></div>}
      {at === 'running' && <div><b>Under way</b><span>started {ago(race.race_utc, now)}</span></div>}
      {at === 'over' && <div><b>Over</b><span>this race has been run</span></div>}
      <div><b>{start ? <time dateTime={race.race_utc!}>{when(race.race_utc)}</time> : 'No date yet'}</b><span>{!start ? 'the start time is not published' : start.day ? 'the day at the circuit, no start time yet' : `your time, ${ZONE}`}</span></div>
      {start && !start.day && <div><b>{when(race.race_utc, 'UTC').split(', ').at(-1)} UTC</b><span>{when(race.race_utc, 'UTC').split(', ').slice(0, 2).join(', ')}</span></div>}
      {f && <div><b><Time t={f.known_until_utc} /></b><span>the forecast knows what was public then</span></div>}</div>
    {stale && <p className="warn"><b>These data are old.</b> The sources were last read {ago(read, now)}. Newer news may be missing. <button onClick={() => location.reload()}>Load again</button></p>}
    {race.sessions.length > 0 && <Scroll><table aria-label="Sessions of the weekend"><thead><tr><th>Session</th><th className="l">Start, your time</th><th className="l">State</th></tr></thead><tbody>{race.sessions.map((s) => <tr key={s.name}><td>{SESSION[s.name] ?? words(s.name)}</td><td className="l"><Time t={s.start_utc} /></td><td className="l">{HELD[s.state] ?? 'not known'}</td></tr>)}</tbody></table></Scroll>}
  </section>
}

function Stages({ reached, sessions, over, locked }: { reached: Forecast['stage'] | null; sessions: Race['sessions']; over: boolean; locked: boolean }) {
  const say = { passed: 'passed', now: over ? (locked ? 'the locked forecast' : 'what this forecast knows') : 'the forecast is here', next: over ? 'not reached' : 'next', later: over ? 'not reached' : 'later' }
  return <section className="panel"><div className="head"><h2>How far the forecast is</h2></div>
    <ol className="stages">{stages(reached, sessions).map((s) => <li key={s.id} className={s.state} aria-current={s.state === 'now' ? 'step' : undefined}>
      <h3>{s.name}</h3><span className="soft">{say[s.state]}{!over && (s.state === 'next' || s.state === 'later') && s.opens?.start_utc && <>, {s.id === 'on_the_grid' ? 'before the race, which starts' : `after ${SESSION[s.opens.name] ?? words(s.opens.name)}, which starts`} <Time t={s.opens.start_utc} /></>}</span>
      <p>{over && (s.state === 'next' || s.state === 'later') ? 'Would have added: ' : s.state === 'next' ? 'Will add: ' : s.state === 'later' ? 'Later adds: ' : 'Added: '}{s.adds.replace(/^\w/, (m) => m.toLowerCase())}</p></li>)}</ol></section>
}

function Table({ f }: { f: Forecast }) {
  const all = sums(f.drivers), best = f.drivers[0], known = f.drivers.some((d) => d.grid?.known), rest = 1 - best.win
  return <Panel title="Who is likely to win" kind={known ? ['predicted', 'measured'] : 'predicted'} note={<>Made <Time t={f.made_utc} /> by {f.model}, version {f.version}. The range of the grid holds the likely starting places. News is the largest change caused by news, in percentage points.{known && ' A grid place marked as set is measured. Everything else is predicted.'}</>}>
    <p><b>{best.name}</b> has the best chance, {chance(best.win)}. The chance that somebody else wins is {chance(rest)}.</p>
    {doubts(f).map((m) => <p key={m} className="warn">{m}</p>)}
    <Scroll><table className="stick" aria-label="Forecast for every driver"><thead><tr><th>Driver</th><th className="l hide">Team</th><th className="l">Win</th><th>Podium</th><th>Points</th><th>Retire</th><th>Expected grid</th><th>News</th></tr></thead><tbody>
      {f.drivers.map((d) => { const s = shifts(d)[0]; return <tr key={d.driver_id}><td title={d.name}><span className="hide">{d.name}</span><span className="only">{d.code}</span></td><td className="l hide">{d.team}</td><td>{Number.isFinite(d.win) ? <div className="prob"><span><i style={{ width: `${100 * d.win}%` }} /></span><b style={{ fontWeight: 560 }}>{chance(d.win)}</b></div> : '–'}</td><td>{chance(d.podium)}</td><td>{chance(d.points)}</td><td>{chance(d.retire)}</td><td>{!d.grid ? '–' : d.grid.known ? <>{d.grid.middle} <span className="soft">set</span></> : <>{Math.round(d.grid.middle)} <span className="soft">({d.grid.low} to {d.grid.high})</span></>}</td><td>{s ? shiftText(s) : <span className="soft">–</span>}</td></tr> })}</tbody></table></Scroll>
    {all.right ? <p className="soft">Over all drivers the chances add up to {all.win.toFixed(2)} winners, {all.podium.toFixed(2)} podium places and {all.points.toFixed(1)} places in the points.</p>
      : <p className="warn"><b>These chances do not add up.</b> They give {all.win.toFixed(2)} winners, {all.podium.toFixed(2)} podium places and {all.points.toFixed(1)} places in the points. Treat this forecast as faulty.</p>}</Panel>
}

function News({ f }: { f: Forecast }) {
  const rows = f.drivers.map((d) => ({ d, s: shifts(d) })).filter((r) => r.s.length).sort((a, b) => Math.abs(b.s[0].by) - Math.abs(a.s[0].by))
  const cell = (r: (typeof rows)[number], part: 'win' | 'podium' | 'points') => { const s = r.s.find((x) => x.part === part); return s ? <>{chance(s.from)} to {chance(s.to)} <span className="soft">({points(s.by)})</span></> : <span className="soft">no change</span> }
  return <Panel title="What the news changed" kind="predicted" note={rows.length ? 'The same model was asked twice, once with the news and once without. Changes under half a percentage point are left out.' : undefined}>
    {!rows.length ? <p>{f.used.length ? 'News was used, but it moved no chance by half a percentage point.' : 'No news changed this forecast.'}</p>
      : <Scroll><table className="stick" aria-label="Chances without and with the news"><thead><tr><th>Driver</th><th>Win</th><th>Podium</th><th>Points</th><th className="l">Why</th></tr></thead><tbody>{rows.map((r) => <tr key={r.d.driver_id}><td title={r.d.name}><span className="hide">{r.d.name}</span><span className="only">{r.d.code}</span></td><td>{cell(r, 'win')}</td><td>{cell(r, 'podium')}</td><td>{cell(r, 'points')}</td><td className="l wrap">{reasons(f, r.d.driver_id).join(' ')}</td></tr>)}</tbody></table></Scroll>}</Panel>
}

const KIND: Record<string, string> = { grid_penalty: 'Grid penalty', pit_lane_start: 'Start from the pit lane', substitution: 'Driver change', not_racing: 'Not racing', power_unit: 'Power unit', upgrade: 'New parts', other: 'Other news' }
function Facts({ list, f, gathered }: { list: Fact[]; f: Forecast | null; gathered: boolean }) {
  const rows = [...list].sort((a, b) => (utc(b.published_utc)?.ms ?? 0) - (utc(a.published_utc)?.ms ?? 0)), name = (x: Fact) => (x.driver_id ? (f?.drivers.find((d) => d.driver_id === x.driver_id)?.name ?? person(x.driver_id)) : x.constructor_id ? person(x.constructor_id) : null)
  return <Panel title="News and official papers" note={rows.length ? 'Headlines are the words of their sources. Pitwall stores no article text.' : undefined}>
    {!rows.length ? <p>{gathered ? 'No news about this race was found in the sources.' : 'No source has been read for this race yet.'}</p>
      : <ul className="news">{rows.map((x) => { const u = use(x, f); return <li key={x.id}><h3>{x.title}</h3>
        <p className="soft">{x.source ? <Out name={x.source.name} url={x.source.url} /> : 'Source not named'}, {utc(x.published_utc) ? <>published <Time t={x.published_utc} /></> : 'time of publication not known'}</p>
        <p><span className={'badge ' + (x.status === 'official' ? 'sure' : '')}>{x.status === 'official' ? 'Official' : 'Reported'}</span> {KIND[x.kind] ?? words(x.kind)}{name(x) && `: ${name(x)}`}{x.places != null && `, ${x.places} place${x.places === 1 ? '' : 's'}`}</p>
        <p className={u.used ? '' : 'soft'}>{u.text}</p></li> })}</ul>}</Panel>
}

function WeatherPanel({ w, now, over }: { w: Weather | null; now: number; over: boolean }) {
  const r = w?.race, cell = (v: number | null | undefined, show: (v: number) => string, label: string) => v != null && <div><b>{show(v)}</b><span>{label}</span></div>
  return <Panel title="Weather at race time" kind={r ? 'predicted' : undefined} note={w && r ? <>This is a forecast of the weather service, not of Pitwall. It was read {ago(w.read_utc, now)}. {/open-meteo/i.test(w.source) ? <Out name={w.source} url="https://open-meteo.com/" /> : w.source}</> : undefined}>
    {!r ? <p>{over ? 'No weather forecast was stored before this race.' : 'No weather forecast for the race yet. Weather services look only some days ahead.'}</p> : <div className="facts">{cell(r.rain_chance, chance, 'chance of rain')}{cell(r.rain_mm, (v) => `${v.toFixed(1)} mm`, 'rain expected')}{cell(r.air_c, (v) => `${Math.round(v)} °C`, 'air')}{cell(r.wind_ms, (v) => `${Math.round(3.6 * v)} km/h`, 'wind')}</div>}</Panel>
}

const READ = { ok: 'read', failed: 'failed', refused: 'refused' }
const Sources = ({ list, now }: { list: Source[]; now: number }) => <Panel title="Sources" note={list.some((s) => s.state !== 'ok') ? 'Refused means that the provider said no. Pitwall does not try to get around that.' : undefined}>
  {!list.length ? <p>No source has been read for this race yet.</p> : <ul className="news">{list.map((s, k) => <li key={s.name + k}><p><span className={'badge ' + (s.state === 'ok' ? 'sure' : 'broken')}>{READ[s.state] ?? 'not known'}</span> <Out name={s.name} url={s.url} /> <span className="soft">{ago(s.read_utc, now)}</span></p>{s.note && <p className="soft">{s.note}</p>}</li>)}</ul>}</Panel>

function Locks({ list }: { list: Lock[] }) {
  const m = moves(list), name = (id: string) => STAGES.find((s) => s.id === id)?.name ?? words(id)
  return <Panel title="Locked forecasts" kind={m.seqs.length ? 'predicted' : undefined} note="A lock is a forecast stored before the start. It is never changed. Each lock holds the checksum of the one before it, so a changed line would show, but a file that was rewritten as a whole, or that lost its last lines, would not. Only locks are scored.">
    {!list.length ? <p>No forecast has been locked for this race.</p> : <>
      {m.seqs.length > 1 ? <><h3>Chance to win, from lock to lock</h3><Lines series={m.lines.map((l, k) => ({ name: l.code, color: COLOURS[k], points: l.points }))} x={[m.seqs[0], m.seqs.at(-1)!]} height={230} xLabel="Lock" format={chance0} xFormat={(v) => (Number.isInteger(v) ? String(v) : '')} label="Chance to win from lock to lock" zero ends /></>
        : <p className="soft">{m.seqs.length ? 'There is one lock so far. From the second on, a chart shows how the chances moved.' : 'The server sent no chances with these locks, so their movement cannot be drawn.'}</p>}
      <Scroll><table aria-label="Locks"><thead><tr><th>Lock</th><th className="l">Stage</th><th className="l">Made, your time</th><th className="l">Checksum</th></tr></thead><tbody>{[...list].sort((a, b) => b.seq - a.seq).map((l) => <tr key={l.seq}><td>{l.seq}</td><td className="l">{name(l.stage)}</td><td className="l"><Time t={l.made_utc} /></td><td className="l"><code title={l.sha256}>{l.sha256.slice(0, 12)}</code></td></tr>)}</tbody></table></Scroll></>}</Panel>
}
const chance0 = (v: number) => (v === 0 ? '0%' : chance(v))

const Winners = ({ list, circuit }: { list: Answer['circuit_history']; circuit: string }) => <Panel title={`Earlier winners, ${circuit}`} kind={list.length ? 'measured' : undefined} note={list.length ? 'Data: F1DB, CC BY 4.0.' : undefined}>
  {!list.length ? <p>The archive holds no earlier race at this circuit.</p> : <Scroll style={{ maxHeight: 340, overflowY: 'auto' }}><table aria-label="Earlier winners at this circuit"><thead><tr><th>Season</th><th className="l">Winner</th><th className="l">Pole position</th></tr></thead><tbody>{[...list].sort((a, b) => b.year - a.year).map((h, k) => <tr key={k}><td>{h.year}</td><td className="l">{person(h.winner)}</td><td className="l">{person(h.pole)}</td></tr>)}</tbody></table></Scroll>}</Panel>

const MEASURES: [Measure, string, (v: number) => string][] = [['top1', 'Favourite won', chance0], ['nll', 'Error, winner', (v) => v.toFixed(2)], ['podium', 'Error, podium', (v) => v.toFixed(3)], ['points', 'Error, points', (v) => v.toFixed(3)], ['grid_inside', 'Grid place in its range', chance0]]
function Scores({ rows, label }: { rows: Score[]; label: string }) {
  const has = MEASURES.filter(([m]) => rows.some((r) => r.values[m])), against = rows.find((r) => r.against)?.against
  return <Scroll><table className="stick" aria-label={label}><thead><tr><th>Stage</th><th>Races</th>{has.map(([m, name]) => <th key={m}>{name}</th>)}{against && <th>Winner error against the simple rule</th>}</tr></thead><tbody>{rows.map((r) => <tr key={r.stage}><td>{STAGES.find((s) => s.id === r.stage)!.name}</td><td>{r.races ?? '–'}</td>{has.map(([m, , show]) => { const v = r.values[m]; return <td key={m}>{!v ? '–' : <>{show(v.value)}{v.low != null && v.high != null && <span className="soft"> ({show(v.low)} to {show(v.high)})</span>}</>}</td> })}{against && <td>{!r.against ? '–' : <>{r.against.name}: {signed(r.against.mean)} <span className="soft">({signed(r.against.low)} to {signed(r.against.high)})</span></>}</td>}</tr>)}</tbody></table></Scroll>
}
/** How good such forecasts were. Data: /api/v1/next/report */
function Record() {
  const { data, error, again } = useApi<unknown>('/next/report')
  const t = data === undefined ? null : track(data)
  return <Panel title="How good such forecasts have been" kind={t?.study.length ? 'predicted' : undefined} note={t?.study.length ? <>Brackets hold 95% intervals. The winner error is a log loss, the other two are Brier scores. Lower is better, and below zero in the last column means better than the comparison. <b>The seasons 2014 to 2026 were used before to build and compare models, so this is development work and not a clean test.</b> The next clean test is the 2027 season.</> : undefined}>
    {!t ? <State error={error} what="Loading the track record" again={again} /> : <>
      {t.study.length ? <>{t.period && <h3>{t.period}, the seasons that decided whether the model is used</h3>}<Scores rows={t.study} label={`Scores by stage${t.period ? `, ${t.period}` : ''}`} />
        {t.later.length > 0 && <><h3>{t.laterPeriod ?? 'Later seasons'}, scored with the same settings</h3><Scores rows={t.later} label={`Scores by stage, ${t.laterPeriod ?? 'later seasons'}`} /></>}</> : <p>No scores by stage are stored yet, so nobody can say how good these forecasts are.</p>}
      <h3>Locked forecasts after their races</h3>
      {t.locks.length ? <Scores rows={t.locks} label="Scores of the locked forecasts by stage" /> : <p className="soft">No race with a locked forecast has been scored yet.</p>}
      {t.note && <p className="note">{t.note}</p>}</>}</Panel>
}

const Calendar = ({ list, shown, choose }: { list: Planned[]; shown: { season: number; round: number } | null; choose: (r: Planned) => void }) => <Panel title="Calendar" note="Choose a race to see what is known about it.">
  <Scroll style={{ maxHeight: 420, overflowY: 'auto' }}><table aria-label="Calendar"><thead><tr><th>Race</th><th className="l">Start, your time</th><th className="l">Weekend</th><th className="l">Data gathered</th></tr></thead><tbody>{list.map((c) => <tr key={`${c.season}/${c.round}`} className={'pick' + (same(c, shown) ? ' on' : '')} onClick={() => choose(c)}><td><button className="code" aria-current={same(c, shown) ? 'true' : undefined}>{c.season}, {c.round}. {c.name}</button></td><td className="l">{utc(c.race_utc) ? when(c.race_utc) : 'no date yet'}</td><td className="l">{c.sprint ? 'with a sprint' : 'normal'}</td><td className="l">{c.has_state ? 'yes' : 'not yet'}</td></tr>)}</tbody></table></Scroll></Panel>
