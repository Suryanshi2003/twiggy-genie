import { useEffect, useRef, useState, type KeyboardEvent, type RefObject } from 'react'
import { RichText as RichTextLazy, allergenLabel, dietLabel, rupees } from '../format'
import { AlertIcon, CartIcon, LeafMark, MenuIcon, MicIcon, MuteIcon, SendIcon, ShieldIcon, SparkIcon, SpeakerIcon, StopIcon } from '../icons'
import OrderCard from './OrderCard'
import PreviewCard from './PreviewCard'
import ToolTrace from './ToolTrace'
import type { ChatMessage, Suggestion, User } from '../types'

interface Props {
  user: User
  messages: ChatMessage[]
  streaming: boolean
  suggestions: Suggestion[]
  trackedIds: Set<string>
  cancellingIds: Set<string>
  cartCount: number
  draft: string
  setDraft: (text: string) => void
  onSend: (text: string) => void
  onStop: () => void
  onCancelOrder: (orderId: string) => void
  onOpenSidebar: () => void
  onOpenPanel: () => void
  onOpenProfile: () => void
  onNewChat: () => void
}

const FALLBACK_SUGGESTIONS: Suggestion[] = [
  { kind: 'example', label: 'Spicy under ₹300', prompt: 'Order something spicy under ₹300 that arrives in 30 minutes' },
  { kind: 'example', label: 'Light dinner', prompt: 'Plan a light dinner for tonight under ₹350' },
  { kind: 'example', label: 'Hinglish: kuch spicy', prompt: 'Mujhe kuch spicy khana hai under ₹300, jaldi aaye' },
]

