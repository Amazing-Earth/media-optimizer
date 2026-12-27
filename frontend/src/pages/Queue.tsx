import { ArrowUpToLine, Ban, Copy, FolderOpen, Pause, Play, RotateCcw, TriangleAlert } from 'lucide-react'
import { type ReactNode, useState } from 'react'
import { api, bytes, FREEZABLE, historyMessage, type Job, mediaName, type SystemStatus } from '../api'
import JobSteps, { JobTimes } from '../components/JobSteps'
import LiveStats from '../components/LiveStats'
import PauseControls from '../components/PauseControls'
import { Badge, Button, Empty, ErrorNote, Page } from '../components/ui'
import { MEANING } from '../components/statusLabels'
import { usePoll } from '../components/hooks'

function FilePath({ job, file, label, canOpen, onError }: { job: Job; file: 'original' | 'converted'; label: string; canOpen: boolean; onError: (m: string | null) => void }) {
  const [copied, setCopied] = useState(false)
  const path = file === 'original' ? job.path : job.output_path
  if (!path) return null
  const open = (how: 'folder' | 'player') => { onError(null); api.post(`/api/jobs/${job.id}/open`, { file, how }).catch(e => onError(String(e.message))) }
  const copy = () => navigator.clipboard.writeText(path).then(() => { setCopied(true); setTimeout(() => setCopied(false), 2000) }).catch(() => onError('The browser did not allow copying. Select the path and copy it by hand.'))
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 py-2">
      <div className="flex-1 min-w-60"><div className="text-xs text-muted">{label} · {bytes(file === 'original' ? job.source_size : job.output_size)}</div>
        {canOpen ? <button type="button" title="Show in Explorer" onClick={() => open('folder')} className="text-left text-accent hover:underline [overflow-wrap:anywhere]">{path}</button>
          : <span className="[overflow-wrap:anywhere]">{path}</span>}</div>
      <div className="flex gap-1.5">
        {canOpen ? <><Button onClick={() => open('folder')}><FolderOpen size={14} /> Open folder</Button><Button onClick={() => open('player')}><Play size={14} /> Play</Button></>
          : <Button onClick={copy}><Copy size={14} /> {copied ? 'Copied' : 'Copy path'}</Button>}</div>
    </div>)
}

export type JobsData = { data: Job[] | null; error: string | null; refresh: () => void }

/** Sound tracks that did not play cleanly. The picture did, so the user chooses: approve anyway, or convert again without them. */
function TrackProblems({ job, pending, onAgain }: { job: Job; pending: boolean; onAgain: () => void }) {
  const problems = job.track_problems ?? []
  const n = problems.length
  const lonely = problems.filter(p => p.only_in_language)
  return <div role="status" className="mt-3 rounded border border-warn/40 bg-warn/10 px-3 py-2 text-sm">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <div className="font-medium text-warn flex items-center gap-1.5"><TriangleAlert size={15} /> {n === 1 ? 'A sound track has a problem' : `${n} sound tracks have problems`}</div>
      <Button kind="soft" disabled={pending} title="Dismisses this result and converts the original again, leaving these sound tracks out"
        onClick={() => { if (window.confirm(`${lonely.map(p => `Sound track ${p.track + 1} is the only ${p.language_name ?? p.language} sound track. Without it, this video has no ${p.language_name ?? p.language} sound.\n\n`).join('')}Convert again without ${n === 1 ? 'this sound track' : 'these sound tracks'}? This result is dismissed and the original stays as it is.`)) onAgain() }}>
        <RotateCcw size={14} /> Convert again without {n === 1 ? 'this track' : 'these tracks'}</Button>
    </div>
    <ul className="mt-1.5 space-y-0.5">{problems.map(p => <li key={p.track} className="break-words">{p.text ?? `Sound track ${p.track + 1} does not play cleanly`}</li>)}</ul>
    {lonely.map(p => <p key={p.track} className="mt-1.5 font-medium text-warn">Sound track {p.track + 1} is the only {p.language_name ?? p.language} sound track. Leaving it out takes {p.language_name ?? p.language} away.</p>)}
    <p className="mt-1.5 text-xs text-muted">The picture plays cleanly. Approve to keep the new file as it is, or convert again without {n === 1 ? 'this track' : 'these tracks'}.</p>
  </div>
}

