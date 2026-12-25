import { useEffect, useRef, useState } from 'react'
import { ApiError, apiFetch, streamChat, streamOrderEvents } from './api'
import AuthScreen from './components/AuthScreen'
import ChatView from './components/ChatView'
import ProfileModal from './components/ProfileModal'
import RightPanel from './components/RightPanel'
import Sidebar from './components/Sidebar'
import { statusLabel } from './format'
import type { CartData, ChatMessage, ConversationSummary, OrderData, Preferences, PreviewData, Session, TraceStep, User } from './types'

const STORAGE_KEY = 'twiggy.session'

let counter = 0
function uid(): string {
  counter += 1
  return `m${Date.now().toString(36)}-${counter}`
}

const EMPTY_CART: CartData = {
  restaurant: null,
  items: [],
  item_count: 0,
  subtotal: 0,
  total: 0,
  eta_minutes: null,
  fingerprint: '',
  warnings: [],
}

function loadSession(): Session | null {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw)
    if (parsed && typeof parsed.token === 'string' && parsed.user) return parsed as Session
  } catch {
    // ignore broken storage
  }
  return null
}

function mergeOrder(list: OrderData[], order: OrderData): OrderData[] {
  const idx = list.findIndex((o) => o.order_id === order.order_id)
  if (idx >= 0) {
    const next = [...list]
    next[idx] = order
    return next
  }
  return [order, ...list]
}