function stripForSpeech(text: string): string {
  return text
    .replace(/[*`#_]/g, '')
    .replace(/₹\s?/g, ' rupees ')
    .replace(/×/g, ' x ')
    .replace(/\s+/g, ' ')
    .trim()
}

function SpeakButton({ text }: { text: string }) {
  const [speaking, setSpeaking] = useState(false)
  const supported = typeof window !== 'undefined' && 'speechSynthesis' in window
  useEffect(() => {
    return () => {
      if (speaking && supported) window.speechSynthesis.cancel()
    }
  }, [speaking, supported])
  if (!supported) return null
  const toggle = () => {
    const synth = window.speechSynthesis
    if (speaking) {
      synth.cancel()
      setSpeaking(false)
      return
    }
    synth.cancel()
    const utterance = new SpeechSynthesisUtterance(stripForSpeech(text))
    utterance.lang = 'en-IN'
    utterance.rate = 1.04
    utterance.onend = () => setSpeaking(false)
    utterance.onerror = () => setSpeaking(false)
    setSpeaking(true)
    synth.speak(utterance)
  }
  return (
    <button type="button" className={`msg-action ${speaking ? 'on' : ''}`} onClick={toggle} title={speaking ? 'Stop reading aloud' : 'Read this reply aloud'}>
      {speaking ? <MuteIcon size={14} /> : <SpeakerIcon size={14} />}
      <span>{speaking ? 'Stop' : 'Read aloud'}</span>
    </button>
  )
}

interface BubbleProps {
  message: ChatMessage
  interactive: boolean
  busy: boolean
  trackedIds: Set<string>
  cancellingIds: Set<string>
  onSend: (text: string) => void
  onCancelOrder: (orderId: string) => void
  onEdit: () => void
}

function MessageBubble({ message: m, interactive, busy, trackedIds, cancellingIds, onSend, onCancelOrder, onEdit }: BubbleProps) {
  if (m.role === 'user') {
    return (
      <div className="msg user">
        <div className="bubble user-bubble">{m.text}</div>
      </div>
    )
  }

  if (m.role === 'system') {
    return (
      <div className="msg system">
        <div className="system-pill">
          <span className="system-dot" />
          <span>{m.text}</span>
        </div>
        {(m.orders || []).map((o) => (
          <OrderCard key={o.order_id} order={o} live={trackedIds.has(o.order_id)} onCancel={onCancelOrder} cancelling={cancellingIds.has(o.order_id)} />
        ))}
        {m.error && (
          <div className="msg-error">
            <AlertIcon size={16} />
            <span>
              {m.error.code ? <code>{m.error.code}</code> : null} {m.error.message}
            </span>
          </div>
        )}
      </div>
    )
  }

  const steps = m.steps || []
  const guardrails = m.guardrails || []
  const previews = m.previews || []
  const orders = m.orders || []
  const text = m.text || ''
  const showTyping = m.live && !text && !previews.length && !orders.length

  return (
    <div className="msg assistant">
      <div className="msg-avatar">
        <LeafMark size={26} />
      </div>
      <div className="msg-body">
        {steps.length > 0 && <ToolTrace steps={steps} defaultOpen={Boolean(m.live)} />}

        {guardrails.map((g, i) => (
          <div key={i} className="guardrail-note">
            <ShieldIcon size={16} />
            <div>
              <strong>Guardrail blocked {g.tool}</strong>
              <span>
                <code>{g.code}</code> — {g.message}
              </span>
            </div>
          </div>
        ))}

        {text && (
          <div className="bubble assistant-bubble">
            <RichTextLazy text={text} />
            {m.live && <span className="caret" aria-hidden="true" />}
          </div>
        )}
        {showTyping && (
          <div className="bubble assistant-bubble typing" aria-label="Genie is typing">
            <span />
            <span />
            <span />
          </div>
        )}

        {previews.map((p, i) => (
          <PreviewCard
            key={p.confirmation_id || i}
            preview={p}
            interactive={interactive && i === previews.length - 1 && orders.length === 0}
            busy={busy}
            onConfirm={onSend}
            onEdit={onEdit}
          />
        ))}

        {orders.map((o) => (
          <OrderCard key={o.order_id} order={o} live={trackedIds.has(o.order_id)} onCancel={onCancelOrder} cancelling={cancellingIds.has(o.order_id)} />
        ))}

        {m.error && (
          <div className="msg-error">
            <AlertIcon size={16} />
            <span>
              {m.error.code ? <code>{m.error.code}</code> : null} {m.error.message}
            </span>
          </div>
        )}

        {!m.live && (m.usage || text) && (
          <div className="msg-meta">
            {m.usage && (
              <span className="usage">
                {m.usage.tool_calls} tool call{m.usage.tool_calls === 1 ? '' : 's'} · {m.usage.total_tokens.toLocaleString('en-IN')} tokens · ${Number(m.usage.cost_usd || 0).toFixed(4)}
              </span>
            )}
            {text && <SpeakButton text={text} />}
          </div>
        )}
      </div>
    </div>
  )
}


export default function ChatView({
  user,
  messages,
  streaming,
  suggestions,
  trackedIds,
  cancellingIds,
  cartCount,
  draft,
  setDraft,
  onSend,
  onStop,
  onCancelOrder,
  onOpenSidebar,
  onOpenPanel,
  onOpenProfile,
  onNewChat,
}: Props) {
  const scrollRef = useRef<HTMLDivElement>(null)
  const stickRef = useRef(true)
  const textareaRef: RefObject<HTMLTextAreaElement> = useRef<HTMLTextAreaElement>(null)
  const [listening, setListening] = useState(false)
  const recognitionRef = useRef<any>(null)
  const draftBaseRef = useRef('')

  const SpeechRecognition = typeof window !== 'undefined' ? (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition : null
  const voiceSupported = Boolean(SpeechRecognition)

  useEffect(() => {
    const el = scrollRef.current
    if (el && stickRef.current) el.scrollTop = el.scrollHeight
  }, [messages, streaming])

  useEffect(() => {
    const el = textareaRef.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, 150)}px`
  }, [draft])

  useEffect(() => {
    return () => {
      try {
        recognitionRef.current?.stop()
      } catch {
        // ignore
      }
    }
  }, [])

  function handleScroll() {
    const el = scrollRef.current
    if (!el) return
    stickRef.current = el.scrollHeight - el.scrollTop - el.clientHeight < 140
  }

  function send(text?: string) {
    const value = (text ?? draft).trim()
    if (!value || streaming) return
    onSend(value)
    if (text === undefined) setDraft('')
    stickRef.current = true
  }

  function onKeyDown(ev: KeyboardEvent<HTMLTextAreaElement>) {
    if (ev.key === 'Enter' && !ev.shiftKey) {
      ev.preventDefault()
      send()
    }
  }

  function toggleVoice() {
    if (!voiceSupported) return
    if (listening) {
      recognitionRef.current?.stop()
      return
    }
    const rec = new SpeechRecognition()
    rec.lang = 'en-IN'
    rec.interimResults = true
    rec.continuous = false
    draftBaseRef.current = draft.trim()
    rec.onresult = (ev: any) => {
      let transcript = ''
      for (let i = ev.resultIndex; i < ev.results.length; i++) transcript += ev.results[i][0].transcript
      const base = draftBaseRef.current
      setDraft((base ? base + ' ' : '') + transcript.trim())
    }
    rec.onend = () => setListening(false)
    rec.onerror = () => setListening(false)
    recognitionRef.current = rec
    setListening(true)
    try {
      rec.start()
    } catch {
      setListening(false)
    }
  }

  function focusComposer() {
    textareaRef.current?.focus()
  }

  const hasMessages = messages.length > 0
  const chips = suggestions.length ? suggestions : FALLBACK_SUGGESTIONS
  let lastAssistantIndex = -1
  for (let i = messages.length - 1; i >= 0; i--) {
    if (messages[i].role === 'assistant') {
      lastAssistantIndex = i
      break
    }
    if (messages[i].role === 'user') break
  }

  return (
    <main className="chat">
      <header className="chat-head">
        <button type="button" className="icon-btn mobile-only" onClick={onOpenSidebar} aria-label="Open chats">
          <MenuIcon />
        </button>
        <div className="chat-title">
          <h2>Genie</h2>
          <div className="chat-sub">
            <span className="mini-chip">{dietLabel(user.diet)}</span>
            <span className="mini-chip">{user.city}</span>
            {user.budget != null && <span className="mini-chip">budget {rupees(user.budget)}</span>}
            {user.allergens.map((a) => (
              <span key={a} className="mini-chip danger">
                no {allergenLabel(a).toLowerCase()}
              </span>
            ))}
          </div>
        </div>
        <div className="chat-head-actions">
          <button type="button" className="icon-btn mobile-only" onClick={onOpenProfile} aria-label="Profile">
            <span className="avatar tiny">{(user.name || user.email || 'G').slice(0, 1).toUpperCase()}</span>
          </button>
          <button type="button" className="btn ghost small panel-toggle" onClick={onOpenPanel}>
            <CartIcon size={16} /> Cart{cartCount > 0 ? <span className="badge">{cartCount}</span> : null}
          </button>
        </div>
      </header>

      <div className="chat-scroll" ref={scrollRef} onScroll={handleScroll}>
        {!hasMessages ? (
          <div className="welcome">
            <div className="welcome-mark">
              <LeafMark size={52} />
            </div>
            <h1>
              {user.name ? `Hey ${user.name.split(' ')[0]}, what` : 'What'} are you craving?
            </h1>
            <p>
              Tell Genie what you feel like eating. It searches real restaurants near you, filters out anything that clashes with your diet or
              allergies, and shows you the full bill before placing anything.
            </p>
            <div className="suggest-row">
              {chips.map((s, i) => (
                <button key={`${s.kind}-${i}`} type="button" className="suggest-chip" onClick={() => send(s.prompt)} disabled={streaming}>
                  <SparkIcon size={14} /> {s.label}
                </button>
              ))}
            </div>
            <div className="welcome-tips">
              <div className="tip">
                <ShieldIcon size={16} /> Diet and allergy rules are enforced in code — Genie can't order something unsafe even if asked.
              </div>
              <div className="tip">
                <CartIcon size={16} /> Every order is previewed first. Nothing is placed until you say yes.
              </div>
            </div>
          </div>
        ) : (
          <div className="messages">
            {messages.map((m, i) => (
              <MessageBubble
                key={m.id}
                message={m}
                interactive={i === lastAssistantIndex && !streaming}
                busy={streaming}
                trackedIds={trackedIds}
                cancellingIds={cancellingIds}
                onSend={(text) => send(text)}
                onCancelOrder={onCancelOrder}
                onEdit={focusComposer}
              />
            ))}
          </div>
        )}
      </div>

      <div className="composer-wrap">
        <div className="composer">
          <textarea
            ref={textareaRef}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={onKeyDown}
            rows={1}
            placeholder={streaming ? 'Genie is replying…' : 'Craving something? Ask Genie…'}
            disabled={streaming}
            aria-label="Message Genie"
          />
          {voiceSupported && (
            <button type="button" className={`icon-btn mic ${listening ? 'listening' : ''}`} onClick={toggleVoice} title={listening ? 'Stop listening' : 'Speak your order'} aria-label="Speak your order" disabled={streaming}>
              <MicIcon size={19} />
            </button>
          )}
          {streaming ? (
            <button type="button" className="send-btn stop" onClick={onStop} title="Stop reply" aria-label="Stop reply">
              <StopIcon size={18} />
            </button>
          ) : (
            <button type="button" className="send-btn" onClick={() => send()} disabled={!draft.trim()} title="Send" aria-label="Send message">
              <SendIcon size={18} />
            </button>
          )}
        </div>
        <div className="composer-hint">
          {listening ? 'Listening… speak in English or Hinglish.' : 'Enter to send · Shift+Enter for a new line'}
          {hasMessages && (
            <button type="button" className="link-btn" onClick={onNewChat} disabled={streaming}>
              Start a new chat
            </button>
          )}
        </div>
      </div>
    </main>
  )
}
