import { useEffect, useMemo, useState, useSyncExternalStore } from 'react'
import type { RaceItem } from './data'
import { laps as many } from './format'
import { contenders, type RaceState } from './laps'
import { age, createLive, type Car, type Freshness, type Now, type Picture } from './livestate'
import { COLOURS, Legend, Lines, Panel, Pick, Prob, Scroll, State, Tyre, lapTime, type Series } from './ui'

const live = createLive({ open: (path) => new WebSocket(location.origin.replace(/^http/, 'ws') + path) as never, later: (f, ms) => setTimeout(f, ms), never: (id) => clearTimeout(id as number), now: () => Date.now() })
const STATE: Record<RaceState, string> = { PRE_RACE: 'Before the start', FORMATION_LAP: 'Formation lap', RACING: 'Racing', SAFETY_CAR: 'Safety car', VIRTUAL_SAFETY_CAR: 'Virtual safety car', RED_FLAG: 'Red flag', SUSPENDED: 'Race stopped', RESTARTING: 'Restarting', FINAL_LAP: 'Last lap', FINISHED: 'Chequered flag', CLASSIFIED: 'Official result' }
const DATA: Record<Freshness, [string, string]> = { fresh: ['Fresh', 'var(--measured)'], late: ['Late', 'var(--alert)'], stale: ['Stale', '#ffb3a8'], stopped: ['Stopped', 'var(--soft)'], none: ['No data yet', 'var(--soft)'] }
const SPEEDS: [string, string][] = [['1', 'Real speed'], ['5', '5 times'], ['20', '20 times'], ['60', '60 times']]

const time = (s: number) => new Date(s * 1000).toISOString().slice(11, 19)
const span = (s: number) => (s < 100 ? `${Math.round(s)} s` : s < 7200 ? `${Math.round(s / 60)} min` : `${Math.round(s / 3600)} h`)
const clockOf = (s: number) => `${s < 0 ? '−' : ''}${Math.floor(Math.abs(s) / 3600)}:${String(Math.floor(Math.abs(s) / 60) % 60).padStart(2, '0')}:${String(Math.floor(Math.abs(s) % 60)).padStart(2, '0')}`

type Status = { sources: Record<'recorded' | 'openf1', { ready: boolean; why: string | null }> }
async function ask(path: string, body?: unknown): Promise<{ data?: Status; error?: string }> {
  try {
    const r = await fetch('/api/v1/raceday' + path, body === undefined ? undefined : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }), d = await r.json()
    return r.ok ? { data: d } : { error: typeof d?.detail === 'string' ? d.detail : 'The request was not valid.' }
  } catch { return { error: 'The Pitwall server does not answer.' } }
}

export function LiveView({ races }: { races?: RaceItem[] }) {
  const now = useSyncExternalStore(live.watch, live.get), p = now.picture
  if (!p) return now.link === 'open' ? <Begin races={races} /> : <State what={now.link === 'lost' ? 'No connection to the Pitwall server. This page tries again' : 'Connecting to the Pitwall server'} />
  return <Follow now={now} p={p} />
}

/** Nothing runs. What can be started, and why the live feed cannot. */
function Begin({ races }: { races?: RaceItem[] }) {
  const list = (races ?? []).filter((r) => r.season >= 2025), last = list.at(-1)
  const [status, setStatus] = useState<{ data?: Status; error?: string }>({}), [error, setError] = useState(''), [busy, setBusy] = useState(false)
  const [season, setSeason] = useState(0), [round, setRound] = useState(0), [speed, setSpeed] = useState('20'), [faults, setFaults] = useState(false)
  useEffect(() => { ask('').then(setStatus) }, [])
  const y = season || last?.season || 0, inYear = list.filter((r) => r.season === y), rd = inYear.some((r) => r.round === round) ? round : inYear[0]?.round, paid = status.data?.sources.openf1
  const start = async (body: unknown) => { setBusy(true); setError(''); const r = await ask('', body); setBusy(false); if (r.error) setError(r.error) }
  return <>
    <Panel title="No race is running"><p>This page follows a race as it happens. Start one of the two sources below. When you close the page, the server goes on.</p>{(error || status.error) && <p role="alert" style={{ color: '#ffb3a8' }}>{error || status.error}</p>}</Panel>
    <div className="cols">
      <Panel title="Live feed" note="This part was tested against an imitation of the service. It has never run against the real one.">
        {!paid ? <State what="Looking for the live feed" /> : paid.ready ? <><p>The file with your OpenF1 account was found. Pitwall connects when a race is on.</p><div><button disabled={busy} onClick={() => start({ source: 'openf1' })}>Connect to OpenF1</button></div></> : <p>{paid.why}</p>}
      </Panel>
      <Panel title="Recording" note="It is not live. The delays of the messages are assumed, because the archive does not say when a value became public.">
        <p>An old race of the private archive, played as a feed would have sent it. Use it to try the page before race day.</p>
        {rd ? <><div className="bar">
          <Pick label="Season" value={y} options={[...new Set(list.map((r) => r.season))].sort((a, b) => b - a).map((s) => [s, String(s)])} onChange={(v) => setSeason(+v)} />
          <Pick label="Race" value={rd} options={inYear.map((r) => [r.round, `${r.round}. ${r.race}`])} onChange={(v) => setRound(+v)} />
          <Pick label="Speed" value={speed} options={SPEEDS} onChange={setSpeed} /></div>
          <label><input type="checkbox" checked={faults} onChange={(e) => setFaults(e.target.checked)} /> With faults: repeated and wrong messages, and three broken connections</label>
          <div><button disabled={busy} onClick={() => start({ source: 'recorded', season: y, round: rd, speed: +speed, faults })}>{busy ? 'Starting…' : 'Play the recording'}</button></div></> : <p>{status.data?.sources.recorded.why ?? 'There is no race of 2025 or later in this copy.'}</p>}
      </Panel>
    </div></>
}

