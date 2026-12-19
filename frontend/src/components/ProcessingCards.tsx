import { type FormEvent, useState } from 'react'
import { api, type SystemStatus } from '../api'
import { Button, Card, ErrorNote } from './ui'
import { type DecodeSpeeds } from './profileSettings'
import { usePoll } from './hooks'

type Values = {
  cpu_workers?: number; gpu_workers?: number; processing_window?: { start: string; end: string } | null
  decode_check?: string; pause_while_streaming?: boolean; watch_rescan_minutes?: number; converted_suffix?: string; keep_dynamic_hdr?: boolean; keep_originals?: boolean; hw_decoding?: DecodeSpeeds
}

export default function ProcessingCards() {
  const { data: v, error, refresh } = usePoll(() => api.get<Values>('/api/settings'), 10000)
  const { data: sys, refresh: refreshSystem } = usePoll(() => api.get<SystemStatus>('/api/system/status'), 10000)
  const [err, setErr] = useState<string | null>(null)
  const [editHours, setEditHours] = useState(false)
  const [testing, setTesting] = useState(false)
  const [result, setResult] = useState<Record<string, boolean> | null>(null)
  if (!v) return <ErrorNote error={error} />
  const set = (key: string, value: unknown) => api.put(`/api/settings/${key}`, { value })
    .then(() => { setErr(null); return true }).catch(e => { setErr(String(e.message)); return false })
    .finally(refresh)
  const win = v.processing_window
  const hours = editHours || !!win
  const saveHours = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    const f = new FormData(e.currentTarget)
    set('processing_window', { start: f.get('start'), end: f.get('end') }).then(ok => { if (ok) setEditHours(false) })
  }
  const test = () => {
    setTesting(true); setResult(null)
    api.post<{ tested: Record<string, boolean> }>('/api/system/hardware-test')
      .then(r => { setErr(null); setResult(r.tested) }).catch(e => setErr(String(e.message)))
      .finally(() => { setTesting(false); refreshSystem(); refresh() })
  }
  const Workers = ({ name, label, hint }: { name: 'cpu_workers' | 'gpu_workers'; label: string; hint: string }) => (
    <label className="flex flex-col gap-1"><span>{label}</span>
      <select className="inp" value={v[name] ?? 1} onChange={e => set(name, Number(e.target.value))}>
        {Array.from({ length: 9 }, (_, i) => <option key={i} value={i}>{i === 0 ? 'None' : i}</option>)}</select>
      <span className="text-xs text-muted">{hint}</span></label>)
  return (<>
    <ErrorNote error={error ?? err} />
    <Card title="Workers" className="max-w-2xl text-sm mb-4">
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {Workers({ name: 'cpu_workers', label: 'Conversions at once on the processor', hint: 'One already uses most processors fully.' })}
        {Workers({ name: 'gpu_workers', label: 'Conversions at once on the graphics card', hint: 'Used once a graphics encoder has passed the test below.' })}
      </div>
      <p className="text-xs text-muted mt-3">Changes apply at once. A conversion that is already running finishes first.</p>
    </Card>

    <Card title="When to convert" className="max-w-2xl text-sm mb-4">
      <fieldset className="space-y-2"><legend className="sr-only">Processing hours</legend>
        <label className="flex items-center gap-2"><input type="radio" name="hours" checked={!hours} onChange={() => { setEditHours(false); set('processing_window', null) }} /> Any time</label>
        <label className="flex items-center gap-2"><input type="radio" name="hours" checked={hours} onChange={() => setEditHours(true)} /> Only between certain hours</label>
      </fieldset>
      {hours && <form key={`${win?.start}${win?.end}`} onSubmit={saveHours} className="mt-3 ml-5 flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-1"><span className="text-xs text-muted">Start</span><input type="time" name="start" required className="inp" defaultValue={win?.start ?? '23:00'} /></label>
        <label className="flex flex-col gap-1"><span className="text-xs text-muted">End</span><input type="time" name="end" required className="inp" defaultValue={win?.end ?? '07:00'} /></label>
        <Button type="submit">Save hours</Button>
        <p className="w-full text-xs text-muted">New conversions start only in these hours. One that is running at the end time finishes.</p>
      </form>}
      <label className="flex items-center gap-2 mt-4 pt-4 border-t border-line"><input type="checkbox" checked={!!v.pause_while_streaming}
        onChange={e => set('pause_while_streaming', e.target.checked)} /> Pause conversions while someone is watching on Plex or Jellyfin</label>
      <p className="mt-1 ml-5 text-xs text-muted">Needs a connection below. A running conversion freezes and continues where it was.</p>
      {sys?.held && <p className="mt-2 ml-5 text-warn" role="status">Waiting now: {sys.held}.</p>}
    </Card>

    <Card title="Check of converted files" className="max-w-2xl text-sm mb-4">
      <fieldset className="space-y-2"><legend className="sr-only">Check mode</legend>
        {[['full', 'Whole file', 'Plays every frame of the result to find errors. Safest.'],
          ['sample', 'Start, middle and end', 'Plays three 30-second parts. Much faster, but can miss damage elsewhere.']].map(([key, label, hint]) =>
          <label key={key} className="flex items-start gap-2"><input type="radio" name="decode" className="mt-1" checked={(v.decode_check ?? 'full') === key} onChange={() => set('decode_check', key)} />
            <span>{label}<span className="block text-xs text-muted">{hint}</span></span></label>)}
      </fieldset>
      <p className="text-xs text-muted mt-3">Length, tracks, chapters and size are always checked.</p>
    </Card>

    <div id="originals"><Card title="Originals" className="max-w-2xl text-sm mb-4">
      <label className="flex items-start gap-2"><input type="checkbox" className="mt-1" checked={!!v.keep_originals} onChange={e => set('keep_originals', e.target.checked)} />
        <span>Keep the original in a recovery folder when I approve<span className="block text-xs text-muted">Off: approving deletes the original for good and frees the space at once. On: it moves to the recovery folder, and the space is free when you empty that folder.</span></span></label>
      <p className="mt-2 ml-5 text-xs text-muted">Nothing is deleted before you approve. Libraries set to replace by themselves follow their own setting on the Libraries page.</p>
    </Card></div>

    <Card title="Dolby Vision and HDR10+" className="max-w-2xl text-sm mb-4">
      <label className="flex items-start gap-2"><input type="checkbox" className="mt-1" checked={v.keep_dynamic_hdr ?? true} onChange={e => set('keep_dynamic_hdr', e.target.checked)} />
        <span>Keep them when converting<span className="block text-xs text-muted">They tell the TV how to show each scene. Switch this off only if none of your screens use them. Normal HDR always stays.</span></span></label>
      {!!sys?.engines.dynamic_hdr.missing.length && <p className="mt-2 ml-5 text-warn">Not found: {sys.engines.dynamic_hdr.missing.join(', ')}. Without it, such videos can only be converted with the processor. See the Status page.</p>}
    </Card>

    <Card title="Graphics card" className="max-w-2xl text-sm mb-4">
      <p className="text-muted mb-3">A graphics encoder is used only after it has converted a short generated clip on this computer.</p>
      {sys && <p className="mb-3">Ready to use: <b>{sys.verified_hw_encoders.join(', ') || 'none'}</b></p>}
      {Object.entries(v.hw_decoding ?? {}).map(([name, s]) => <p key={name} className="mb-3">Reading 4K video: {s.cpu_fps.toFixed(0)} frames per second with the processor, <b>{s.gpu_fps.toFixed(0)}</b> with the graphics card. Profiles set to Automatic use the faster one.</p>)}
      <Button disabled={testing || !sys?.engines.handbrake.path} onClick={test}>{testing ? 'Testing, up to two minutes…' : 'Test graphics encoders'}</Button>
      <div role="status">{result && (Object.keys(result).length ? <ul className="mt-3 space-y-1">
        {Object.entries(result).map(([name, ok]) => <li key={name}>{name}: <span className={ok ? 'text-good' : 'text-bad'}>{ok ? 'works' : 'does not work here'}</span></li>)}</ul>
        : <p className="mt-3 text-muted">HandBrake lists no graphics encoders on this computer.</p>)}</div>
    </Card>

    <Card title="Converted files" className="max-w-2xl text-sm mb-4">
      <form key={v.converted_suffix} className="flex flex-wrap items-end gap-2" onSubmit={e => { e.preventDefault(); set('converted_suffix', new FormData(e.currentTarget).get('ending')) }}>
        <label className="flex flex-col gap-1"><span>Ending for the new file's name when both files are kept</span>
          <input name="ending" className="inp" required maxLength={40} defaultValue={v.converted_suffix ?? ' - converted'} /></label>
        <Button type="submit">Save ending</Button>
      </form>
      <p className="text-xs text-muted mt-2">Example: Film (2020){v.converted_suffix ?? ' - converted'}.mkv. When the original is replaced, the name stays the same so that Plex, Radarr and subtitles still match, and a mark inside the file shows that it is converted.</p>
    </Card>

    <Card title="New files" className="max-w-2xl text-sm mb-6">
      <label className="flex flex-wrap items-center gap-2">Look through watched folders every
        <select className="inp" value={v.watch_rescan_minutes ?? 15} onChange={e => set('watch_rescan_minutes', Number(e.target.value))}>
          {[...new Set([5, 15, 30, 60, 180, v.watch_rescan_minutes ?? 15])].sort((a, b) => a - b).map(m => <option key={m} value={m}>{m} minutes</option>)}</select></label>
      <p className="text-xs text-muted mt-2">Most new files are noticed sooner. This catches the ones a network share does not announce.</p>
    </Card>
  </>)
}
