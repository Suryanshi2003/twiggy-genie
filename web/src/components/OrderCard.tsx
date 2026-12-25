import { ClockIcon } from '../icons'
import { STAGES, fmtTime, rupees, statusLabel } from '../format'
import type { OrderData } from '../types'

interface Props {
  order: OrderData
  live?: boolean
  onCancel?: (orderId: string) => void
  cancelling?: boolean
}

export default function OrderCard({ order, live, onCancel, cancelling }: Props) {
  const cancelled = order.status === 'CANCELLED'
  const idx = STAGES.indexOf(order.status)
  const stages = order.stages && order.stages.length ? order.stages : STAGES
  const timelineAt: Record<string, string> = {}
  for (const t of order.timeline || []) timelineAt[t.status] = t.at

  return (
    <div className={`order-card ${cancelled ? 'cancelled' : ''}`}>
      <div className="order-top">
        <div>
          <div className="order-rest">{order.restaurant?.name}</div>
          <div className="order-id">
            {order.order_id} · {rupees(order.total)} · {order.item_count} item{order.item_count === 1 ? '' : 's'}
          </div>
        </div>
        <div className="order-badges">
          {live && !cancelled && order.status !== 'DELIVERED' && (
            <span className="live-pill">
              <span className="live-dot" /> Live
            </span>
          )}
          <span className={`status-pill st-${order.status}`}>{statusLabel(order.status)}</span>
        </div>
      </div>

      <div className="order-items">
        {(order.items || []).map((it) => (
          <span key={it.dish_id} className="order-item-chip">
            {it.quantity}× {it.name}
          </span>
        ))}
      </div>

      {cancelled ? (
        <div className="cancelled-note">
          This order was cancelled{timelineAt.CANCELLED ? ` at ${fmtTime(timelineAt.CANCELLED)}` : ''}.
        </div>
      ) : (
        <ol className="stepper" aria-label={`Order status: ${statusLabel(order.status)}`}>
          {stages.map((stage, i) => {
            const done = idx >= 0 && i < idx
            const current = i === idx
            return (
              <li key={stage} className={`step ${done ? 'done' : ''} ${current ? 'current' : ''}`}>
                <span className="step-dot">{done ? '✓' : ''}</span>
                <span className="step-label">{statusLabel(stage)}</span>
                {current && timelineAt[stage] && <span className="step-time">{fmtTime(timelineAt[stage])}</span>}
                {done && timelineAt[stage] && <span className="step-time">{fmtTime(timelineAt[stage])}</span>}
              </li>
            )
          })}
        </ol>
      )}

      <div className="order-foot">
        <span className="order-meta">
          <ClockIcon size={14} /> ETA {order.eta_minutes} min · {order.address}
        </span>
        {order.can_cancel && onCancel && (
          <button type="button" className="btn ghost small danger" onClick={() => onCancel(order.order_id)} disabled={cancelling}>
            {cancelling ? 'Cancelling…' : 'Cancel order'}
          </button>
        )}
      </div>
    </div>
  )
}