export function JobList({ url, mode, jobsData, reviewActions, pausedNow = false, runningActions }: {
  url: string; mode: 'queue' | 'review' | 'history'; jobsData?: JobsData; reviewActions?: (job: Job) => ReactNode
  pausedNow?: boolean; runningActions?: (running: number) => ReactNode
}) {
  const polled = usePoll(
    () => (jobsData ? Promise.resolve([] as Job[]) : api.get<Job[]>(url)),
    jobsData ? 0 : mode === 'history' ? 10000 : 2000,
  )
  const data = jobsData ? jobsData.data : polled.data
  const error = jobsData ? jobsData.error : polled.error
  const refresh = jobsData ? jobsData.refresh : polled.refresh
  const [err, setErr] = useState<string | null>(null)
  const { data: sys } = usePoll(() => mode === 'review' ? api.get<SystemStatus>('/api/system/status') : Promise.resolve(null), 0)
  const [pending, setPending] = useState(false)
  const act = async (request: () => Promise<unknown>) => {
    if (pending) return
    setPending(true)
    setErr(null)
    try { await request(); refresh() } catch (e) { setErr((e as Error).message) }
    finally { setPending(false) }
  }
  const text = (j: Job) => mode === 'review' ? (j.message ?? '').split('\n').slice(1).join('\n') : historyMessage(j)  // the first line only repeats the sizes
  const CHECK = 'Subtitle check: '
  const TRACKS = 'Subtitle tracks: '
  const HDR = 'HDR: '
  const hdrResult = (j: Job) => j.message?.split('\n').find(l => l.startsWith(HDR))?.slice(HDR.length)
  const trackResult = (j: Job) => j.message?.split('\n').find(l => l.startsWith(TRACKS))?.slice(TRACKS.length)
  const subsResult = (j: Job) => j.message?.split('\n').find(l => l.startsWith(CHECK))?.slice(CHECK.length)
  const rest = (j: Job) => (text(j) ?? '').split('\n').filter(l => !l.startsWith(CHECK) && !l.startsWith(TRACKS) && !l.startsWith(HDR) && !(subsResult(j) && l.startsWith('Subtitles: '))).join('\n')
  if (error && !data?.length) return <div role="alert" className="space-y-2">
    <ErrorNote error={error} />
    <Button onClick={refresh}>Retry loading</Button>
  </div>
  if (!data) return <div role="status" className="text-sm text-muted">Loading {mode === 'queue' ? 'conversion queue' : mode}…</div>
  if (!data.length) return <><ErrorNote error={error ?? err} /><Empty>{mode === 'review' ? 'Nothing waiting for approval.' : mode === 'queue' ? 'The queue is empty.' : 'No finished jobs yet.'}</Empty></>
  return (
    <div className="space-y-2">
      <ErrorNote error={error ?? err} />
      {mode === 'review' && sys && !sys.can_open_files && <p className="text-xs text-muted">The app runs in the background here, so it cannot open windows for you. Copy a path and paste it into Explorer.</p>}
      {data.map(j => (
        <div key={j.id} className="rounded-lg border border-line bg-panel p-3">
          <div className="flex flex-wrap items-center gap-3">
            <span className="text-xs text-muted w-8">#{j.id}</span>
            <div className="flex-1 min-w-52">
              <div className="flex items-center gap-2">
                <span className="font-medium truncate">{mediaName(j)}</span>
                <Badge status={j.status} label={MEANING[j.message?.startsWith('dry run') ? 'tested' : j.status]?.label ?? j.status.replace('_', ' ')} />
                {pausedNow && FREEZABLE.includes(j.status) && <Badge status="paused" label="Paused" />}
              </div>
              <div className="text-xs text-muted truncate">{j.profile_name} · {j.resolution} {j.video_codec} · {bytes(j.source_size)}
                {j.output_size && j.source_size > 0 ? <> → {bytes(j.output_size)} <span className={j.output_size < j.source_size ? 'text-good' : 'text-warn'}>
                  ({j.output_size === j.source_size ? 'same size' : `${Number((100 * Math.abs(j.source_size - j.output_size) / j.source_size).toFixed(2))}% ${j.output_size < j.source_size ? 'smaller' : 'larger'}`})
                </span></> : null}
                {j.engine_version ? ` · ${j.engine_version}` : ''}</div>
              {trackResult(j) && <div className="text-sm mt-1 break-words"><span className="text-muted">Subtitle tracks:</span> {trackResult(j)}</div>}
              {subsResult(j) && <div className="text-sm mt-1 break-words"><span className="text-muted">Subtitles:</span> {subsResult(j)}</div>}
              {hdrResult(j) && <div className="text-sm mt-1 break-words"><span className="text-muted">HDR:</span> {hdrResult(j)}</div>}
              {mode !== 'queue' && <JobTimes job={j} />}
              {rest(j) && !(mode === 'queue' && ['verifying', 'replacing'].includes(j.status)) && <div className="text-xs mt-0.5 text-muted break-words whitespace-pre-line">{rest(j)}</div>}
            </div>
            <div className="flex flex-col items-end gap-1.5 shrink-0">
            <div className="flex gap-1.5">
              {mode === 'queue' && j.status === 'queued' && j.id !== data.find(x => x.status === 'queued')?.id &&
                <Button disabled={pending} title="Move to top" onClick={() => act(() => api.post(`/api/jobs/${j.id}/move`, { before_job_id: data.find(x => x.status === 'queued')?.id }))}><ArrowUpToLine size={14} /></Button>}
              {mode === 'review' && reviewActions?.(j)}
              {mode === 'queue' && j.status !== 'replacing' &&
                <Button disabled={pending} kind="danger" title="Cancel" onClick={() => act(() => api.post(`/api/jobs/${j.id}/cancel`))}><Ban size={14} /></Button>}
              {mode === 'history' && (j.replacement_state === 'deferred' || j.replacement_state === 'pending') ?
                <Button disabled={pending} onClick={() => {
                  if (window.confirm('Have you inspected the video and preserved its backups? This closes recovery for this job and stops automatic retries.')) {
                    act(() => api.post(`/api/jobs/${j.id}/resolve?inspected=true`))
                  }
                }}>Mark recovery resolved</Button> : mode === 'history' && j.status === 'skipped' ?
                <Button disabled={pending} title="Convert anyway without sample check" onClick={() => act(() => api.post(`/api/jobs/${j.id}/retry`))}><RotateCcw size={14} /> Convert anyway</Button> : mode === 'history' && ['failed', 'cancelled', 'rejected'].includes(j.status) &&
                <Button disabled={pending} title="Retry" onClick={() => act(() => api.post(`/api/jobs/${j.id}/retry`))}><RotateCcw size={14} /> Retry</Button>}
            </div>
            {mode === 'queue' && FREEZABLE.includes(j.status) && runningActions?.(data.filter(x => FREEZABLE.includes(x.status)).length)}
            </div>
          </div>
          {mode === 'review' && !!j.track_problems?.length && <TrackProblems job={j} pending={pending} onAgain={() => act(() => api.post(`/api/jobs/${j.id}/again-without`, {}))} />}
          {mode === 'review' && !j.content_verified && <p className="mt-2 text-sm text-warn">
            This conversion was made before content checks were saved. Dismiss this job and convert again to enable approval. Both files will stay in place.
          </p>}
          {mode === 'review' && sys && <div className="mt-2 border-t border-line divide-y divide-line text-sm">
            <FilePath job={j} file="original" label="Original" canOpen={sys.can_open_files} onError={setErr} />
            <FilePath job={j} file="converted" label="Converted" canOpen={sys.can_open_files} onError={setErr} /></div>}
          {['preparing', 'converting', 'verifying', 'replacing'].includes(j.status) && <JobSteps job={j} onDone={refresh} onError={setErr} />}
        </div>))}
    </div>
  )
}


