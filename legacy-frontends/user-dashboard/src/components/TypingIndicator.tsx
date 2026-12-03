export default function TypingIndicator() {
  return (
    <div className="anim-slide-l" style={{
      display: 'flex', alignItems: 'flex-start', gap: 12,
      padding: '10px 0',
    }}>
      <div style={{
        width: 28, height: 28, borderRadius: 8, flexShrink: 0,
        background: 'var(--accent)',
        display: 'flex', alignItems: 'center', justifyContent: 'center',
        marginTop: 1,
      }}>
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none">
          <path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm-2 14.5v-9l6 4.5-6 4.5z" fill="white"/>
        </svg>
      </div>
      <div style={{
        display: 'flex', alignItems: 'center', gap: 4,
        paddingTop: 10,
      }}>
        <div className="typing-dot" style={{ animationDelay: '0s' }} />
        <div className="typing-dot" style={{ animationDelay: '0.18s' }} />
        <div className="typing-dot" style={{ animationDelay: '0.36s' }} />
      </div>
    </div>
  )
}
