import { useRef, useState, type KeyboardEvent } from 'react'

const fmt = (sec: number) => `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, '0')}`

interface Props {
  onSend: (text: string) => void
  onToggleVoice: () => void
  isTyping: boolean
  voiceStatus: 'idle' | 'recording' | 'processing'
  recTime: number
}

export default function ChatInput({ onSend, onToggleVoice, isTyping, voiceStatus, recTime }: Props) {
  const [text, setText] = useState('')
  const inputRef = useRef<HTMLInputElement>(null)

  const submit = () => {
    const t = text.trim()
    if (!t || isTyping) return
    onSend(t)
    setText('')
    inputRef.current?.focus()
  }

  const onKey = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); submit() }
  }

  const isRecording  = voiceStatus === 'recording'
  const isProcessing = voiceStatus === 'processing'
  const canSend      = !!text.trim() && !isTyping && !isRecording

  return (
    <div style={{
      padding: '12px 20px 20px',
      flexShrink: 0,
    }}>
      <div style={{
        maxWidth: 760,
        margin: '0 auto',
      }}>
        <div style={{
          display: 'flex', alignItems: 'center', gap: 8,
          background: 'var(--bg-card)',
          border: `1px solid ${isRecording ? 'rgba(239,68,68,0.35)' : 'var(--border)'}`,
          borderRadius: 14,
          padding: '8px 8px 8px 16px',
          transition: 'border-color 0.15s ease, box-shadow 0.15s ease',
          boxShadow: '0 1px 12px rgba(0,0,0,0.2)',
        }}
        onFocusCapture={e => {
          const el = e.currentTarget
          el.style.borderColor = isRecording ? 'rgba(239,68,68,0.5)' : 'rgba(255,255,255,0.12)'
          el.style.boxShadow = '0 1px 20px rgba(0,0,0,0.3)'
        }}
        onBlurCapture={e => {
          const el = e.currentTarget
          el.style.borderColor = isRecording ? 'rgba(239,68,68,0.35)' : 'var(--border)'
          el.style.boxShadow = '0 1px 12px rgba(0,0,0,0.2)'
        }}
        >
          {/* Recording state OR text input */}
          {isRecording ? (
            <div style={{ flex: 1, display: 'flex', alignItems: 'center', gap: 10 }}>
              <div className="rec-dot" />
              <span style={{ fontSize: 12, fontVariantNumeric: 'tabular-nums', color: '#f87171', fontFamily: 'monospace' }}>
                {fmt(recTime)}
              </span>
              <div style={{ display: 'flex', alignItems: 'flex-end', gap: 2, flex: 1 }}>
                {[0, 0.1, 0.2, 0.15, 0.05, 0.08].map((d, i) => (
                  <div key={i} className="wave-bar active"
                    style={{ background: '#ef4444', animationDelay: `${d}s` }} />
                ))}
              </div>
              <span style={{ fontSize: 11, color: 'var(--text-muted)', whiteSpace: 'nowrap' }}>tap ■ to send</span>
            </div>
          ) : (
            <input
              ref={inputRef}
              value={text}
              onChange={e => setText(e.target.value)}
              onKeyDown={onKey}
              placeholder={isProcessing ? 'Processing…' : 'Message NGOAB Assistant…'}
              disabled={isProcessing}
              autoFocus
              style={{
                flex: 1, border: 'none', outline: 'none',
                background: 'transparent',
                color: 'var(--text-primary)',
                fontSize: 14, lineHeight: 1.5,
                minWidth: 0,
              }}
            />
          )}

          {/* Action buttons */}
          <div style={{ display: 'flex', gap: 4, flexShrink: 0 }}>
            {/* Mic / Stop */}
            {isRecording ? (
              <button
                onClick={onToggleVoice}
                title="Stop recording"
                style={{
                  width: 36, height: 36, borderRadius: 10,
                  border: 'none', cursor: 'pointer',
                  background: 'rgba(239,68,68,0.15)',
                  display: 'flex', alignItems: 'center', justifyContent: 'center',
                  transition: 'background 0.15s',
                }}
                onMouseEnter={e => { (e.currentTarget as HTMLElement).style.background = 'rgba(239,68,68,0.25)' }}
                onMouseLeave={e => { (e.currentTarget as HTMLElement).style.background = 'rgba(239,68,68,0.15)' }}
              >
                <div style={{ width: 12, height: 12, borderRadius: 3, background: '#ef4444' }} />
              </button>
            ) : (
              <button
                onClick={onToggleVoice}
                disabled={isProcessing || isTyping}
                title="Record voice"
                style={{
                  width: 36, height: 36, borderRadius: 10,
                  border: 'none', cursor: isProcessing || isTyping ? 'default' : 'pointer',
                  background: 'transparent',
                  color: 'var(--text-muted)',
                  display: 'flex', alignItems: 'center', justifyContent: 'center',
                  opacity: isProcessing || isTyping ? 0.4 : 1,
                  transition: 'all 0.15s',
                }}
                onMouseEnter={e => {
                  if (!isProcessing && !isTyping) (e.currentTarget as HTMLElement).style.background = 'var(--bg-hover)'
                }}
                onMouseLeave={e => { (e.currentTarget as HTMLElement).style.background = 'transparent' }}
              >
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M12 2a3 3 0 0 1 3 3v7a3 3 0 0 1-6 0V5a3 3 0 0 1 3-3z"/>
                  <path d="M19 10v2a7 7 0 0 1-14 0v-2M12 19v3M8 22h8"/>
                </svg>
              </button>
            )}

            {/* Send */}
            <button
              onClick={submit}
              disabled={!canSend}
              title="Send message"
              style={{
                width: 36, height: 36, borderRadius: 10,
                border: 'none',
                cursor: canSend ? 'pointer' : 'default',
                background: canSend ? 'var(--accent)' : 'var(--bg-hover)',
                color: canSend ? 'white' : 'var(--text-muted)',
                display: 'flex', alignItems: 'center', justifyContent: 'center',
                transition: 'all 0.15s ease',
                transform: 'scale(1)',
              }}
              onMouseEnter={e => {
                if (canSend) (e.currentTarget as HTMLElement).style.transform = 'scale(1.06)'
              }}
              onMouseLeave={e => { (e.currentTarget as HTMLElement).style.transform = 'scale(1)' }}
            >
              <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
                <path d="M22 2L11 13M22 2l-7 20-4-9-9-4 20-7z"/>
              </svg>
            </button>
          </div>
        </div>

        {/* Footer hint */}
        <p style={{
          textAlign: 'center', fontSize: 11,
          color: 'var(--text-muted)', marginTop: 8,
        }}>
          NGOAB AI · Agent-based Knowledge System
        </p>
      </div>
    </div>
  )
}
