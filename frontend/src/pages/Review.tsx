import { Check, Cpu, LoaderCircle, TriangleAlert, X } from 'lucide-react'
import { useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, bytes, duration, type Job, mediaName, plural } from '../api'
import ConfirmDialog from '../components/ConfirmDialog'
import { Bar, Button, Card, ErrorNote, Page } from '../components/ui'
import { JobList } from './Queue'
import { useKeepOriginals, usePoll } from '../components/hooks'

const URL = '/api/queue?status=review_required'

/** Conversions on the graphics card whose result failed its check. The processor may give one that passes. */
function GpuFailures() {
  const { data, refresh } = usePoll(() => api.get<Job[]>('/api/jobs/gpu-failures'), 10000)
  const [busy, setBusy] = useState<number | null>(null)
  const [err, setErr] = useState<string | null>(null)
  if (!data?.length) return null
  const act = (id: number, path: string) => {
    setBusy(id)
    setErr(null)
    api.post(path).then(refresh).catch((e: Error) => setErr(e.message)).finally(() => setBusy(null))
  }
  return <section className="mb-4 rounded-lg border border-bad/40 bg-bad/10 p-3 text-sm" aria-label="Failed on the graphics card">
    <h2 className="font-medium text-bad flex items-center gap-1.5 mb-1"><TriangleAlert size={15} /> {data.length === 1 ? 'A conversion on the graphics card failed its check' : `${data.length} conversions on the graphics card failed their check`}</h2>
    <p className="text-muted mb-2">The originals are untouched and the failed copies were deleted. The processor is slower but sometimes gives a result that passes.</p>
    <ErrorNote error={err} />
    <ul className="divide-y divide-line">{data.map(j => <li key={j.id} className="py-2 flex flex-wrap items-center gap-3">
      <div className="flex-1 min-w-52">
        <div className="font-medium">{mediaName(j)}</div>
        <div className="text-xs text-muted break-words line-clamp-2" title={j.message ?? ''}>{(j.message ?? '').replace('Verification failed. Original kept. ', '')}</div>
      </div>
      <Button kind="primary" disabled={busy !== null} title="Queue it again, converted and read by the processor this time" onClick={() => act(j.id, `/api/jobs/${j.id}/retry?hardware=cpu`)}><Cpu size={14} /> Try again with the processor</Button>
      <Button disabled={busy !== null} title="Leave it in History only" onClick={() => act(j.id, `/api/jobs/${j.id}/hide-gpu-failure`)}><X size={14} /> Hide</Button>
    </li>)}</ul>
  </section>
}

