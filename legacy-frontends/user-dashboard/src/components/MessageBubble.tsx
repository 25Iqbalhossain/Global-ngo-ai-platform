import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import type { ChatMessage } from '../types/chat'
import { useState, useRef, useEffect } from 'react'

interface Props { msg: ChatMessage }

const fmt = (sec: number) => `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, '0')}`

function VoiceBubble({ msg }: { msg: ChatMessage }) {
  const [playing, setPlaying] = useState(false)
  const audioRef = useRef<HTMLAudioElement | null>(null)

  useEffect(() => {
    if (!msg.audioUrl) return
    const a = new Audio(msg.audioUrl)
    audioRef.current = a
    a.onended = () => setPlaying(false)
    return () => { a.pause(); a.src = '' }
  }, [msg.audioUrl])

  const toggle = () => {
    const a = audioRef.current
    if (!a) return
    playing ? (a.pause(), setPlaying(false)) : (a.play(), setPlaying(true))
  }

  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 10, height: 36 }}>
      <button onClick={toggle} style={{
        width: 28, height: 28, borderRadius: '50%', border: 'none',
        background: 'rgba(255,255,255,0.15)',
        color: 'white', cursor: 'pointer', flexShrink: 0,
        display: 'flex', alignItems: 'center', justifyContent: 'center',
        transition: 'background 0.15s',
      }}>
        {playing ? (
          <svg width="10" height="10" viewBox="0 0 10 10" fill="white">
            <rect x="1" y="1" width="3" height="8" rx="1"/><rect x="6" y="1" width="3" height="8" rx="1"/>
          </svg>
        ) : (
          <svg width="9" height="10" viewBox="0 0 9 10" fill="white">
            <path d="M0 0l9 5-9 5V0z"/>
          </svg>
        )}
      </button>
      <div style={{ display: 'flex', alignItems: 'flex-end', gap: 2, width: 48, height: 20 }}>
        {[0, 0.1, 0.2, 0.15, 0.05, 0.08].map((d, i) => (
          <div key={i} className={`wave-bar${playing ? ' active' : ''}`}
            style={playing ? { animationDelay: `${d}s` } : undefined} />
        ))}
      </div>
      <span style={{ fontSize: 11, opacity: 0.65, flexShrink: 0 }}>{fmt(msg.duration ?? 0)}</span>
    </div>
  )
}

export default function MessageBubble({ msg }: Props) {
  const isUser   = msg.type === 'user'
  const isSystem = msg.type === 'system'

  if (isSystem) {
    return (
      <div style={{ textAlign: 'center', padding: '8px 0' }}>
        <span style={{
          fontSize: 11, color: 'var(--text-muted)',
          background: 'var(--bg-card)', padding: '3px 10px',
          borderRadius: 20, border: '1px solid var(--border)',
        }}>
          {msg.text}
        </span>
      </div>
    )
  }

  if (isUser) {
    return (
      <div className="anim-slide-r" style={{
        display: 'flex', justifyContent: 'flex-end',
        padding: '3px 0',
      }}>
        <div style={{
          maxWidth: '72%',
          background: 'var(--bg-card)',
          border: '1px solid rgba(255,255,255,0.07)',
          borderRadius: 18,
          borderBottomRightRadius: 4,
          padding: msg.isVoice ? '8px 12px' : '10px 16px',
          fontSize: 14,
          lineHeight: 1.6,
          color: 'var(--text-primary)',
          wordBreak: 'break-word',
          whiteSpace: msg.isVoice ? undefined : 'pre-wrap',
        }}>
          {msg.isVoice ? <VoiceBubble msg={msg} /> : msg.text}
        </div>
      </div>
    )
  }

  // Bot message — no bubble, just left-aligned text with small avatar
  return (
    <div className="anim-slide-l" style={{
      display: 'flex', alignItems: 'flex-start', gap: 12,
      padding: '10px 0',
    }}>
      {/* Avatar */}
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

      {/* Content */}
      <div style={{ flex: 1, minWidth: 0, paddingTop: 2 }}>
        <div className="message-content">
          <ReactMarkdown remarkPlugins={[remarkGfm]}>
            {msg.text}
          </ReactMarkdown>
          {msg.isStreaming && <span className="stream-cursor" />}
        </div>
      </div>
    </div>
  )
}