export default function Queue() {
  const { data: sys, refresh } = usePoll(() => api.get<SystemStatus>('/api/system/status'), 5000)
  const [busy, setBusy] = useState(false)
  const { data: running } = usePoll(() => api.get<Job[]>(`/api/queue?status=${FREEZABLE.join(',')}`), 3000)
  const paused = !!sys?.paused
  const pausedNow = !!sys?.paused_now
  const waiting = pausedNow ? 'Processing is paused. Running conversions are frozen where they are and carry on from the same point when you resume. If the app closes meanwhile, their current step starts again.'
    : paused ? 'Processing is paused. A conversion that was already running finishes.' : sys?.held ? `Conversions wait: ${sys.held}.`
    : sys && !sys.in_schedule ? 'New conversions wait for the processing hours chosen on the Settings page.' : null
  const pause = (query: string) => {
    setBusy(true)
    api.post(`/api/system/pause?${query}`).then(refresh).finally(() => setBusy(false))
  }
  const onRunning = (n: number) => <PauseControls sys={sys} running={n} onChange={refresh} />
  const actions = running?.length ? null : paused
    ? <Button kind="primary" disabled={busy} onClick={() => pause('paused=false')}><Play size={14} /> Resume processing</Button>
    : <Button disabled={busy} title="Nothing starts until you resume" onClick={() => pause('paused=true')}><Pause size={14} /> Pause processing</Button>
  return (
    <Page title="Conversion Queue" actions={actions}>
      <LiveStats className="mb-5" />
      {waiting && <div role="status" className="mb-4 rounded border border-warn/40 bg-warn/10 text-warn text-sm px-3 py-2">{waiting}</div>}
      <JobList url="/api/queue?status=queued,preparing,converting,verifying,replacing" mode="queue" pausedNow={pausedNow} runningActions={onRunning} />
    </Page>
  )
}
