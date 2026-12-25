import { CloseIcon, EditIcon, LeafMark, LogoutIcon, PlusIcon, TrashIcon } from '../icons'
import { allergenLabel, dietLabel, timeAgo } from '../format'
import type { ConversationSummary, User } from '../types'

interface Props {
  user: User
  conversations: ConversationSummary[]
  activeId: string | null
  streaming: boolean
  open: boolean
  onClose: () => void
  onNewChat: () => void
  onSelect: (id: string) => void
  onDelete: (id: string) => void
  onEditProfile: () => void
  onLogout: () => void
}

export default function Sidebar({ user, conversations, activeId, streaming, open, onClose, onNewChat, onSelect, onDelete, onEditProfile, onLogout }: Props) {
  return (
    <aside className={`sidebar ${open ? 'open' : ''}`}>
      <div className="sidebar-head">
        <div className="brand">
          <LeafMark size={30} />
          <div>
            <div className="brand-name">Twiggy Genie</div>
            <div className="brand-tag">Food, by conversation</div>
          </div>
        </div>
        <button type="button" className="icon-btn sidebar-close" onClick={onClose} aria-label="Close menu">
          <CloseIcon />
        </button>
      </div>

      <button type="button" className="btn new-chat" onClick={onNewChat} disabled={streaming}>
        <PlusIcon size={16} /> New chat
      </button>

      <div className="convo-section">
        <div className="section-label">Recent chats</div>
        <div className="convo-list">
          {conversations.length === 0 && <div className="muted-note">Your conversations will show up here.</div>}
          {conversations.map((c) => (
            <div key={c.id} className={`convo-item ${c.id === activeId ? 'active' : ''}`}>
              <button
                type="button"
                className="convo-main"
                onClick={() => {
                  onSelect(c.id)
                  onClose()
                }}
                disabled={streaming && c.id !== activeId}
                title={c.title}
              >
                <span className="convo-title">{c.title}</span>
                <span className="convo-meta">
                  {c.message_count} message{c.message_count === 1 ? '' : 's'} · {timeAgo(c.updated_at)}
                </span>
              </button>
              <button type="button" className="icon-btn convo-del" onClick={() => onDelete(c.id)} aria-label={`Delete chat ${c.title}`} disabled={streaming}>
                <TrashIcon size={15} />
              </button>
            </div>
          ))}
        </div>
      </div>

      <div className="sidebar-user">
        <div className="avatar">{(user.name || user.email || 'G').slice(0, 1).toUpperCase()}</div>
        <div className="user-info">
          <div className="user-name">{user.name || 'Twiggy user'}</div>
          <div className="user-email">{user.email}</div>
          <div className="user-chips">
            <span className="mini-chip">{dietLabel(user.diet)}</span>
            <span className="mini-chip">{user.city}</span>
            {user.allergens.map((a) => (
              <span key={a} className="mini-chip danger">
                no {allergenLabel(a).toLowerCase()}
              </span>
            ))}
          </div>
        </div>
        <div className="user-actions">
          <button type="button" className="icon-btn" onClick={onEditProfile} title="Edit profile" aria-label="Edit profile">
            <EditIcon size={17} />
          </button>
          <button type="button" className="icon-btn" onClick={onLogout} title="Log out" aria-label="Log out">
            <LogoutIcon size={17} />
          </button>
        </div>
      </div>
    </aside>
  )
}
