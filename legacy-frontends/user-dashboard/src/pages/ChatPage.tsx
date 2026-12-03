import { useEffect, useRef, useState } from 'react'
import ChatInput from '../components/ChatInput'
import MessageBubble from '../components/MessageBubble'
import TypingIndicator from '../components/TypingIndicator'
import WelcomeScreen from '../components/WelcomeScreen'
import { useChat } from '../hooks/useChat'
import { useVoice } from '../hooks/useVoice'
import { useSession } from '../hooks/useSession'
import { API_BASE } from '../config/env'
import type { ChatMessage } from '../types/chat'

const uid = () => `${Date.now()}-${Math.random().toString(36).slice(2)}`

const STATUS_DOT: Record<string, string> = {
  connecting: '#f59e0b',
  online: '#22c55e',
  offline: '#ef4444',
  error: '#ef4444',
}

const STATUS_LABEL: Record<string, string> = {
  connecting: 'Connecting',
  online: 'Online',
  offline: 'Offline',
  error: 'Error',
}

export default function ChatPage() {
  const { messages, isTyping, isBusy, send, clearChat } = useChat()
  const { sessionId } = useSession()

  // This status is for the actual backend/API connection.
  const [connStatus, setConnStatus] = useState<
    'connecting' | 'online' | 'offline' | 'error'
  >('connecting')

  const [voiceMessages, setVoiceMessages] = useState<ChatMessage[]>([])

  const bottomRef = useRef<HTMLDivElement>(null)

  const displayMessages: ChatMessage[] = [...voiceMessages, ...messages]

  // Check backend/API health.
  useEffect(() => {
    let cancelled = false

    const checkBackendHealth = async () => {
      try {
        setConnStatus('connecting')

        const response = await fetch(`${API_BASE}/health`)

        if (!response.ok) {
          throw new Error(`Health check failed: ${response.status}`)
        }

        const data = await response.json()

        if (!cancelled && data.status === 'ok') {
          setConnStatus('online')
        } else if (!cancelled) {
          setConnStatus('error')
        }
      } catch {
        if (!cancelled) {
          setConnStatus('offline')
        }
      }
    }

    checkBackendHealth()

    // Re-check every 30 seconds.
    const interval = window.setInterval(checkBackendHealth, 30000)

    return () => {
      cancelled = true
      window.clearInterval(interval)
    }
  }, [])

  // Auto-scroll when new messages arrive.
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [displayMessages, isTyping])

  const handleVoiceBubble = (audioUrl: string, duration: number) => {
    setVoiceMessages(prev => [
      ...prev,
      {
        id: uid(),
        type: 'user',
        text: '',
        isVoice: true,
        audioUrl,
        duration,
      },
    ])
  }

  // Voice status is kept separate from the main backend status.
  const {
    status: voiceStatus,
    recTime,
    toggle: toggleVoice,
  } = useVoice({
    sessionId,
    onTranscript: send,
    onVoiceBubble: handleVoiceBubble,
    onError: (msg) => console.warn('[voice]', msg),
    onStatusChange: () => {
      // Voice connection does not control the main Online/Offline indicator.
    },
  })

  const handleNewChat = () => {
    clearChat()
    setVoiceMessages([])
  }

  const dotColor = STATUS_DOT[connStatus]
  const dotLabel = STATUS_LABEL[connStatus]

  return (
    <div
      style={{
        display: 'flex',
        flexDirection: 'column',
        height: '100%',
        background: 'var(--bg-base)',
      }}
    >
      {/* ── Header ── */}
      <header
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          padding: '0 20px',
          height: 56,
          flexShrink: 0,
          borderBottom: '1px solid var(--border)',
          background: 'var(--bg-base)',
        }}
      >
        {/* Left: logo + status */}
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 10,
          }}
        >
          <div
            style={{
              width: 30,
              height: 30,
              borderRadius: 8,
              background: 'var(--accent)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              flexShrink: 0,
            }}
          >
            <svg
              width="16"
              height="16"
              viewBox="0 0 24 24"
              fill="none"
            >
              <path
                d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm-2 14.5v-9l6 4.5-6 4.5z"
                fill="white"
              />
            </svg>
          </div>

          <div>
            <span
              style={{
                fontSize: 14,
                fontWeight: 600,
                color: 'var(--text-primary)',
                letterSpacing: '-0.01em',
              }}
            >
              NGOAB Assistant
            </span>

            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: 5,
                marginTop: 1,
              }}
            >
              <div
                style={{
                  width: 6,
                  height: 6,
                  borderRadius: '50%',
                  background: dotColor,
                  boxShadow: `0 0 6px ${dotColor}`,
                }}
              />

              <span
                style={{
                  fontSize: 11,
                  color: 'var(--text-muted)',
                }}
              >
                {dotLabel}
              </span>
            </div>
          </div>
        </div>

        {/* Right: new chat */}
        <button
          onClick={handleNewChat}
          title="New conversation"
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 6,
            padding: '6px 12px',
            borderRadius: 8,
            border: '1px solid var(--border)',
            background: 'transparent',
            color: 'var(--text-secondary)',
            fontSize: 12,
            fontWeight: 500,
            cursor: 'pointer',
            transition: 'all 0.15s ease',
          }}
          onMouseEnter={e => {
            const el = e.currentTarget
            el.style.background = 'var(--bg-card)'
            el.style.color = 'var(--text-primary)'
            el.style.borderColor = 'rgba(255,255,255,0.12)'
          }}
          onMouseLeave={e => {
            const el = e.currentTarget
            el.style.background = 'transparent'
            el.style.color = 'var(--text-secondary)'
            el.style.borderColor = 'var(--border)'
          }}
        >
          <svg
            width="13"
            height="13"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
          >
            <path d="M12 5v14M5 12h14" />
          </svg>

          New chat
        </button>
      </header>

      {/* ── Messages ── */}
      <div
        style={{
          flex: 1,
          overflowY: 'auto',
          display: 'flex',
          flexDirection: 'column',
        }}
      >
        {displayMessages.length === 0 && !isTyping ? (
          <WelcomeScreen onSend={send} />
        ) : (
          <div
            style={{
              maxWidth: 760,
              width: '100%',
              margin: '0 auto',
              padding: '32px 20px 20px',
              display: 'flex',
              flexDirection: 'column',
              gap: 4,
            }}
          >
            {displayMessages.map(msg => (
              <MessageBubble key={msg.id} msg={msg} />
            ))}

            {isTyping && <TypingIndicator />}

            <div ref={bottomRef} />
          </div>
        )}
      </div>

      {/* ── Input ── */}
      <ChatInput
        onSend={send}
        onToggleVoice={toggleVoice}
        isTyping={isBusy}
        voiceStatus={voiceStatus}
        recTime={recTime}
      />
    </div>
  )
}