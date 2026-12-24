import { ArrowDown, ArrowUp, Captions, ChevronDown, ChevronRight, FolderPlus, ListPlus } from 'lucide-react'
import { Fragment, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, bytes, duration, type Library, plural, syncSubtitles } from '../api'
import MediaTable from '../components/MediaTable'
import { Hint } from '../components/Status'
import { useQueueVideos } from '../components/QueueVideos'
import { Button, Empty, ErrorNote, Page } from '../components/ui'
import { usePoll } from '../components/hooks'

type Series = {
  series: string; seasons: number; episodes: number; size_bytes: number; est_savings_bytes: number
  est_seconds: number | null; to_convert: number; measured: number
}

const long = (sec: number) => sec >= 48 * 3600 ? `${Math.floor(sec / 86400)}d ${Math.round((sec % 86400) / 3600)}h` : duration(sec)
const pct = (s: Series) => s.size_bytes ? 100 * Math.max(0, s.est_savings_bytes) / s.size_bytes : 0
// Each column sorts the series; a series' seasons and episodes stay inside it.
const SORTS: { key: string; label: string; of: (s: Series) => number | string; right?: boolean }[] = [
  { key: 'series', label: 'Series', of: s => s.series.toLowerCase() },
  { key: 'seasons', label: 'Seasons', of: s => s.seasons, right: true },
  { key: 'episodes', label: 'Episodes', of: s => s.episodes, right: true },
  { key: 'size', label: 'Total size', of: s => s.size_bytes, right: true },
  { key: 'savings', label: 'Est. savings', of: s => Math.max(0, s.est_savings_bytes), right: true },
  { key: 'percent', label: 'Savings %', of: pct, right: true },
  { key: 'time', label: 'Convert time', of: s => s.est_seconds ?? -1, right: true },
]
const SORT_KEY = 'tv.sort'
function savedSort(): { key: string; order: 'asc' | 'desc' } {
  try {
    const v = JSON.parse(localStorage.getItem(SORT_KEY) ?? '')
    if (SORTS.some(c => c.key === v.key) && (v.order === 'asc' || v.order === 'desc')) return v
  } catch { /* default below */ }
  return { key: 'size', order: 'desc' }
}

const EP_COLS = [
  {
    key: 'ep', label: 'Episode', sort: 'episode',
    render: (m: { season: number | null; episode: number | null; title: string | null; duration_s: number | null; bitrate: number | null }) => (
      <div className="min-w-0">
        <div className="font-medium">S{String(m.season ?? 0).padStart(2, '0')}E{String(m.episode ?? 0).padStart(2, '0')} <span className="text-muted font-normal">{m.title}</span></div>
        <div className="text-xs text-muted">{duration(m.duration_s)}{m.bitrate ? ` · ${(m.bitrate / 1e6).toFixed(1)} Mb/s` : ''}</div>
      </div>
    ),
  },
]

