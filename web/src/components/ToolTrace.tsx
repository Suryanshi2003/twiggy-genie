import { useState } from 'react'
import { compactArgs } from '../format'
import { AlertIcon, ChevronIcon } from '../icons'
import type { TraceStep } from '../types'

interface Props {
  steps: TraceStep[]
  defaultOpen?: boolean
}

function argsPreview(args: Record<string, unknown>): string {
  const json = compactArgs(args)
  return json.length > 120 ? json.slice(0, 117) + '…' : json
}

export default function ToolTrace({ steps, defaultOpen }: Props) {
  const [open, setOpen] = useState(Boolean(defaultOpen))
  if (!steps.length) return null
  const okCount = steps.filter((s) => s.pending === false && s.ok).length
  const badCount = steps.filter((s) => s.pending === false && !s.ok).length
  const pendingCount = steps.filter((s) => s.pending).length
  const names = steps.map((s) => s.name).join(' → ')

  return (
    <div className={`trace ${open ? 'open' : ''}`}>
      <button type="button" className="trace-toggle" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
        <ChevronIcon size={15} className="trace-chevron" />
        <span className="trace-title">Tool trace</span>
        <span className="trace-count">
          {steps.length} call{steps.length === 1 ? '' : 's'}
          {okCount > 0 && <span className="tc-ok"> · {okCount} ok</span>}
          {badCount > 0 && <span className="tc-bad"> · {badCount} blocked/failed</span>}
          {pendingCount > 0 && <span className="tc-pending"> · running</span>}
        </span>
        {!open && <span className="trace-names">{names}</span>}
      </button>
      {open && (
        <ol className="trace-steps">
          {steps.map((s, i) => (
            <li key={`${s.id}-${i}`} className={`trace-step ${s.pending ? 'pending' : s.ok ? 'ok' : 'bad'}`}>
              <span className="ts-dot" aria-hidden="true">
                {s.pending ? <span className="spinner tiny" /> : s.ok ? '✓' : '!'}
              </span>
              <div className="ts-body">
                <div className="ts-line">
                  <code className="ts-name">{s.name}</code>
                  <span className="ts-args" title={compactArgs(s.arguments)}>
                    {argsPreview(s.arguments)}
                  </span>
                  {typeof s.duration_ms === 'number' && <span className="ts-ms">{s.duration_ms} ms</span>}
                </div>
                {!s.pending && !s.ok && (
                  <div className="ts-result">
                    <AlertIcon size={13} /> {s.code ? <code>{s.code}</code> : null} {s.message || 'Failed'}
                  </div>
                )}
                {!s.pending && s.ok && s.message && <div className="ts-result ok">{s.message}</div>}
              </div>
            </li>
          ))}
        </ol>
      )}
    </div>
  )
}