function Follow({ now, p }: { now: Now; p: Picture }) {
  const [, tick] = useState(0), [error, setError] = useState('')
  useEffect(() => { const id = setInterval(() => tick((n) => n + 1), 1000); return () => clearInterval(id) }, [])
  const { race, now: at, source } = p, lap = p.laps.at(-1), f = [...p.laps].reverse().find((l) => l.forecast), ahead = at?.over ? undefined : f, stop = async () => { const r = await ask('/stop', {}); if (r.error) setError(r.error) }
  return <div data-live={p.seq} data-stream={p.stream} style={{ display: 'grid', gap: 18 }}>
    <Head now={now} p={p} stop={stop} error={error} />
    {race && <div className="race">
      <div className="stack">
        <Panel title="Running order now" kind={ahead ? ['measured', 'predicted'] : 'measured'} note={<>{ahead ? `Win, podium and top ten are the forecast after lap ${ahead.lap}. ` : ''}A gap is the time behind the leader. Order, gaps and tyres are the newest values of the feed.{lap?.absent.length ? ` No sign that these cars started: ${lap.absent.join(', ')}.` : ''}</>}>
          {p.board.length ? <Board rows={p.board} f={ahead} /> : <State what="Waiting for the first cars" />}</Panel>
      </div>
      <div className="stack">
        <Panel title="Win probability by lap" kind="predicted" note={race.no_forecast ?? <>{f ? `${f.forecast!.model}. ` : ''}A forecast uses only what had happened {source.delay} seconds after the leader finished the lap. It is made {source.wait} seconds later, so that late messages can arrive, and it is never changed afterwards.{race.form_until && ` The form of the drivers ends with the ${race.form_until}.`}</>}>
          {f ? <Chart p={p} /> : <p className="soft">{race.no_forecast ? 'No forecast.' : 'The first forecast comes after lap 1.'}</p>}</Panel>
        <div className="cols"><Panel title="Race control" kind="measured"><Control p={p} /></Panel>
          <Panel title="Weather" kind="measured">{p.weather ? <div className="facts"><div><b>{p.weather.air_temperature ?? '–'}°</b><span>air</span></div><div><b>{p.weather.track_temperature ?? '–'}°</b><span>track</span></div><div><b>{p.weather.rainfall == null ? '–' : p.weather.rainfall > 0 ? 'yes' : 'no'}</b><span>rain</span></div></div> : <p className="soft">No weather yet.</p>}</Panel></div>
        {at?.over && <p className="note">The race is over. This is the order on the road. The official result can differ, because penalties come later.</p>}
      </div>
    </div>}
  </div>
}

/** What is on show, how old it is, and whether it can be trusted right now. */
function Head({ now, p, stop, error }: { now: Now; p: Picture; stop: () => void; error: string }) {
  const { race, now: at, source, feed } = p, b = now.beat, gone = now.link === 'lost', old = age(b, now.heard, Date.now(), source.speed)
  const [word, hue] = gone ? ['No connection', '#ffb3a8'] : DATA[b?.data ?? 'none'], left = at?.distance ? at.distance - at.lap : null, on = !!race && !gone && feed.state === 'connected'
  return <section className="panel" aria-label="State of the race">
    <div className="head"><h2><span style={{ background: source.recording ? 'var(--alert)' : on ? 'var(--ink)' : 'var(--line)', color: source.recording || on ? 'var(--ground)' : 'var(--ink)', padding: '2px 8px', borderRadius: 4, marginRight: 10 }}>{source.recording ? 'Recording, not live' : on ? 'Live' : 'Live feed, not connected'}</span>{race ? `${race.race}${race.race.includes(String(race.season)) ? '' : ` ${race.season}`}` : source.label}</h2><button onClick={stop}>Stop</button></div>
    {error && <p role="alert" style={{ color: '#ffb3a8' }}>{error}</p>}
    {race && at && <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px 26px', alignItems: 'baseline' }}>
      <div className="lapno">{at.lap ? at.lap : 'Grid'} <small>{at.lap ? (at.distance ? `of ${at.distance}` : 'laps done, distance not known') : at.distance ? many(at.distance) : ''}</small></div>
      <p role="status" data-state={at.state} style={{ fontSize: '1.15rem', fontWeight: 600, color: /SAFETY|RED|SUSP/.test(at.state) ? 'var(--alert)' : undefined }}>{STATE[at.state]}{left && left > 0 && at.lap ? <span className="soft" style={{ fontWeight: 400 }}>, {many(left)} to go</span> : ''}</p></div>}
    <div className="facts" data-data={gone ? 'lost' : b?.data ?? 'none'}>
      <div><b style={{ color: hue }}>{word}</b><span>state of the data</span></div>
      <div><b>{old == null ? '–' : span(old)}</b><span>age of the newest value{source.recording && source.speed > 1 ? ', in race time' : ''}</span></div>
      <div><b>{b?.newest ? time(b.newest) : '–'}</b><span>its time, UTC{b?.newest && race?.lights ? `, ${clockOf(b.newest - race.lights)} after lights out` : ''}</span></div>
      <div><b>{source.recording ? `${source.speed}×` : 'OpenF1'}</b><span>{source.recording ? 'recording from the private archive' : 'source'}</span></div>
    </div>
    <div role="status">{gone ? <p style={{ color: '#ffb3a8' }}>The page has lost the Pitwall server. What you see is old. The page tries again and then gets everything it missed.</p> : feed.why && <p style={{ color: feed.state === 'lost' || feed.state === 'refused' ? '#ffb3a8' : 'var(--soft)' }}>{feed.why}{feed.state === 'lost' ? ' No forecast is made until the missing messages are here.' : ''}</p>}
      {!gone && b?.data === 'stale' && feed.state === 'connected' && <p style={{ color: '#ffb3a8' }}>The feed is connected, but it has sent nothing new for more than a minute.</p>}</div>
  </section>
}