export default function App() {
  const [session, setSessionState] = useState<Session | null>(loadSession)
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [activeConvoId, setActiveConvoId] = useState<string | null>(null)
  const [conversations, setConversations] = useState<ConversationSummary[]>([])
  const [cart, setCart] = useState<CartData>(EMPTY_CART)
  const [orders, setOrders] = useState<OrderData[]>([])
  const [preferences, setPreferences] = useState<Preferences | null>(null)
  const [streaming, setStreaming] = useState(false)
  const [draft, setDraft] = useState('')
  const [trackedIds, setTrackedIds] = useState<Set<string>>(new Set())
  const [cancellingIds, setCancellingIds] = useState<Set<string>>(new Set())
  const [profileOpen, setProfileOpen] = useState(false)
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [panelOpen, setPanelOpen] = useState(false)
  const [banner, setBanner] = useState('')

  const sessionRef = useRef<Session | null>(session)
  sessionRef.current = session
  const convoRef = useRef<string | null>(null)
  const streamingRef = useRef(false)
  const chatAbortRef = useRef<AbortController | null>(null)
  const trackersRef = useRef<Map<string, AbortController>>(new Map())
  const orderStatusRef = useRef<Map<string, string>>(new Map())
  const bannerTimerRef = useRef<number | null>(null)

  function applySession(next: Session | null) {
    setSessionState(next)
    try {
      if (next) localStorage.setItem(STORAGE_KEY, JSON.stringify(next))
      else localStorage.removeItem(STORAGE_KEY)
    } catch {
      // storage may be unavailable in private mode; session still lives in memory
    }
  }

  function showBanner(text: string) {
    setBanner(text)
    if (bannerTimerRef.current) window.clearTimeout(bannerTimerRef.current)
    bannerTimerRef.current = window.setTimeout(() => setBanner(''), 6000)
  }

  function stopAllTrackers() {
    for (const ctrl of trackersRef.current.values()) ctrl.abort()
    trackersRef.current.clear()
    setTrackedIds(new Set())
  }

  function resetState() {
    stopAllTrackers()
    orderStatusRef.current.clear()
    convoRef.current = null
    streamingRef.current = false
    setMessages([])
    setActiveConvoId(null)
    setConversations([])
    setCart(EMPTY_CART)
    setOrders([])
    setPreferences(null)
    setDraft('')
    setStreaming(false)
    setProfileOpen(false)
    setSidebarOpen(false)
    setPanelOpen(false)
  }

  function logout() {
    const s = sessionRef.current
    chatAbortRef.current?.abort()
    if (s) apiFetch('/api/auth/logout', { method: 'POST', token: s.token }).catch(() => undefined)
    applySession(null)
    resetState()
  }

  function handleAuthError(e: unknown) {
    if (e instanceof ApiError && e.status === 401) {
      applySession(null)
      resetState()
    }
  }

  async function refreshCart(token: string) {
    try {
      setCart(await apiFetch<CartData>('/api/cart', { token }))
    } catch (e) {
      handleAuthError(e)
    }
  }

  async function refreshPreferences(token: string) {
    try {
      setPreferences(await apiFetch<Preferences>('/api/me/preferences', { token }))
    } catch (e) {
      handleAuthError(e)
    }
  }

  async function refreshConversations(token: string) {
    try {
      const res = await apiFetch('/api/conversations', { token })
      setConversations(res.conversations || [])
    } catch (e) {
      handleAuthError(e)
    }
  }

  function pushOrderNotice(order: OrderData) {
    const restaurant = order.restaurant?.name || 'your restaurant'
    const text =
      order.status === 'CANCELLED'
        ? `Order ${order.order_id} from ${restaurant} was cancelled`
        : `Order ${order.order_id} from ${restaurant} is now ${statusLabel(order.status).toLowerCase()}`
    setMessages((prev) => [...prev, { id: uid(), role: 'system', kind: 'order-update', text }])
  }

  function applyOrderUpdate(order: OrderData) {
    const prevStatus = orderStatusRef.current.get(order.order_id)
    orderStatusRef.current.set(order.order_id, order.status)
    setOrders((prev) => mergeOrder(prev, order))
    setMessages((prev) =>
      prev.map((m) =>
        m.orders && m.orders.some((o) => o.order_id === order.order_id)
          ? { ...m, orders: m.orders.map((o) => (o.order_id === order.order_id ? order : o)) }
          : m,
      ),
    )
    if (prevStatus && prevStatus !== order.status) pushOrderNotice(order)
    if (order.status === 'DELIVERED' || order.status === 'CANCELLED') {
      const ctrl = trackersRef.current.get(order.order_id)
      if (ctrl) {
        trackersRef.current.delete(order.order_id)
        ctrl.abort()
      }
      setTrackedIds((prev) => {
        if (!prev.has(order.order_id)) return prev
        const next = new Set(prev)
        next.delete(order.order_id)
        return next
      })
    }
  }

  function trackOrder(token: string, orderId: string) {
    if (trackersRef.current.has(orderId)) return
    const ctrl = new AbortController()
    trackersRef.current.set(orderId, ctrl)
    setTrackedIds((prev) => {
      if (prev.has(orderId)) return prev
      const next = new Set(prev)
      next.add(orderId)
      return next
    })
    streamOrderEvents(
      token,
      orderId,
      (event, data) => {
        if (event === 'order_update' && data?.order_id) applyOrderUpdate(data as OrderData)
      },
      ctrl.signal,
    )
      .catch((e: any) => {
        if (e?.name !== 'AbortError') console.warn('order tracker stopped:', e?.message || e)
      })
      .finally(() => {
        if (trackersRef.current.get(orderId) === ctrl) {
          trackersRef.current.delete(orderId)
          setTrackedIds((prev) => {
            if (!prev.has(orderId)) return prev
            const next = new Set(prev)
            next.delete(orderId)
            return next
          })
        }
      })
  }

  async function refreshOrders(token: string) {
    try {
      const res = await apiFetch('/api/orders?limit=10', { token })
      const list: OrderData[] = res.orders || []
      setOrders(list)
      for (const o of list) {
        if (!orderStatusRef.current.has(o.order_id)) orderStatusRef.current.set(o.order_id, o.status)
        if (o.status !== 'DELIVERED' && o.status !== 'CANCELLED') trackOrder(token, o.order_id)
      }
    } catch (e) {
      handleAuthError(e)
    }
  }

  // Load everything the shell needs whenever a (possibly new) session token appears.
  useEffect(() => {
    const token = session?.token
    if (!token) return
    let cancelled = false
    ;(async () => {
      const [me, cartRes, ordersRes, prefs, convos] = await Promise.allSettled([
        apiFetch<User>('/api/me', { token }),
        apiFetch<CartData>('/api/cart', { token }),
        apiFetch('/api/orders?limit=10', { token }),
        apiFetch<Preferences>('/api/me/preferences', { token }),
        apiFetch('/api/conversations', { token }),
      ])
      if (cancelled) return
      if (me.status === 'rejected') {
        const e: any = me.reason
        if (e instanceof ApiError && e.status === 401) {
          applySession(null)
          resetState()
          return
        }
      }
      if (me.status === 'fulfilled') {
        const cur = sessionRef.current
        if (cur && cur.token === token) applySession({ token, user: me.value })
      }
      if (cartRes.status === 'fulfilled') setCart(cartRes.value)
      if (prefs.status === 'fulfilled') setPreferences(prefs.value)
      if (convos.status === 'fulfilled') setConversations(convos.value.conversations || [])
      if (ordersRes.status === 'fulfilled') {
        const list: OrderData[] = ordersRes.value.orders || []
        setOrders(list)
        for (const o of list) {
          if (!orderStatusRef.current.has(o.order_id)) orderStatusRef.current.set(o.order_id, o.status)
          if (o.status !== 'DELIVERED' && o.status !== 'CANCELLED') trackOrder(token, o.order_id)
        }
      }
    })()
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session?.token])

  useEffect(() => {
    return () => {
      chatAbortRef.current?.abort()
      for (const ctrl of trackersRef.current.values()) ctrl.abort()
      if (bannerTimerRef.current) window.clearTimeout(bannerTimerRef.current)
    }
  }, [])

  function handleChatOrderPlaced(order: OrderData) {
    orderStatusRef.current.set(order.order_id, order.status)
    setOrders((prev) => mergeOrder(prev, order))
    const s = sessionRef.current
    if (s) {
      trackOrder(s.token, order.order_id)
      refreshCart(s.token)
      refreshPreferences(s.token)
    }
  }

  function handleManualOrderPlaced(order: OrderData) {
    orderStatusRef.current.set(order.order_id, order.status)
    setOrders((prev) => mergeOrder(prev, order))
    setMessages((prev) => [...prev, { id: uid(), role: 'system', kind: 'order-note', text: `Order ${order.order_id} placed from your cart`, orders: [order] }])
    const s = sessionRef.current
    if (s) {
      trackOrder(s.token, order.order_id)
      refreshCart(s.token)
      refreshPreferences(s.token)
      refreshConversations(s.token)
    }
  }

  async function cancelOrder(orderId: string) {
    const s = sessionRef.current
    if (!s) return
    setCancellingIds((prev) => new Set(prev).add(orderId))
    try {
      const updated: OrderData = await apiFetch(`/api/orders/${encodeURIComponent(orderId)}/cancel`, { method: 'POST', token: s.token })
      applyOrderUpdate(updated)
    } catch (e: any) {
      showBanner(e?.message || 'Could not cancel the order.')
      refreshOrders(s.token)
    } finally {
      setCancellingIds((prev) => {
        const next = new Set(prev)
        next.delete(orderId)
        return next
      })
    }
  }

  function stopStreaming() {
    chatAbortRef.current?.abort()
  }

  async function sendMessage(raw: string) {
    const text = raw.trim()
    const s = sessionRef.current
    if (!text || !s || streamingRef.current) return
    const token = s.token
    const userMsg: ChatMessage = { id: uid(), role: 'user', text }
    const liveId = uid()
    const liveMsg: ChatMessage = { id: liveId, role: 'assistant', text: '', steps: [], guardrails: [], previews: [], orders: [], live: true }
    setMessages((prev) => [...prev, userMsg, liveMsg])
    streamingRef.current = true
    setStreaming(true)
    const ctrl = new AbortController()
    chatAbortRef.current = ctrl

    const patch = (fn: (m: ChatMessage) => ChatMessage) => setMessages((prev) => prev.map((m) => (m.id === liveId ? fn(m) : m)))

    try {
      await streamChat(
        token,
        text,
        convoRef.current,
        (event, data) => {
          switch (event) {
            case 'meta':
              if (data?.conversation_id && !convoRef.current) {
                convoRef.current = data.conversation_id
                setActiveConvoId(data.conversation_id)
              }
              break
            case 'token':
              patch((m) => ({ ...m, text: m.text + (data?.text || '') }))
              break
            case 'tool_call':
              patch((m) => ({
                ...m,
                steps: [...(m.steps || []), { id: data?.id || uid(), name: data?.name || 'tool', arguments: data?.arguments || {}, pending: true }],
              }))
              break
            case 'tool_result':
              patch((m) => {
                const steps = [...(m.steps || [])]
                const idx = steps.findIndex((st) => st.id === data?.id)
                const prevStep = idx >= 0 ? steps[idx] : null
                const done: TraceStep = {
                  id: data?.id || uid(),
                  name: data?.name || prevStep?.name || 'tool',
                  arguments: prevStep?.arguments || {},
                  pending: false,
                  ok: Boolean(data?.ok),
                  code: data?.code ?? null,
                  message: data?.message ?? null,
                  duration_ms: data?.duration_ms,
                }
                if (idx >= 0) steps[idx] = done
                else steps.push(done)
                return { ...m, steps }
              })
              break
            case 'guardrail':
              patch((m) => ({
                ...m,
                guardrails: [...(m.guardrails || []), { tool: data?.tool || 'tool', code: data?.code || 'BLOCKED', message: data?.message || '' }],
              }))
              break
            case 'cart':
              if (data?.cart) setCart(data.cart as CartData)
              break
            case 'preview':
              if (data?.preview) patch((m) => ({ ...m, previews: [...(m.previews || []), data.preview as PreviewData] }))
              break
            case 'order':
              if (data?.order) {
                const order = data.order as OrderData
                if (data.action === 'placed') {
                  patch((m) => ({ ...m, orders: mergeOrder(m.orders || [], order) }))
                  handleChatOrderPlaced(order)
                } else {
                  applyOrderUpdate(order)
                }
              }
              break
            case 'error':
              patch((m) => ({ ...m, error: { code: data?.code, message: data?.message || 'Something went wrong.' } }))
              break
            case 'done':
              patch((m) => ({
                ...m,
                live: false,
                usage: data?.usage || null,
                error: m.error || (data?.error ? { code: data.error.code, message: data.error.message } : null),
              }))
              if (data?.conversation_id) {
                convoRef.current = data.conversation_id
                setActiveConvoId(data.conversation_id)
              }
              break
            default:
              break
          }
        },
        ctrl.signal,
      )
    } catch (e: any) {
      if (e?.name === 'AbortError') {
        patch((m) => ({ ...m, live: false, text: m.text || 'Stopped.' }))
      } else {
        patch((m) => ({ ...m, live: false, error: { code: e?.code || 'CLIENT_ERROR', message: e?.message || 'Something went wrong while talking to Genie.' } }))
      }
    } finally {
      patch((m) => (m.live ? { ...m, live: false } : m))
      streamingRef.current = false
      setStreaming(false)
      chatAbortRef.current = null
      refreshConversations(token)
      refreshPreferences(token)
      refreshCart(token)
      refreshOrders(token)
    }
  }

  async function openConversation(id: string) {
    const s = sessionRef.current
    if (!s || streamingRef.current) return
    try {
      const res = await apiFetch(`/api/conversations/${encodeURIComponent(id)}`, { token: s.token })
      const loaded: ChatMessage[] = (res.messages || []).map((m: any) => ({
        id: uid(),
        role: m.role === 'user' ? 'user' : 'assistant',
        text: m.content || '',
      }))
      setMessages(loaded)
      convoRef.current = id
      setActiveConvoId(id)
    } catch (e: any) {
      showBanner(e?.message || 'Could not load that conversation.')
      refreshConversations(s.token)
    }
  }

  function newChat() {
    if (streamingRef.current) return
    convoRef.current = null
    setActiveConvoId(null)
    setMessages([])
    setSidebarOpen(false)
    setDraft('')
  }

  async function deleteConversation(id: string) {
    const s = sessionRef.current
    if (!s || streamingRef.current) return
    try {
      await apiFetch(`/api/conversations/${encodeURIComponent(id)}`, { method: 'DELETE', token: s.token })
      if (convoRef.current === id) newChat()
      refreshConversations(s.token)
    } catch (e: any) {
      showBanner(e?.message || 'Could not delete that chat.')
    }
  }

  function handleProfileSaved(user: User) {
    const s = sessionRef.current
    if (!s) return
    applySession({ token: s.token, user })
    setProfileOpen(false)
    refreshCart(s.token)
    refreshPreferences(s.token)
  }

  if (!session) {
    return <AuthScreen onAuth={(s) => applySession(s)} />
  }

  return (
    <div className="app-shell">
      {banner && (
        <div className="toast" role="alert">
          {banner}
        </div>
      )}
      {sidebarOpen && <div className="scrim sidebar-scrim" onClick={() => setSidebarOpen(false)} />}
      <Sidebar
        user={session.user}
        conversations={conversations}
        activeId={activeConvoId}
        streaming={streaming}
        open={sidebarOpen}
        onClose={() => setSidebarOpen(false)}
        onNewChat={newChat}
        onSelect={openConversation}
        onDelete={deleteConversation}
        onEditProfile={() => setProfileOpen(true)}
        onLogout={logout}
      />
      <ChatView
        user={session.user}
        messages={messages}
        streaming={streaming}
        suggestions={preferences?.suggestions || []}
        trackedIds={trackedIds}
        cancellingIds={cancellingIds}
        cartCount={cart.item_count}
        draft={draft}
        setDraft={setDraft}
        onSend={sendMessage}
        onStop={stopStreaming}
        onCancelOrder={cancelOrder}
        onOpenSidebar={() => setSidebarOpen(true)}
        onOpenPanel={() => setPanelOpen(true)}
        onOpenProfile={() => setProfileOpen(true)}
        onNewChat={newChat}
      />
      {panelOpen && <div className="scrim panel-scrim" onClick={() => setPanelOpen(false)} />}
      <RightPanel
        token={session.token}
        cart={cart}
        orders={orders}
        trackedIds={trackedIds}
        cancellingIds={cancellingIds}
        open={panelOpen}
        onClose={() => setPanelOpen(false)}
        onCartChange={setCart}
        onCancelOrder={cancelOrder}
        onOrderPlaced={handleManualOrderPlaced}
      />
      {profileOpen && <ProfileModal user={session.user} token={session.token} onClose={() => setProfileOpen(false)} onSaved={handleProfileSaved} />}
    </div>
  )
}
