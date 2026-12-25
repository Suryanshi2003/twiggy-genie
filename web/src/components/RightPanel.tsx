import { useState } from 'react'
import { apiFetch } from '../api'
import { rupees } from '../format'
import { AlertIcon, BagIcon, CartIcon, CheckIcon, CloseIcon, MinusIcon, PlusIcon, TrashIcon } from '../icons'
import OrderCard from './OrderCard'
import type { CartData, OrderData, PreviewData } from '../types'

interface Props {
  token: string
  cart: CartData | null
  orders: OrderData[]
  trackedIds: Set<string>
  cancellingIds: Set<string>
  open: boolean
  onClose: () => void
  onCartChange: (cart: CartData) => void
  onCancelOrder: (orderId: string) => void
  onOrderPlaced: (order: OrderData) => void
}

export default function RightPanel({ token, cart, orders, trackedIds, cancellingIds, open, onClose, onCartChange, onCancelOrder, onOrderPlaced }: Props) {
  const [cartError, setCartError] = useState('')
  const [cartBusy, setCartBusy] = useState<string | null>(null)
  const [preview, setPreview] = useState<PreviewData | null>(null)
  const [previewBusy, setPreviewBusy] = useState(false)
  const [modalError, setModalError] = useState('')

  const items = cart?.items || []
  const empty = items.length === 0

  async function mutateCart(key: string, fn: () => Promise<CartData>) {
    setCartBusy(key)
    setCartError('')
    try {
      const updated = await fn()
      onCartChange(updated)
    } catch (e: any) {
      setCartError(e?.message || 'Could not update the cart.')
    } finally {
      setCartBusy(null)
    }
  }

  function changeQty(dishId: string, delta: number) {
    mutateCart(`${dishId}:${delta}`, () => apiFetch('/api/cart/items', { method: 'POST', token, body: { dish_id: dishId, quantity: delta } }))
  }

  function removeLine(dishId: string) {
    mutateCart(`${dishId}:rm`, () => apiFetch(`/api/cart/items/${encodeURIComponent(dishId)}`, { method: 'DELETE', token }))
  }

  function clearCart() {
    mutateCart('clear', () => apiFetch('/api/cart', { method: 'DELETE', token }))
  }

  async function openPreview() {
    setPreviewBusy(true)
    setCartError('')
    try {
      const res: PreviewData = await apiFetch('/api/orders/preview', { method: 'POST', token, body: {} })
      setPreview(res)
      setModalError('')
    } catch (e: any) {
      setCartError(e?.message || 'Could not preview the order.')
    } finally {
      setPreviewBusy(false)
    }
  }

  async function acknowledgeHighValue() {
    if (!preview) return
    setPreviewBusy(true)
    setModalError('')
    try {
      const res: PreviewData = await apiFetch('/api/orders/preview', { method: 'POST', token, body: { acknowledge_high_value: true } })
      setPreview(res)
    } catch (e: any) {
      setModalError(e?.message || 'Could not refresh the preview.')
    } finally {
      setPreviewBusy(false)
    }
  }

  async function placeFromModal() {
    if (!preview) return
    setPreviewBusy(true)
    setModalError('')
    try {
      const order: OrderData = await apiFetch('/api/orders', { method: 'POST', token, body: { confirmation_id: preview.confirmation_id } })
      setPreview(null)
      onOrderPlaced(order)
    } catch (e: any) {
      setModalError(e?.message || 'Could not place the order.')
    } finally {
      setPreviewBusy(false)
    }
  }

  return (
    <aside className={`right-panel ${open ? 'open' : ''}`}>
      <div className="panel-mobile-head">
        <span>Cart &amp; orders</span>
        <button type="button" className="icon-btn" onClick={onClose} aria-label="Close cart and orders">
          <CloseIcon />
        </button>
      </div>

      <section className="panel-card cart-card">
        <div className="panel-head">
          <h3>
            <CartIcon size={17} /> Your cart
          </h3>
          {!empty && (
            <button type="button" className="link-btn" onClick={clearCart} disabled={cartBusy === 'clear'}>
              Clear
            </button>
          )}
        </div>

        {empty ? (
          <div className="empty-cart">
            <p>Your cart is empty.</p>
            <span>Ask Genie to add something — whatever it adds shows up here.</span>
          </div>
        ) : (
          <>
            {cart?.restaurant && (
              <div className="cart-rest">
                <span>{cart.restaurant.name}</span>
                {cart.eta_minutes != null && <span className="cart-eta">{cart.eta_minutes} min</span>}
              </div>
            )}
            <ul className="cart-items">
              {items.map((it) => (
                <li key={it.dish_id} className="cart-item">
                  <div className="ci-main">
                    <div className="ci-name">
                      <span className={`veg-dot ${it.veg_type === 'veg' ? 'veg' : it.veg_type === 'egg' ? 'egg' : 'nonveg'}`} title={it.veg_type === 'veg' ? 'Vegetarian' : it.veg_type === 'egg' ? 'Contains egg' : 'Non-vegetarian'} />
                      {it.name}
                    </div>
                    <div className="ci-sub">
                      {rupees(it.unit_price)} each{it.allergens.length ? ` · contains ${it.allergens.join(', ').replace(/_/g, ' ')}` : ''}
                    </div>
                  </div>
                  <div className="qty-stepper">
                    <button type="button" className="icon-btn tiny" onClick={() => changeQty(it.dish_id, -1)} disabled={cartBusy !== null} aria-label={`Reduce ${it.name}`}>
                      <MinusIcon size={13} />
                    </button>
                    <span className="qty-val">{it.quantity}</span>
                    <button type="button" className="icon-btn tiny" onClick={() => changeQty(it.dish_id, 1)} disabled={cartBusy !== null} aria-label={`Add another ${it.name}`}>
                      <PlusIcon size={13} />
                    </button>
                  </div>
                  <div className="ci-line">{rupees(it.line_total)}</div>
                  <button type="button" className="icon-btn tiny ci-remove" onClick={() => removeLine(it.dish_id)} disabled={cartBusy !== null} aria-label={`Remove ${it.name}`}>
                    <TrashIcon size={14} />
                  </button>
                </li>
              ))}
            </ul>

            {(cart?.warnings || []).map((w, i) => (
              <div key={i} className="cart-warning">
                <AlertIcon size={14} /> {w}
              </div>
            ))}

            <div className="cart-totals">
              <div>
                <span>Subtotal</span>
                <span>{rupees(cart?.subtotal)}</span>
              </div>
              <div>
                <span>Delivery</span>
                <span>Free</span>
              </div>
              <div className="grand">
                <span>Total</span>
                <span>{rupees(cart?.total)}</span>
              </div>
            </div>

            <button type="button" className="btn primary block" onClick={openPreview} disabled={previewBusy || cartBusy !== null}>
              <BagIcon size={16} /> {previewBusy ? 'Building preview…' : 'Preview & place order'}
            </button>
          </>
        )}

        {cartError && (
          <div className="form-error">
            <AlertIcon size={15} /> {cartError}
          </div>
        )}
      </section>

      <section className="panel-card orders-card">
        <div className="panel-head">
          <h3>
            <BagIcon size={17} /> Orders
          </h3>
          {orders.length > 0 && <span className="panel-count">{orders.length}</span>}
        </div>
        {orders.length === 0 ? (
          <div className="empty-cart">
            <p>No orders yet.</p>
            <span>Once you place one, you can track it live here and in the chat.</span>
          </div>
        ) : (
          <div className="orders-list">
            {orders.map((o) => (
              <OrderCard key={o.order_id} order={o} live={trackedIds.has(o.order_id)} onCancel={onCancelOrder} cancelling={cancellingIds.has(o.order_id)} />
            ))}
          </div>
        )}
      </section>

      {preview && (
        <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Confirm your order" onClick={() => !previewBusy && setPreview(null)}>
          <div className="modal preview-modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <div>
                <div className="preview-kicker">Order preview</div>
                <h3>{preview.restaurant?.name}</h3>
              </div>
              <button type="button" className="icon-btn" onClick={() => setPreview(null)} disabled={previewBusy} aria-label="Close preview">
                <CloseIcon />
              </button>
            </div>

            <ul className="preview-items">
              {preview.items.map((it) => (
                <li key={it.dish_id}>
                  <span className="pi-qty">{it.quantity}×</span>
                  <span className="pi-name">{it.name}</span>
                  <span className="pi-line">{rupees(it.line_total)}</span>
                </li>
              ))}
            </ul>
            <div className="modal-totals">
              <div>
                <span>Subtotal</span>
                <span>{rupees(preview.subtotal)}</span>
              </div>
              <div className="grand">
                <span>Total</span>
                <span>{rupees(preview.total)}</span>
              </div>
              <div className="muted-row">
                <span>Arrives in about {preview.eta_minutes} min</span>
                {preview.budget != null && <span className={preview.over_budget ? 'warn-text' : 'ok-text'}>{preview.over_budget ? `Over your ${rupees(preview.budget)} budget` : `Within your ${rupees(preview.budget)} budget`}</span>}
              </div>
            </div>

            {preview.requires_extra_confirmation ? (
              <div className="preview-warn high">
                <AlertIcon size={16} />
                <span>
                  This order is above {rupees(preview.high_value_limit)}. Confirm the higher amount to get a fresh confirmation, then place it.
                </span>
              </div>
            ) : (
              <div className="preview-message">{preview.message}</div>
            )}
            {preview.high_value_acknowledged && !preview.requires_extra_confirmation && (
              <div className="preview-warn ok">
                <CheckIcon size={16} /> Higher amount acknowledged.
              </div>
            )}
            {modalError && (
              <div className="form-error">
                <AlertIcon size={15} /> {modalError}
              </div>
            )}

            <div className="modal-actions">
              <button type="button" className="btn ghost" onClick={() => setPreview(null)} disabled={previewBusy}>
                Not yet
              </button>
              {preview.requires_extra_confirmation ? (
                <button type="button" className="btn warn" onClick={acknowledgeHighValue} disabled={previewBusy}>
                  {previewBusy ? 'Confirming…' : `I understand, it's ${rupees(preview.total)}`}
                </button>
              ) : (
                <button type="button" className="btn primary" onClick={placeFromModal} disabled={previewBusy}>
                  <CheckIcon size={16} /> {previewBusy ? 'Placing…' : `Place order · ${rupees(preview.total)}`}
                </button>
              )}
            </div>
            <div className="modal-foot">Confirmation is single-use and expires in {Math.round(preview.expires_in_seconds / 60) || 1} min.</div>
          </div>
        </div>
      )}
    </aside>
  )
}