const gap = (c: Car, first: boolean) => (c.now === 'absent' ? 'not started' : c.now === 'out' ? 'out' : first ? 'leader' : c.gap == null ? '–' : typeof c.gap === 'number' ? `+${c.gap.toFixed(1)}` : c.gap.toLowerCase())

const own = { color: 'var(--predicted)' } // the columns that are not measured
function Board({ rows, f }: { rows: Car[]; f?: Picture['laps'][number] }) {
  return <Scroll><table data-board><thead><tr><th>Driver</th><th>Gap</th><th>Tyre</th>{f && <th className="l" style={own}>Win</th>}<th>Stops</th><th>Last lap</th>{f && <><th style={own}>Podium</th><th style={own}>Top ten</th></>}</tr></thead><tbody>
    {rows.map((c, k) => { const i = f ? f.codes.indexOf(c.code) : -1, on = c.now === 'running' && i >= 0 && !!f && f.running[i], chance = (v?: number[]) => (on && v ? `${v[i] > 0 && v[i] < 0.01 ? '<1' : Math.round(100 * v[i])}%` : '')
      return <tr key={c.code} className={c.now === 'running' ? '' : 'out'}><td title={`${c.driver}, ${c.team}`}><span className="soft rank">{c.now === 'running' ? c.place ?? '–' : ''}</span> <span className="chip" style={{ background: c.colour ? '#' + c.colour : 'var(--line)' }} /><b>{c.code}</b></td>
        <td>{gap(c, k === 0)}</td><td>{c.tyre && c.now === 'running' ? <><Tyre c={c.tyre} /> {c.age}</> : ''}</td>{f && <td>{on && <Prob v={f.forecast!.win[i]} />}</td>}<td>{c.now === 'absent' ? '' : c.stops}</td><td>{c.last && c.now === 'running' ? lapTime(c.last) : ''}</td>{f && <><td>{chance(f.forecast!.podium)}</td><td>{chance(f.forecast!.points)}</td></>}</tr> })}
  </tbody></table></Scroll>
}

function Chart({ p }: { p: Picture }) {
  const done = p.laps.filter((l) => l.forecast), total = Math.max(p.now?.distance ?? 0, done.at(-1)?.lap ?? 1)
  const series = useMemo<Series[]>(() => {
    const codes = done.at(-1)!.codes, win = done.map((l) => codes.map((c) => l.forecast!.win[l.codes.indexOf(c)] ?? 0))
    return contenders(win, win.length).flatMap((i, k) => (i == null ? [] : [{ name: codes[i], color: COLOURS[k], points: done.map((l, t) => [l.lap, win[t][i]] as [number, number]) }]))
  }, [done.length, p.stream])
  return <><Legend series={series} /><Lines series={series} x={[1, Math.max(2, total)]} y={[0, 1]} height={280} xLabel="Lap of the leader" format={(v) => `${Math.round(v * 100)}%`} label="Win probability by lap of the main contenders" ends /></>
}

const Control = ({ p }: { p: Picture }) => {
  const rows = p.control.slice(-60).reverse()
  return rows.length ? <div className="log" tabIndex={0} data-scroll role="region" aria-label="Messages of race control, newest first" style={{ maxHeight: 320 }}>{rows.map((m, k) => <div key={m.date + m.message + k} style={{ gridTemplateColumns: '8ch 1fr' }}><span className="soft">{m.at == null ? m.date.slice(11, 19) : clockOf(m.at)}</span><span>{m.message}</span></div>)}</div> : <p className="soft">No messages yet.</p>
}
