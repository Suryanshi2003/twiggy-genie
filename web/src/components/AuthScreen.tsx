import { useState, type FormEvent } from 'react'
import { apiFetch } from '../api'
import { ALLERGEN_OPTIONS, CITIES, DIET_OPTIONS } from '../format'
import { AlertIcon, CheckIcon, ClockIcon, LeafMark, ShieldIcon } from '../icons'
import type { Session } from '../types'

const DEMO_ACCOUNTS = [
  { label: 'Non-veg demo', hint: 'Bengaluru · budget ₹600 · has a usual order', email: 'demo@twiggy.test', password: 'twiggy123' },
  { label: 'Veg + peanut allergy', hint: 'Bengaluru · vegetarian · peanut allergy', email: 'veg@twiggy.test', password: 'twiggy123' },
]

interface Props {
  onAuth: (session: Session) => void
}

export default function AuthScreen({ onAuth }: Props) {
  const [mode, setMode] = useState<'login' | 'signup'>('login')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [name, setName] = useState('')
  const [city, setCity] = useState('Bengaluru')
  const [diet, setDiet] = useState('veg')
  const [budget, setBudget] = useState('500')
  const [address, setAddress] = useState('')
  const [allergens, setAllergens] = useState<string[]>([])
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  function toggleAllergen(value: string) {
    setAllergens((prev) => (prev.includes(value) ? prev.filter((a) => a !== value) : [...prev, value]))
  }

  async function doLogin(em: string, pw: string) {
    setError('')
    setBusy(true)
    try {
      const res = await apiFetch('/api/auth/login', { method: 'POST', body: { email: em, password: pw } })
      onAuth({ token: res.token, user: res.user })
    } catch (e: any) {
      setError(e?.message || 'Login failed.')
    } finally {
      setBusy(false)
    }
  }

  function submitLogin(ev: FormEvent) {
    ev.preventDefault()
    if (!email.trim() || !password) {
      setError('Enter your email and password.')
      return
    }
    doLogin(email.trim(), password)
  }

  async function submitSignup(ev: FormEvent) {
    ev.preventDefault()
    setError('')
    if (!email.trim() || password.length < 6) {
      setError('Enter a valid email and a password of at least 6 characters.')
      return
    }
    setBusy(true)
    try {
      const body: Record<string, unknown> = { email: email.trim(), password, name: name.trim() || undefined, diet, city, allergens }
      if (budget.trim()) body.budget = Number(budget)
      if (address.trim()) body.address = address.trim()
      const res = await apiFetch('/api/auth/signup', { method: 'POST', body })
      onAuth({ token: res.token, user: res.user })
    } catch (e: any) {
      setError(e?.message || 'Sign up failed.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="auth-page">
      <section className="auth-hero">
        <div className="auth-brand">
          <LeafMark size={36} />
          <span>Twiggy Genie</span>
        </div>
        <h1>
          Crave it. Say it.
          <br />
          <em>Genie gets it.</em>
        </h1>
        <p className="auth-sub">
          Chat your way to dinner. Twiggy Genie searches real restaurants, respects your diet, allergies and budget, and always shows you the
          bill before it places anything.
        </p>
        <ul className="auth-points">
          <li>
            <ShieldIcon size={20} />
            <div>
              <strong>Safety is code, not vibes</strong>
              <span>Diet and allergen checks run on every cart, preview and order — even if the model is talked into it.</span>
            </div>
          </li>
          <li>
            <CheckIcon size={20} />
            <div>
              <strong>Nothing ordered without a preview</strong>
              <span>Every order needs a fresh confirmation you said yes to. Above ₹2,000 it asks one more time.</span>
            </div>
          </li>
          <li>
            <ClockIcon size={20} />
            <div>
              <strong>Live tracking, right in the chat</strong>
              <span>Placed, accepted, cooking, on the way — updates land in the conversation as they happen.</span>
            </div>
          </li>
        </ul>
        <div className="auth-foot">Also on MCP — point any AI assistant at <code>/mcp</code>.</div>
      </section>

      <section className="auth-panel">
        <div className="auth-card">
          <div className="auth-tabs" role="tablist">
            <button type="button" className={mode === 'login' ? 'active' : ''} onClick={() => { setMode('login'); setError('') }}>
              Log in
            </button>
            <button type="button" className={mode === 'signup' ? 'active' : ''} onClick={() => { setMode('signup'); setError('') }}>
              Create account
            </button>
          </div>

          {mode === 'login' ? (
            <form onSubmit={submitLogin} className="auth-form">
              <label>
                Email
                <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@example.com" autoComplete="email" />
              </label>
              <label>
                Password
                <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="Your password" autoComplete="current-password" />
              </label>
              {error && (
                <div className="form-error">
                  <AlertIcon size={16} /> {error}
                </div>
              )}
              <button className="btn primary block" type="submit" disabled={busy}>
                {busy ? 'Logging in…' : 'Log in'}
              </button>
            </form>
          ) : (
            <form onSubmit={submitSignup} className="auth-form">
              <div className="grid-2">
                <label>
                  Name
                  <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Your name" autoComplete="name" />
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
              <label>
                Email
                <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@example.com" autoComplete="email" />
              </label>
              <label>
                Password
                <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="At least 6 characters" autoComplete="new-password" />
              </label>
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
                  <input type="number" min={0} value={budget} onChange={(e) => setBudget(e.target.value)} placeholder="500" />
                </label>
              </div>
              <label>
                Delivery address
                <input value={address} onChange={(e) => setAddress(e.target.value)} placeholder="e.g. Indiranagar, Bengaluru" autoComplete="street-address" />
              </label>
              <div className="field">
                <span className="field-label">Allergies (optional)</span>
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
                  <AlertIcon size={16} /> {error}
                </div>
              )}
              <button className="btn primary block" type="submit" disabled={busy}>
                {busy ? 'Creating account…' : 'Create account & start chatting'}
              </button>
            </form>
          )}

          <div className="demo-box">
            <div className="demo-title">Try a demo account</div>
            {DEMO_ACCOUNTS.map((d) => (
              <button
                key={d.email}
                type="button"
                className="demo-btn"
                disabled={busy}
                onClick={() => {
                  setEmail(d.email)
                  setPassword(d.password)
                  doLogin(d.email, d.password)
                }}
              >
                <span className="demo-name">{d.label}</span>
                <span className="demo-hint">{d.hint}</span>
              </button>
            ))}
          </div>
        </div>
      </section>
    </div>
  )
}
