// Example questions in all three supported styles (Bangla / English / Banglish).
const SUGGESTIONS = [
  { id: 1, icon: '📝', label: 'এনজিও নিবন্ধন কিভাবে করব?',          q: 'এনজিও নিবন্ধন কিভাবে করব?' },
  { id: 2, icon: '💳', label: 'What is the registration fee?',        q: 'What is the registration fee for a Bangladeshi NGO?' },
  { id: 3, icon: '🔑', label: 'Password vule gele ki korbo?',         q: 'Password vule gele ki korbo?' },
  { id: 4, icon: '🔄', label: 'FD-8 দিয়ে নিবন্ধন নবায়ন',            q: 'FD-8 দিয়ে নিবন্ধন নবায়ন কিভাবে করব?' },
]

interface Props { onSend: (text: string) => void }

export default function WelcomeScreen({ onSend }: Props) {
  return (
    <div className="anim-fade-in" style={{
      flex: 1, display: 'flex', flexDirection: 'column',
      alignItems: 'center', justifyContent: 'center',
      padding: '0 20px 60px',
      gap: 40,
      maxWidth: 600, margin: '0 auto', width: '100%',
    }}>
      {/* Logo + greeting */}
      <div style={{ textAlign: 'center' }}>
        <div style={{
          width: 52, height: 52, borderRadius: 14,
          background: 'var(--accent)',
          display: 'flex', alignItems: 'center', justifyContent: 'center',
          margin: '0 auto 20px',
          boxShadow: '0 0 40px rgba(242, 101, 34, 0.2)',
        }}>
          <svg width="24" height="24" viewBox="0 0 24 24" fill="none">
            <path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm-2 14.5v-9l6 4.5-6 4.5z" fill="white"/>
          </svg>
        </div>
        <h1 style={{
          fontSize: 22, fontWeight: 600, margin: '0 0 8px',
          color: 'var(--text-primary)', letterSpacing: '-0.02em',
        }}>
          NGOAB সহায়ক — How can I help you?
        </h1>
        <p style={{ fontSize: 14, color: 'var(--text-secondary)', margin: 0, lineHeight: 1.6 }}>
          Ask in Bangla, English or Banglish — registration, forms (FD-1, FD-6, FD-8 …), fees and payment.
        </p>
      </div>

      {/* Suggestions */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: 8, width: '100%', maxWidth: 420 }}>
        {SUGGESTIONS.map(s => (
          <button
            key={s.id}
            onClick={() => onSend(s.q)}
            style={{
              display: 'flex', alignItems: 'center', gap: 12,
              padding: '12px 16px',
              borderRadius: 12,
              border: '1px solid var(--border)',
              background: 'var(--bg-card)',
              color: 'var(--text-primary)',
              fontSize: 14, fontWeight: 450,
              cursor: 'pointer', textAlign: 'left',
              transition: 'all 0.15s ease',
              width: '100%',
            }}
            onMouseEnter={e => {
              const el = e.currentTarget
              el.style.background = 'var(--bg-hover)'
              el.style.borderColor = 'rgba(255,255,255,0.1)'
              el.style.transform = 'translateY(-1px)'
            }}
            onMouseLeave={e => {
              const el = e.currentTarget
              el.style.background = 'var(--bg-card)'
              el.style.borderColor = 'var(--border)'
              el.style.transform = 'translateY(0)'
            }}
          >
            <span style={{ fontSize: 18, lineHeight: 1, flexShrink: 0 }}>{s.icon}</span>
            <span>{s.label}</span>
            <svg style={{ marginLeft: 'auto', flexShrink: 0, color: 'var(--text-muted)' }}
              width="14" height="14" viewBox="0 0 24 24" fill="none"
              stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M9 18l6-6-6-6"/>
            </svg>
          </button>
        ))}
      </div>
    </div>
  )
}