export default function Review() {
  // A job leaves Review as soon as saving begins. Keep the request visible until it finishes.
  const { data, error, refresh } = usePoll(() => api.get<Job[]>(URL), 2000)
  const [state, setState] = useState<string | null>(null)
  const [batch, setBatch] = useState<Set<number>>(() => new Set())
  const busy = batch.size > 0
  const keepOriginals = useKeepOriginals()
  const [selection, setSelection] = useState<Job[] | null>(null)
  const locked = useRef(new Set<number>())
  const [pending, setPending] = useState<Record<number, string>>({})
  const [errors, setErrors] = useState<Record<number, string>>({})
  const [finished, setFinished] = useState<Set<number>>(() => new Set())
  const rows = data?.filter(j => !finished.has(j.id)) ?? null
  const clean = selection ?? (rows ?? []).filter(j => j.content_verified && !j.message?.includes('\nWarnings: '))
  const decide = async (job: Job, action: 'approve' | 'reject') => {
    const id = job.id
    if (locked.current.has(id) || (action === 'approve' && keepOriginals === undefined)) return false
    locked.current.add(id)
    const label = action === 'approve' ? 'Checking and saving' : job.content_verified ? 'Checking before rejection' : 'Dismissing'
    setPending(prev => ({ ...prev, [id]: label }))
    setErrors(prev => ({ ...prev, [id]: '' }))
    try {
      const decision = action === 'approve' ? `approve?keep_original=${keepOriginals}` : 'reject'
      const r = await api.post<{ queued?: boolean }>(`/api/jobs/${id}/${decision}`)
      if (!r?.queued) setFinished(prev => new Set(prev).add(id))  // queued: it stays here, in line, until its turn
      return true
    } catch (e) {
      setErrors(prev => ({ ...prev, [id]: `#${id} · ${mediaName(job)} — ${(e as Error).message}` }))
      return false
    } finally {
      locked.current.delete(id)
      setPending(prev => {
        const next = { ...prev }
        delete next[id]
        return next
      })
      refresh()
    }
  }
  const approve = async () => {
    if (!selection || busy || locked.current.size || keepOriginals === undefined) return
    setBatch(new Set(selection.map(j => j.id)))
    setSelection(null)
    let failed = 0
    try {
      for (const [i, j] of selection.entries()) {
        setState(`Approving ${i + 1} of ${selection.length}…`)
        if (!await decide(j, 'approve')) failed++
      }
      setState(`${selection.length - failed} approved${failed ? `, ${failed} could not be replaced (see History)` : ''}.`)
    } finally {
      setBatch(new Set())
    }
  }
  const reviewActions = (job: Job) => {
    if (job.save_place) return <span role="status" className="flex items-center gap-2 text-sm text-accent">
      <LoaderCircle className="animate-spin" size={15} />
      {job.save_place === 1 ? 'Saving next…' : `Waiting to save · ${job.save_place - 1} before it`}
    </span>
    const saving = pending[job.id]
    if (saving || batch.has(job.id)) return <span role="status" className="flex items-center gap-2 text-sm text-accent">
      <LoaderCircle className="animate-spin" size={15} /> {saving ?? 'Waiting for approval batch'}…
    </span>
    return <>
      <Button kind="primary" disabled={!!selection || !job.content_verified || keepOriginals === undefined}
        title={keepOriginals ? 'Move the original into the recovery folder' : 'Replace and permanently delete the original'}
        onClick={() => decide(job, 'approve')}>
        <Check size={14} /> {keepOriginals === false ? 'Approve, delete original' : 'Approve'}
      </Button>
      <Button disabled={!!selection} title={job.content_verified ? 'Discard the verified copy and keep the original' : 'Leave both files in place'}
        onClick={() => decide(job, 'reject')}><X size={14} /> {job.content_verified ? 'Reject' : 'Dismiss'}</Button>
    </>
  }
  return (
    <Page title="Review Required" actions={<>{state && <span role="status" className="text-sm text-muted">{state}</span>}
      {clean.length > 1 && !busy && <Button disabled={Object.keys(pending).length > 0 || keepOriginals === undefined} title="Approves every conversion that has no warnings" onClick={() => setSelection(clean)}>Approve all {clean.length} without warnings</Button>}</>}>
      <p className="text-sm text-muted mb-4">Only conversions with a saved content check can be approved. Play both files to compare them. The original is untouched until you approve.{' '}
        {keepOriginals === undefined ? 'Loading original file protection…' : keepOriginals ? 'Approve puts the new file in its place and moves the original into the recovery folder.' : <>Approve puts the new file in its place and <b className="font-medium text-warn">deletes the original for good</b>.</>} Reject deletes the converted file only if its contents still match. <Link to="/settings#originals" className="text-accent underline">Change this</Link></p>
      {Object.entries(errors).map(([id, message]) => message && <ErrorNote key={id} error={message} />)}
      {Object.entries(pending).map(([id, label]) => !rows?.some(j => j.id === Number(id)) &&
        <p key={id} role="status" className="mb-3 text-sm text-accent">#{id} · {label}… Large files can take several minutes. <Link className="underline" to="/queue">View queue</Link></p>)}
      {rows?.some(j => j.message?.includes('\nWarnings: ')) &&
        <p className="mb-3 text-sm text-warn">Approve all skips items with warnings. Review those individually.</p>}
      <Saving />
      <GpuFailures />
      <JobList reviewActions={reviewActions} url={URL} mode="review" jobsData={{ data: rows, error, refresh }} />
      {selection && (
        <ConfirmDialog
          title={`Approve ${plural(clean.length, 'conversion')}?`}
          message={`Replace ${plural(clean.length, 'original')} with the converted files? ${keepOriginals ? 'The originals move to the recovery folder.' : 'The originals are deleted for good. This cannot be undone.'}`}
          confirmLabel={keepOriginals ? `Approve ${clean.length}` : `Approve and delete ${clean.length}`}
          confirmKind={keepOriginals ? 'primary' : 'danger'}
          busy={busy}
          onConfirm={approve}
          onCancel={() => setSelection(null)}
        />
      )}
    </Page>
  )
}

/** The approved file being saved now, one at a time. */
function Saving() {
  const { data } = usePoll(() => api.get<Job[]>('/api/queue?status=replacing'), 2000)
  if (!data?.length) return null
  return <Card title="Saving" className="mb-4">
    {data.map(j => <div key={j.id} className="mb-2 last:mb-0">
      <div className="flex justify-between gap-3 text-sm mb-1">
        <span className="truncate">{mediaName(j)}</span>
        <span className="text-muted tabular-nums whitespace-nowrap">
          {j.message?.startsWith('Waiting') ? 'waiting' : `${Math.round(j.progress)}%`}
          {j.output_size ? ` of ${bytes(j.output_size)}` : ''}{j.eta_s ? ` · ${duration(j.eta_s)} left` : ''}
        </span>
      </div>
      <Bar value={j.progress} max={100} />
    </div>)}
  </Card>
}
