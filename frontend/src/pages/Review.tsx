import { useState } from 'react'
import { api, type Job, plural } from '../api'
import ConfirmDialog from '../components/ConfirmDialog'
import { Button, Page, usePoll } from '../components/ui'
import { JobList } from './Queue'

const URL = '/api/queue?status=review_required'

export default function Review() {
  const { data, error, refresh } = usePoll(() => api.get<Job[]>(URL), 2000)
  const [state, setState] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [confirmOpen, setConfirmOpen] = useState(false)
  const clean = (data ?? []).filter(j => !j.message?.includes('\nWarnings: '))
  const approve = async () => {
    setConfirmOpen(false)
    setBusy(true)
    let failed = 0
    for (const [i, j] of clean.entries()) {
      setState(`Approving ${i + 1} of ${clean.length}…`)
      try { await api.post(`/api/jobs/${j.id}/approve?keep_original=true`) } catch { failed++ }
    }
    setState(`${clean.length - failed} approved${failed ? `, ${failed} could not be replaced (see History)` : ''}.`)
    setBusy(false)
    refresh()
  }
  return (
    <Page title="Review Required" actions={<>{state && <span role="status" className="text-sm text-muted">{state}</span>}
      {(clean.length > 1 || busy) && <Button disabled={busy} title="Approves every conversion that has no warnings" onClick={() => setConfirmOpen(true)}>Approve all {clean.length} without warnings</Button>}</>}>
      <p className="text-sm text-muted mb-4">These files converted and passed every verification check. Play both files to compare them. The original is untouched until you approve.
        Approve puts the new file in its place and moves the original into the recovery folder. Reject deletes the converted file.</p>
      <JobList url={URL} mode="review" jobsData={{ data, error, refresh }} />
      {confirmOpen && (
        <ConfirmDialog
          title={`Approve ${plural(clean.length, 'conversion')}?`}
          message={`Replace ${plural(clean.length, 'original')} with the converted files? The originals move to the recovery folder.`}
          confirmLabel={`Approve ${clean.length}`}
          confirmKind="primary"
          busy={busy}
          onConfirm={approve}
          onCancel={() => setConfirmOpen(false)}
        />
      )}
    </Page>
  )
}
