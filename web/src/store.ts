import { useSyncExternalStore } from 'react'
import { createNet } from './net'
import { createPlayer, type Sel } from './player'

/** The two things all pages share: the connection to the server and the clock of the Race area. */
export const net = createNet({ fetch: (url, init) => fetch(url, init), later: (f, ms) => setTimeout(f, ms), never: (id) => clearTimeout(id as number) })

/** #page/season/round/lap/driver. A reload or a shared link opens the same picture. */
export function address(): { page: string; sel: Sel } {
  const [page, season, round, lap, code] = location.hash.slice(1).split('/')
  return { page, sel: { season: +season || 2026, round: +round || 7, lap: lap && Number.isInteger(+lap) && +lap >= 0 ? +lap : 20, code: code || '' } }
}

export const clock = createPlayer(address().sel, { now: () => performance.now(), frame: (f) => requestAnimationFrame(f), cancel: (id) => cancelAnimationFrame(id), awake: () => document.visibilityState === 'visible' })
document.addEventListener('visibilitychange', clock.wake)
export const useClock = () => useSyncExternalStore(clock.watch, clock.get)
export const useConnection = () => useSyncExternalStore((f) => net.watch('', f), net.up)
