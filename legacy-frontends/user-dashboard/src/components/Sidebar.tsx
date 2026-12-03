interface Props {
  onNewChat: () => void
}

export default function Sidebar({ onNewChat }: Props) {
  return (
    <aside
      className="flex flex-col flex-shrink-0 h-full"
      style={{
        width: 240,
        background: 'var(--bg-surface)',
        borderRight: '1px solid var(--border)',
      }}
    >
      {/* Brand */}
      <div
        className="flex items-center gap-3 px-5 py-5 flex-shrink-0"
        style={{ borderBottom: '1px solid var(--border)' }}
      >
        <div
          className="w-9 h-9 rounded-xl flex items-center justify-center text-xl flex-shrink-0"
          style={{ background: 'linear-gradient(135deg,#ff6600,#cc4400)' }}
        >
          🤖
        </div>
        <div>
          <p className="text-sm font-semibold leading-tight" style={{ color: 'var(--text-primary)', fontFamily: "'Sora', sans-serif" }}>
            NGOAB
          </p>
          <p className="text-xs leading-tight" style={{ color: 'var(--text-secondary)' }}>
            Knowledge Assistant
          </p>
        </div>
      </div>

      {/* New Chat */}
      <div className="px-4 py-4">
        <button
          onClick={onNewChat}
          className="w-full flex items-center gap-2.5 px-4 py-2.5 rounded-xl text-sm font-medium transition-all duration-150 border-0 cursor-pointer"
          style={{
            background: 'var(--orange-dim)',
            border: '1px solid rgba(255,102,0,0.3)',
            color: 'var(--text-primary)',
          }}
          onMouseEnter={e => { (e.currentTarget as HTMLElement).style.background = 'rgba(255,102,0,0.25)' }}
          onMouseLeave={e => { (e.currentTarget as HTMLElement).style.background = 'var(--orange-dim)' }}
        >
          <span style={{ color: 'var(--orange)', fontSize: 16 }}>✏️</span>
          New conversation
        </button>
      </div>

      {/* Spacer */}
      <div className="flex-1" />

      {/* Footer */}
      <div className="px-5 py-4" style={{ borderTop: '1px solid var(--border)' }}>
        <p className="text-xs" style={{ color: 'var(--text-muted)' }}>
          Powered by NGOAB AI
        </p>
        <p className="text-xs mt-0.5" style={{ color: 'var(--text-muted)' }}>
          Agent-based Knowledge System
        </p>
      </div>
    </aside>
  )
}
