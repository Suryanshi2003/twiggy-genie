export type SseHandler = (event: string, data: any) => void

export class ApiError extends Error {
  code?: string
  status?: number
  constructor(message: string, code?: string, status?: number) {
    super(message)
    this.code = code
    this.status = status
  }
}

function errorFromPayload(payload: any, status: number): ApiError {
  const err = payload?.error
  if (err && typeof err === 'object') return new ApiError(err.message || `Request failed (${status})`, err.code, status)
  if (typeof payload?.detail === 'string') return new ApiError(payload.detail, undefined, status)
  if (Array.isArray(payload?.detail)) {
    const msg = payload.detail
      .map((d: any) => `${(d.loc || []).slice(1).join('.') || 'field'}: ${d.msg || 'invalid'}`)
      .join('; ')
    return new ApiError(msg || `Request failed (${status})`, 'VALIDATION_ERROR', status)
  }
  return new ApiError(`Request failed (${status})`, undefined, status)
}

export async function apiFetch<T = any>(
  path: string,
  opts: { method?: string; token?: string | null; body?: unknown; signal?: AbortSignal } = {},
): Promise<T> {
  const headers: Record<string, string> = {}
  if (opts.body !== undefined) headers['Content-Type'] = 'application/json'
  if (opts.token) headers['Authorization'] = `Bearer ${opts.token}`
  let res: Response
  try {
    res = await fetch(path, {
      method: opts.method || 'GET',
      headers,
      body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
      signal: opts.signal,
    })
  } catch (e: any) {
    if (e?.name === 'AbortError') throw e
    throw new ApiError('Could not reach the Twiggy server. Check your connection and try again.')
  }
  const text = await res.text()
  let data: any = null
  if (text) {
    try {
      data = JSON.parse(text)
    } catch {
      data = null
    }
  }
  if (!res.ok) throw errorFromPayload(data, res.status)
  return data as T
}

/** Parse a text/event-stream body and invoke onEvent for each frame. */
export async function readSse(res: Response, onEvent: SseHandler): Promise<void> {
  if (!res.body) throw new ApiError('Streaming responses are not supported in this browser.')
  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  try {
    for (;;) {
      const { value, done } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      let idx: number
      while ((idx = buffer.indexOf('\n\n')) >= 0) {
        const raw = buffer.slice(0, idx)
        buffer = buffer.slice(idx + 2)
        let event = 'message'
        const dataLines: string[] = []
        for (const line of raw.split('\n')) {
          if (line.startsWith('event:')) event = line.slice(6).trim()
          else if (line.startsWith('data:')) dataLines.push(line.slice(5).trimStart())
        }
        if (!dataLines.length) continue
        try {
          onEvent(event, JSON.parse(dataLines.join('\n')))
        } catch {
          // ignore a malformed frame and keep reading
        }
      }
    }
  } finally {
    try {
      reader.releaseLock()
    } catch {
      // stream already closed
    }
  }
}

export async function streamChat(
  token: string,
  message: string,
  conversationId: string | null,
  onEvent: SseHandler,
  signal?: AbortSignal,
): Promise<void> {
  let res: Response
  try {
    res = await fetch('/api/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
      body: JSON.stringify({ message, conversation_id: conversationId }),
      signal,
    })
  } catch (e: any) {
    if (e?.name === 'AbortError') throw e
    throw new ApiError('Could not reach the Twiggy server. Check your connection and try again.')
  }
  if (!res.ok) {
    const text = await res.text()
    let data: any = null
    try {
      data = text ? JSON.parse(text) : null
    } catch {
      data = null
    }
    throw errorFromPayload(data, res.status)
  }
  await readSse(res, onEvent)
}

/** Subscribe to live order-status updates (SSE over fetch so the bearer header can be sent). */
export async function streamOrderEvents(token: string, orderId: string, onEvent: SseHandler, signal?: AbortSignal): Promise<void> {
  const res = await fetch(`/api/orders/${encodeURIComponent(orderId)}/events`, {
    headers: { Authorization: `Bearer ${token}`, Accept: 'text/event-stream' },
    signal,
  })
  if (!res.ok) throw new ApiError(`Could not subscribe to order ${orderId} updates (${res.status}).`, undefined, res.status)
  await readSse(res, onEvent)
}
