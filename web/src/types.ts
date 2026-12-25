export type Role = 'user' | 'assistant' | 'system'

export interface User {
  id: string
  email: string | null
  name: string | null
  diet: string
  allergens: string[]
  city: string
  address: string | null
  budget: number | null
  created_at?: string
}

export interface CartItem {
  dish_id: string
  name: string
  quantity: number
  unit_price: number
  line_total: number
  veg_type: string
  jain_friendly: boolean
  spice_level: number
  allergens: string[]
}

export interface CartData {
  restaurant: { id: string; name: string; city?: string; cuisine?: string; is_open?: boolean; rating?: number } | null
  items: CartItem[]
  item_count: number
  line_count?: number
  subtotal: number
  total: number
  eta_minutes: number | null
  fingerprint: string
  warnings: string[]
}

export interface PreviewItem {
  dish_id: string
  name: string
  quantity: number
  unit_price: number
  line_total: number
}

export interface PreviewData {
  confirmation_id: string
  expires_at: string
  expires_in_seconds: number
  restaurant: { id: string; name: string }
  items: PreviewItem[]
  item_count: number
  subtotal: number
  total: number
  eta_minutes: number
  budget: number | null
  over_budget: boolean
  high_value: boolean
  high_value_limit: number
  high_value_acknowledged: boolean
  requires_extra_confirmation: boolean
  message: string
}

export interface OrderItem {
  dish_id: string
  name: string
  quantity: number
  unit_price: number
  line_total: number
  veg_type?: string | null
  jain_friendly?: boolean | null
  spice_level?: number | null
  allergens?: string[]
}

export interface OrderData {
  order_id: string
  status: string
  restaurant: { id: string; name: string }
  items: OrderItem[]
  item_count: number
  subtotal: number
  total: number
  eta_minutes: number
  address: string
  placed_at: string
  updated_at?: string | null
  cancelled_at?: string | null
  timeline: { status: string; at: string }[]
  stages: string[]
  can_cancel: boolean
  next_status?: string | null
  next_change_in_seconds?: number | null
}

export interface Usage {
  prompt_tokens: number
  completion_tokens: number
  total_tokens: number
  llm_calls: number
  tool_calls: number
  cost_usd: number
  estimated_tokens?: boolean
}

export interface TraceStep {
  id: string
  name: string
  arguments: Record<string, unknown>
  pending?: boolean
  ok?: boolean
  code?: string | null
  message?: string | null
  duration_ms?: number
}

export interface GuardrailNote {
  tool: string
  code: string
  message: string
}

export interface ChatMessage {
  id: string
  role: Role
  text: string
  /** 'order-update' renders as a compact status pill, 'order-note' as a pill with an order card. */
  kind?: 'normal' | 'order-update' | 'order-note'
  steps?: TraceStep[]
  guardrails?: GuardrailNote[]
  previews?: PreviewData[]
  orders?: OrderData[]
  error?: { code?: string; message: string } | null
  usage?: Usage | null
  live?: boolean
}

export interface ConversationSummary {
  id: string
  title: string
  message_count: number
  updated_at: string | null
}

export interface Suggestion {
  kind: string
  label: string
  prompt: string
}

export interface UsualOrder {
  restaurant_id: string
  restaurant_name: string
  items_summary: string
  order_count: number
  total_orders: number
  last_ordered_at?: string | null
}

export interface Preferences {
  usual: UsualOrder | null
  suggestions: Suggestion[]
  time_of_day: string
}

export interface Session {
  token: string
  user: User
}
