import { useEffect, useState } from 'react'
import { AlertIcon, CheckIcon } from '../icons'
import { rupees } from '../format'
import type { PreviewData } from '../types'

interface Props {
  preview: PreviewData
  interactive: boolean
  busy?: boolean
  onConfirm: (reply: string) => void
  onEdit?: () => void
}

export const REPLY_YES = 'Yes, please place the order.'
export const REPLY_HIGH_VALUE_YES = 'Yes, I confirm the higher amount. Please go ahead and place the order.'

export default function PreviewCard({ preview, interactive, busy, onConfirm, onEdit }: Props) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (!interactive) return
    const t = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(t)
  }, [interactive])

  const expiresAt = new Date(preview.expires_at).getTime()
  const remaining = Number.isNaN(expiresAt) ? preview.expires_in_seconds : Math.max(0, Math.round((expiresAt - now) / 1000))
  const expired = interactive && remaining <= 0
  const mm = Math.floor(remaining / 60)
  const ss = String(remaining % 60).padStart(2, '0')

  return (
    <div className={`preview-card ${preview.requires_extra_confirmation ? 'high-value' : ''}`}>
      <div className="preview-head">
        <div>
          <div className="preview-kicker">Order preview</div>
          <div className="preview-rest">{preview.restaurant?.name}</div>
        </div>
        <div className="preview-total">
          <div className="preview-amount">{rupees(preview.total)}</div>
          <div className="preview-eta">{preview.eta_minutes} min ETA</div>
        </div>
      </div>

      <ul className="preview-items">
        {(preview.items || []).map((it) => (
          <li key={it.dish_id}>
            <span className="pi-qty">{it.quantity}×</span>
            <span className="pi-name">{it.name}</span>
            <span className="pi-line">{rupees(it.line_total)}</span>
          </li>
        ))}
      </ul>

      <div className="preview-row">
        <span>
          {preview.item_count} item{preview.item_count === 1 ? '' : 's'} · Subtotal {rupees(preview.subtotal)}
        </span>
        {preview.budget != null && <span className={preview.over_budget ? 'warn-text' : 'ok-text'}>{preview.over_budget ? `Over your ${rupees(preview.budget)} budget` : `Within your ${rupees(preview.budget)} budget`}</span>}
      </div>

      {preview.requires_extra_confirmation && (
        <div className="preview-warn high">
          <AlertIcon size={16} />
          <span>
            This is above {rupees(preview.high_value_limit)}. Twiggy needs you to confirm the higher amount explicitly before placing it.
          </span>
        </div>
      )}
      {preview.message && !preview.requires_extra_confirmation && <div className="preview-message">{preview.message}</div>}

      <div className="preview-foot">
        <span className="preview-expiry">{expired ? 'This preview has expired — ask Genie for a fresh one.' : `Confirmation valid for ${mm}:${ss}`}</span>
        {interactive && !expired && (
          <div className="preview-actions">
            {onEdit && (
              <button type="button" className="btn ghost small" onClick={onEdit} disabled={busy}>
                Change something
              </button>
            )}
            <button
              type="button"
              className={`btn small ${preview.requires_extra_confirmation ? 'warn' : 'primary'}`}
              onClick={() => onConfirm(preview.requires_extra_confirmation ? REPLY_HIGH_VALUE_YES : REPLY_YES)}
              disabled={busy}
            >
              <CheckIcon size={15} /> {preview.requires_extra_confirmation ? 'Yes, confirm the higher amount' : 'Yes, place the order'}
            </button>
          </div>
        )}
      </div>
    </div>
  )
}
