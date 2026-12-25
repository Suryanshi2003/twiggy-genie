import { Fragment, type ReactNode } from 'react'

export const STAGES = ['PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED']

export const STATUS_LABEL: Record<string, string> = {
  PLACED: 'Placed',
  ACCEPTED: 'Accepted',
  PREPARING: 'Preparing',
  OUT_FOR_DELIVERY: 'Out for delivery',
  DELIVERED: 'Delivered',
  CANCELLED: 'Cancelled',
}

export const ALLERGEN_OPTIONS = [
  { value: 'dairy', label: 'Dairy' },
  { value: 'gluten', label: 'Gluten' },
  { value: 'soy', label: 'Soy' },
  { value: 'peanut', label: 'Peanut' },
  { value: 'tree_nut', label: 'Tree nuts' },
  { value: 'egg', label: 'Egg' },
  { value: 'shellfish', label: 'Shellfish' },
]

export const DIET_OPTIONS = [
  { value: 'veg', label: 'Vegetarian' },
  { value: 'jain', label: 'Jain' },
  { value: 'eggetarian', label: 'Eggetarian' },
  { value: 'nonveg', label: 'Non-vegetarian' },
]

export const CITIES = ['Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Chennai', 'Pune']

export function dietLabel(diet: string): string {
  return DIET_OPTIONS.find((d) => d.value === diet)?.label || diet
}

export function allergenLabel(value: string): string {
  return ALLERGEN_OPTIONS.find((a) => a.value === value)?.label || value.replace(/_/g, ' ')
}

export function statusLabel(status: string): string {
  return STATUS_LABEL[status] || status
}

export function rupees(amount: number | null | undefined): string {
  return `₹${Math.round(Number(amount || 0)).toLocaleString('en-IN')}`
}

export function fmtTime(iso?: string | null): string {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  return d.toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' })
}

export function timeAgo(iso?: string | null): string {
  if (!iso) return ''
  const d = new Date(iso)
  const diff = Date.now() - d.getTime()
  if (Number.isNaN(diff)) return ''
  const mins = Math.floor(diff / 60000)
  if (mins < 1) return 'just now'
  if (mins < 60) return `${mins}m ago`
  const hrs = Math.floor(mins / 60)
  if (hrs < 24) return `${hrs}h ago`
  const days = Math.floor(hrs / 24)
  if (days === 1) return 'yesterday'
  if (days < 7) return `${days}d ago`
  return d.toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })
}

export function titleCase(text: string): string {
  return text.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())
}

export function compactArgs(args: Record<string, unknown> | undefined): string {
  if (!args || Object.keys(args).length === 0) return '{}'
  try {
    return JSON.stringify(args)
  } catch {
    return '{}'
  }
}

/** Very small markdown subset: **bold**, `code`, bullet lists and line breaks. */
function renderInline(text: string, keyPrefix: string): ReactNode[] {
  const out: ReactNode[] = []
  const regex = /(\*\*[^*]+\*\*|`[^`]+`)/g
  let last = 0
  let match: RegExpExecArray | null
  let i = 0
  while ((match = regex.exec(text))) {
    if (match.index > last) out.push(text.slice(last, match.index))
    const token = match[0]
    if (token.startsWith('**')) out.push(<strong key={`${keyPrefix}-b${i}`}>{token.slice(2, -2)}</strong>)
    else out.push(<code key={`${keyPrefix}-c${i}`}>{token.slice(1, -1)}</code>)
    last = match.index + token.length
    i += 1
  }
  if (last < text.length) out.push(text.slice(last))
  return out
}

export function RichText({ text }: { text: string }) {
  const lines = (text || '').replace(/\r\n/g, '\n').split('\n')
  const blocks: ReactNode[] = []
  let list: string[] = []
  let para: string[] = []
  let key = 0

  const flushPara = () => {
    if (!para.length) return
    blocks.push(<p key={`p${key++}`}>{renderInline(para.join(' '), `p${key}`)}</p>)
    para = []
  }
  const flushList = () => {
    if (!list.length) return
    blocks.push(
      <ul key={`ul${key++}`}>
        {list.map((item, idx) => (
          <li key={idx}>{renderInline(item, `li${key}-${idx}`)}</li>
        ))}
      </ul>,
    )
    list = []
  }

  for (const raw of lines) {
    const line = raw.trimEnd()
    const bullet = line.match(/^\s*[-*•]\s+(.*)$/)
    const numbered = line.match(/^\s*\d+[.)]\s+(.*)$/)
    if (bullet) {
      flushPara()
      list.push(bullet[1])
    } else if (numbered) {
      flushPara()
      list.push(numbered[1])
    } else if (!line.trim()) {
      flushList()
      flushPara()
    } else {
      flushList()
      para.push(line.trim())
    }
  }
  flushList()
  flushPara()

  if (!blocks.length) return null
  return <Fragment>{blocks}</Fragment>
}
