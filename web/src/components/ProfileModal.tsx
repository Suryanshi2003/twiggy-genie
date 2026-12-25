import { useState, type FormEvent } from 'react'
import { apiFetch } from '../api'
import { ALLERGEN_OPTIONS, CITIES, DIET_OPTIONS } from '../format'
import { AlertIcon, CloseIcon } from '../icons'
import type { User } from '../types'

interface Props {
  user: User
  token: string
  onClose: () => void
  onSaved: (user: User) => void
}

export default function ProfileModal({ user, token, onClose, onSaved }: Props) {
  const [name, setName] = useState(user.name || '')
  const [city, setCity] = useState(user.city)
  const [diet, setDiet] = useState(user.diet)
  const [budget, setBudget] = useState(user.budget != null ? String(user.budget) : '')
  const [address, setAddress] = useState(user.address || '')
  const [allergens, setAllergens] = useState<string[]>([...user.allergens])
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  function toggleAllergen(value: string) {
    setAllergens((prev) => (prev.includes(value) ? prev.filter((a) => a !== value) : [...prev, value]))
  }

  async function save(ev: FormEvent) {
    ev.preventDefault()
    setError('')
    setBusy(true)
    try {
      const body: Record<string, unknown> = {
        name: name.trim() || null,
        city,
        diet,
        allergens,
        address: address.trim() || null,
        budget: budget.trim() === '' ? null : Number(budget),
      }
      const updated: User = await apiFetch('/api/me', { method: 'PUT', token, body })
      onSaved(updated)
    } catch (e: any) {
      setError(e?.message || 'Could not save your profile.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Edit profile" onClick={() => !busy && onClose()}>
      <form className="modal profile-modal" onSubmit={save} onClick={(e) => e.stopPropagation()}>
        <div className="modal-head">
          <div>
            <div className="preview-kicker">Your preferences</div>
            <h3>Edit profile</h3>
          </div>
          <button type="button" className="icon-btn" onClick={onClose} disabled={busy} aria-label="Close profile">
            <CloseIcon />
          </button>
        </div>

        <p className="modal-note">
          Genie reads your diet, allergies, city and budget on every reply, and the safety checks use them too. Changes apply immediately, even to things
          already in your cart.
        </p>

        <div className="grid-2">
          <label>
            Name
            <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Your name" />
          </label>
          <label>
            City
            <select value={city} onChange={(e) => setCity(e.target.value)}>
              {CITIES.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </label>
        </div>

        <div className="grid-2">
          <label>
            Diet
            <select value={diet} onChange={(e) => setDiet(e.target.value)}>
              {DIET_OPTIONS.map((d) => (
                <option key={d.value} value={d.value}>
                  {d.label}
                </option>
              ))}
            </select>
          </label>
          <label>
            Per-order budget (₹)
            <input type="number" min={0} value={budget} onChange={(e) => setBudget(e.target.value)} placeholder="No limit" />
          </label>
        </div>

        <label>
          Delivery address
          <input value={address} onChange={(e) => setAddress(e.target.value)} placeholder="e.g. Indiranagar, Bengaluru" />
        </label>

        <div className="field">
          <span className="field-label">Allergies — Genie never adds these, and code blocks them at checkout</span>
          <div className="chip-row">
            {ALLERGEN_OPTIONS.map((a) => (
              <button
                key={a.value}
                type="button"
                className={`chip toggle ${allergens.includes(a.value) ? 'on danger' : ''}`}
                onClick={() => toggleAllergen(a.value)}
                aria-pressed={allergens.includes(a.value)}
              >
                {a.label}
              </button>
            ))}
          </div>
        </div>

        {error && (
          <div className="form-error">
            <AlertIcon size={15} /> {error}
          </div>
        )}

        <div className="modal-actions">
          <button type="button" className="btn ghost" onClick={onClose} disabled={busy}>
            Cancel
          </button>
          <button type="submit" className="btn primary" disabled={busy}>
            {busy ? 'Saving…' : 'Save profile'}
          </button>
        </div>
      </form>
    </div>
  )
}
