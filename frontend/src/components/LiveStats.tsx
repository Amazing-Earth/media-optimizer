import { useEffect, useState } from 'react'
import { api } from '../api'

type Load = {
  cpu: { percent: number } | null
  memory: { used: number; total: number } | null
  gpu: { name: string; percent: number | null; encoder: number | null; decoder: number | null; temperature: number | null; memory_used: number | null; memory_total: number | null } | null
  disk: { read: number; write: number; share_read: number; share_write: number } | null
  network: { in: number; out: number } | null
}
type Point = { at: number; load: Load }
const SPAN = 60_000
const EVERY = 2000
let points: Point[] = []  // shown at once when you come back to a page

const whole = (n: number) => `${Math.round(n)}%`
const speed = (n: number) => n >= 1e9 ? `${(n / 1e9).toFixed(1)} GB/s` : `${n >= 1e7 || n < 5e4 ? Math.round(n / 1e6) : (n / 1e6).toFixed(1)} MB/s`
const bits = (n: number) => n * 8 >= 1e9 ? `${(n * 8 / 1e9).toFixed(1)} Gb/s` : `${n * 8 >= 1e7 || n * 8 < 5e4 ? Math.round(n * 8 / 1e6) : (n * 8 / 1e6).toFixed(1)} Mb/s`
const shares = (l: Load) => l.disk ? l.disk.share_read + l.disk.share_write : 0  // drives on other computers, such as M:
const gb = (n: number) => (n / 2 ** 30).toFixed(n < 10 * 2 ** 30 ? 1 : 0)

type Reading = { key: string; title: string; value: (l: Load) => number | null; text: (v: number) => string; about: (l: Load) => string; top?: (l: Load) => number; floor?: number }
const READINGS: Reading[] = [
  { key: 'cpu', title: 'Processor', value: l => l.cpu?.percent ?? null, text: whole, about: () => 'of all cores', top: () => 100 },
  { key: 'gpu', title: 'Graphics encoder', value: l => l.gpu?.encoder ?? null, text: whole, top: () => 100,
    about: l => [l.gpu?.percent != null && `card ${l.gpu.percent}%`, l.gpu?.decoder != null && `decoder ${l.gpu.decoder}%`, l.gpu?.temperature != null && `${l.gpu.temperature} °C`].filter(Boolean).join(' · ') },
  { key: 'memory', title: 'Memory', value: l => l.memory?.used ?? null, text: n => `${gb(n)} GB`, about: l => `of ${gb(l.memory!.total)} GB`, top: l => l.memory?.total ?? 1 },
  { key: 'disk', title: 'Disks', value: l => l.disk && l.disk.read + l.disk.write + shares(l), text: speed, floor: 5e7,
    about: l => shares(l) > 1e5 ? `network drives ${speed(shares(l))} · here ${speed(l.disk!.read + l.disk!.write)}` : `read ${speed(l.disk!.read)} · write ${speed(l.disk!.write)}` },
  { key: 'network', title: 'Network', value: l => l.network && l.network.in + l.network.out, text: bits, floor: 1.25e7,
    about: l => `in ${bits(l.network!.in)} · out ${bits(l.network!.out)}` },
]

/** The load of this computer over the last minute. Asks only while the page can be seen; the app goes on measuring for a few minutes. */
export default function LiveStats({ className = '' }: { className?: string }) {
  const [, redraw] = useState(0)
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    let timer = 0, stopped = false
    const ask = async () => {
      clearTimeout(timer)
      if (stopped || document.hidden) return
      try {
        const readings = await api.get<(Load & { ago: number })[]>('/api/system/load')
        const now = Date.now()
        if (readings.length) points = readings.map(({ ago, ...load }) => ({ at: now - ago * 1000, load }))
        setFailed(false)
      } catch { setFailed(true) }
      if (stopped) return
      redraw(n => n + 1)
      clearTimeout(timer)
      timer = window.setTimeout(ask, EVERY)
    }
    ask()
    document.addEventListener('visibilitychange', ask)
    return () => { stopped = true; clearTimeout(timer); document.removeEventListener('visibilitychange', ask) }
  }, [])
  const last = points[points.length - 1]
  if (!last) return null
  const shown = READINGS.filter(r => points.some(p => r.value(p.load) != null))
  if (!shown.length) return null
  return <section aria-label="This computer, the last 60 seconds" className={className}>
    <div className={`grid gap-3 grid-cols-[repeat(auto-fit,minmax(9.5rem,1fr))] ${failed ? 'opacity-50' : ''}`}>
      {shown.map(r => <Tile key={r.key} reading={r} now={last} />)}
    </div>
    <p className="mt-1.5 text-xs text-muted">{failed ? 'No new readings. Is the app still running?' : `This whole computer, not only Media Optimizer. Last 60 seconds${last.load.gpu ? ` · ${last.load.gpu.name}` : ''}.`}</p>
  </section>
}

