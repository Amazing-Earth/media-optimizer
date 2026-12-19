import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api, type Job, plural } from '../api'
import ConfirmDialog from '../components/ConfirmDialog'
import { Button, Page } from '../components/ui'
import { JobList } from './Queue'
import { useKeepOriginals, usePoll } from '../components/hooks'

const URL = '/api/queue?status=review_required'

export default function Review() {
  const { data, error, refresh } = usePoll(() => api.get<Job[]>(URL), 2000)
  const [state, setState] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const keepOriginals = useKeepOriginals()
  const [selection, setSelection] = useState<Job[] | null>(null)
  const clean = selection ?? (data ?? []).filter(j => j.content_verified && !j.message?.includes('\nWarnings: '))
  const approve = async () => {
    setSelection(null)
    setBusy(true)
    let failed = 0
    for (const [i, j] of clean.entries()) {
      setState(`Approving ${i + 1} of ${clean.length}…`)
      try { await api.post(`/api/jobs/${j.id}/approve?keep_original=${keepOriginals}`) } catch { failed++ }
    }
    setState(`${clean.length - failed} approved${failed ? `, ${failed} could not be replaced (see History)` : ''}.`)
    setBusy(false)
    refresh()
  }
  return (
    <Page title="Review Required" actions={<>{state && <span role="status" className="text-sm text-muted">{state}</span>}
      {(clean.length > 1 || busy) && <Button disabled={busy || keepOriginals === undefined} title="Approves every conversion that has no warnings" onClick={() => setSelection(clean)}>Approve all {clean.length} without warnings</Button>}</>}>
      <p className="text-sm text-muted mb-4">Only conversions with a saved content check can be approved. Play both files to compare them. The original is untouched until you approve.{' '}
        {keepOriginals === undefined ? 'Loading original file protection…' : keepOriginals ? 'Approve puts the new file in its place and moves the original into the recovery folder.' : <>Approve puts the new file in its place and <b className="font-medium text-warn">deletes the original for good</b>.</>} Reject deletes the converted file only if its contents still match. <Link to="/settings#originals" className="text-accent underline">Change this</Link></p>
      <JobList disabled={busy || selection !== null} url={URL} mode="review" jobsData={{ data, error, refresh }} />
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
