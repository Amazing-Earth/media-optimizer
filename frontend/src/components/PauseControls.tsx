import { CirclePause, Pause, Play } from 'lucide-react'
import { useState } from 'react'
import { api, type SystemStatus } from '../api'
import { Button } from './ui'

/** Pause after the running video, Pause now, or Resume. Shown on the video being processed. */
export default function PauseControls({ sys, running, onChange }: { sys: SystemStatus | null | undefined; running: number; onChange?: () => void }) {
  const [busy, setBusy] = useState(false)
  if (!sys) return null
  const pause = (query: string) => {
    setBusy(true)
    api.post(`/api/system/pause?${query}`).then(() => onChange?.()).finally(() => setBusy(false))
  }
  return <div className="flex flex-wrap justify-end gap-1.5">
    {sys.paused
      ? <Button kind="primary" disabled={busy} onClick={() => pause('paused=false')}><Play size={14} /> Resume processing</Button>
      : <Button disabled={busy} title={running > 1 ? 'The videos being converted now finish. The next ones wait' : 'This video finishes. The next ones wait'}
        onClick={() => pause('paused=true')}><Pause size={14} /> {running > 1 ? 'Pause after these videos' : 'Pause after this video'}</Button>}
    {!sys.paused_now && <Button disabled={busy} title="Freeze the conversion where it is. Resume carries on from the same point" onClick={() => pause('paused=true&now=true')}>
      <CirclePause size={14} /> Pause now</Button>}
  </div>
}