const W = 200, H = 44
function Tile({ reading: r, now }: { reading: Reading; now: Point }) {
  const [hover, setHover] = useState<number | null>(null)  // the moment under the pointer
  const line = points.flatMap(p => { const v = r.value(p.load); return v == null ? [] : [{ at: p.at, v, load: p.load }] })
  const value = r.value(now.load)
  const color = `var(--chart-${r.key})`
  const top = r.top?.(now.load) ?? Math.max(r.floor ?? 1, ...line.map(p => p.v * 1.1))
  const x = (at: number) => W - (now.at - at) / SPAN * W
  const y = (v: number) => H - 1 - Math.min(1, v / top) * (H - 4)
  // Where nothing was measured, such as while the computer slept, both the line and the fill stop.
  const parts: (typeof line)[] = []
  line.forEach((p, i) => { if (i && p.at - line[i - 1].at < 4 * EVERY) parts[parts.length - 1].push(p); else parts.push([p]) })
  const paths = parts.map(part => ({ from: x(part[0].at).toFixed(1), to: x(part[part.length - 1].at).toFixed(1), d: part.map((p, i) => `${i ? 'L' : 'M'}${x(p.at).toFixed(1)} ${y(p.v).toFixed(1)}`).join('') }))
  const pick = hover == null ? null : line.reduce<typeof line[number] | null>((a, p) => !a || Math.abs(p.at - hover) < Math.abs(a.at - hover) ? p : a, null)
  const seen = pick ?? (value == null ? null : { at: now.at, v: value, load: now.load })
  const ago = pick ? Math.round((now.at - pick.at) / 1000) : 0
  const about = seen ? r.about(seen.load) : ''
  return <div role="group" aria-label={value == null ? `${r.title}: not available` : `${r.title}: ${r.text(value)}, ${r.about(now.load)}`} className="min-w-0 rounded-lg border border-line bg-panel pt-3 overflow-hidden">
    <div className="px-3" aria-hidden>
      <div className="flex justify-between gap-2 text-xs text-muted"><span className="flex items-center gap-1.5 min-w-0"><span className="w-2 h-2 rounded-full shrink-0" style={{ background: color }} /><span className="truncate">{r.title}</span></span>{pick && <span className="shrink-0">{ago ? `${ago} s ago` : 'now'}</span>}</div>
      <div className="mt-0.5 text-2xl font-semibold tabular-nums whitespace-nowrap">{seen ? r.text(seen.v) : '–'}</div>
      <div className="text-xs text-muted tabular-nums truncate" title={about}>{seen ? about : 'not available'}</div>
    </div>
    <svg aria-hidden viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" className="block w-full h-11 mt-1.5 touch-pan-y"
      onPointerMove={e => { const b = e.currentTarget.getBoundingClientRect(); setHover(now.at - (1 - (e.clientX - b.left) / b.width) * SPAN) }} onPointerLeave={() => setHover(null)}>
      <path d={`M0 ${H - 0.5}H${W}`} stroke="var(--line)" vectorEffect="non-scaling-stroke" />
      <path d={paths.map(p => `${p.d}L${p.to} ${H}L${p.from} ${H}Z`).join('')} fill={color} opacity=".13" />
      <path d={paths.map(p => p.d).join('')} fill="none" stroke={color} strokeWidth="2" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
      {pick && <path d={`M${x(pick.at).toFixed(1)} 0V${H}`} stroke="var(--muted)" vectorEffect="non-scaling-stroke" />}
    </svg>
  </div>
}