export default function TvShows() {
  const { data, error, refresh } = usePoll(() => api.get<Series[]>('/api/tv/series'), 10000)
  const { data: libs } = usePoll(() => api.get<Library[]>('/api/libraries'), 10000)
  const go = useNavigate()
  const [open, setOpen] = useState<string | null>(null)
  const [sort, setSort] = useState(savedSort)
  const sortBy = (key: string) => {
    const next = { key, order: (sort.key === key ? (sort.order === 'asc' ? 'desc' : 'asc') : key === 'series' ? 'asc' : 'desc') as 'asc' | 'desc' }
    setSort(next)
    try { localStorage.setItem(SORT_KEY, JSON.stringify(next)) } catch { /* this visit only */ }
  }
  const col = SORTS.find(c => c.key === sort.key) ?? SORTS[3]
  const rows = [...(data ?? [])].sort((a, b) => {
    const x = col.of(a), y = col.of(b)
    const d = typeof x === 'string' ? x.localeCompare(String(y)) : x - (y as number)
    return (sort.order === 'asc' ? d : -d) || a.series.localeCompare(b.series)
  })
  const { start, msg, setMsg, notice } = useQueueVideos(refresh)
  const syncSeries = (series: string) => syncSubtitles({ series }).then(m => setMsg(`${series}: ${m}`)).catch(e => setMsg(String(e.message)))
  return (
    <Page title="TV Shows" actions={msg && <span className="text-sm text-muted">{msg}</span>}>
      <ErrorNote error={error} />
      {notice}
      {!data?.length ? <Empty>{!data || !libs ? 'Loading…' : libs.some(l => l.kind === 'tv') ? 'No episodes found yet. The Libraries page shows whether the scan is still running.' : <>
        <p className="mb-4">No TV library scanned yet.</p>
        <Button kind="primary" onClick={() => go('/libraries', { state: { add: 'tv' } })}><FolderPlus size={14} /> Add TV shows</Button></>}</Empty> : (
        <div className="rounded-lg border border-line overflow-hidden">
          <table className="w-full text-sm">
            <thead className="bg-panel text-muted text-xs uppercase"><tr>
              {SORTS.map(c => <th key={c.key} aria-sort={sort.key === c.key ? (sort.order === 'asc' ? 'ascending' : 'descending') : undefined}
                className={`px-3 py-2 font-medium whitespace-nowrap ${c.right ? 'text-right' : 'text-left'}`}>
                <button type="button" onClick={() => sortBy(c.key)} className="uppercase hover:text-fg">
                  {c.label}{sort.key === c.key && (sort.order === 'asc' ? <ArrowUp size={12} className="inline ml-1" /> : <ArrowDown size={12} className="inline ml-1" />)}
                </button></th>)}
              <th className="px-3" /></tr></thead>
            <tbody>
              {rows.map(s => (<Fragment key={s.series}>
                <tr className="border-t border-line hover:bg-panel2 cursor-pointer" onClick={() => setOpen(open === s.series ? null : s.series)}>
                  <td className="px-3 py-2 font-medium">{open === s.series ? <ChevronDown size={14} className="inline" /> : <ChevronRight size={14} className="inline" />} {s.series}</td>
                  <td className="text-right px-3">{s.seasons}</td><td className="text-right px-3">{s.episodes}</td>
                  <td className="text-right px-3">{bytes(s.size_bytes)}</td>
                  <td className="text-right px-3 text-good">{s.est_savings_bytes > 0 ? bytes(s.est_savings_bytes) : '–'}</td>
                  <td className="text-right px-3 text-good tabular-nums">{s.est_savings_bytes > 0 ? `${Number(pct(s).toFixed(1))}%` : '–'}</td>
                  <td className="text-right px-3 whitespace-nowrap">{!s.to_convert ? <span className="text-muted">–</span>
                    : <Hint text={`${plural(s.to_convert, 'episode')} worth converting, one after another. ${s.measured === s.to_convert ? 'Every one has a size test.' : `${s.measured} of ${s.to_convert} have a size test; the rest use the speed measured on similar episodes.`}${s.est_seconds == null ? ' Not enough is known yet to give a time.' : ''}`}>
                      <span className="tabular-nums">{s.est_seconds != null ? `~${long(s.est_seconds)}` : '?'}</span>
                      <span className="block text-xs text-muted">{plural(s.to_convert, 'episode')}</span></Hint>}</td>
                  <td className="px-3 py-1 text-right whitespace-nowrap space-x-1.5" onClick={e => e.stopPropagation()}>
                    <Button onClick={() => syncSeries(s.series)} title="Match subtitle timing to the speech in every episode"><Captions size={14} /> Sync subtitles</Button>
                    <Button kind="go" onClick={() => start({ series: s.series, only_eligible: false })} title="Convert every episode that is worth it"><ListPlus size={14} /> Convert…</Button></td>
                </tr>
                {open === s.series && <tr><td colSpan={8} className="bg-bg p-3">
                  <MediaTable params={{ kind: 'tv', series: s.series }} firstColumn={EP_COLS[0]} /></td></tr>}
              </Fragment>))}
            </tbody>
          </table>
        </div>)}
    </Page>
  )
}
