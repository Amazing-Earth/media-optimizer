import { useState } from 'react'
import { api } from '../api'
import ConvertDialog, { type Choices, type Wanted } from './ConvertDialog'
import { Button } from './ui'

type Done = { media_id: number; name: string; at: string | null; with: string | null; sign: 'record' | 'name' | 'copy' }
type Result = { added: number[]; skipped: { reason: string }[]; converted: Done[] }
type Ask = { done: Done[]; choices: Choices }

export const convertedText = (d: { at: string | null; with: string | null; sign: string }) =>
  d.sign === 'copy' ? 'a converted copy is beside it' : d.sign === 'name' ? 'its name says it is converted'
    : `converted${d.at ? ` on ${new Date(`${d.at}T12:00`).toLocaleDateString([], { dateStyle: 'medium' })}` : ''}${d.with ? ` with ${d.with}` : ''}`

/** `start` asks how to convert, then adds the videos to the queue. Ones that were already converted wait for a yes in `notice`. */
export function useQueueVideos(after: () => void) {
  const [msg, setMsg] = useState<string | null>(null)
  const [ask, setAsk] = useState<Ask | null>(null)
  const [busy, setBusy] = useState(false)
  const [wanted, setWanted] = useState<{ body: Wanted; profile: string } | null>(null)
  const start = (body: Wanted, profile = '') => { setMsg(null); setAsk(null); setWanted({ body, profile }) }
  const send = async (body: Wanted, choices: Choices, again = false) => {
    setBusy(true)
    try {
      const r = await api.post<Result>('/api/queue', { ...body, ...choices, convert_again: again })
      setMsg(`${r.added.length} added to the queue${r.skipped.length ? `, ${r.skipped.length} skipped (${r.skipped[0].reason})` : ''}.`)
      setAsk(r.converted.length ? { done: r.converted, choices } : null)
      after()
    } catch (e) { setMsg(String((e as Error).message)) } finally { setBusy(false); setWanted(null) }
  }
  const n = ask?.done.length ?? 0
  const question = ask && (
    <div role="alertdialog" aria-label="Already converted" className="mb-3 rounded-lg border border-warn/40 bg-warn/10 p-3 text-sm">
      <p className="font-medium text-warn">{n === 1 ? 'This video was already converted.' : `${n} of these videos were already converted.`}</p>
      <ul className="mt-1 max-h-40 overflow-auto">{ask.done.slice(0, 50).map(d =>
        <li key={d.media_id} className="break-words">{d.name} <span className="text-muted">({convertedText(d)})</span></li>)}
        {n > 50 && <li className="text-muted">and {n - 50} more</li>}</ul>
      <p className="mt-2 text-muted">Converting again lowers the quality a little and rarely saves much space.</p>
      <div className="mt-3 flex gap-2">
        <Button kind="primary" disabled={busy} onClick={() => setAsk(null)}>{n === 1 ? 'Leave it' : 'Leave them'}</Button>
        <Button disabled={busy} onClick={() => send({ media_ids: ask.done.map(d => d.media_id) }, ask.choices, true)}>Convert again anyway</Button>
      </div>
    </div>)
  const notice = <>{question}{wanted && <ConvertDialog wanted={wanted.body} initialProfile={wanted.profile} busy={busy} onStart={send} onClose={() => setWanted(null)} />}</>
  return { start, msg, setMsg, notice, busy }
}
