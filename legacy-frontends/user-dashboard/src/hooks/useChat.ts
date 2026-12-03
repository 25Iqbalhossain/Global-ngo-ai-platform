import { useCallback, useRef, useState } from 'react'
import type { ChatMessage } from '../types/chat'
import { sendMessageStream } from '../services/chatService'
import { useSession } from './useSession'

const uid = () => `${Date.now()}-${Math.random().toString(36).slice(2)}`

const hasBangla = (s: string) => /[\u0980-\u09FF]/.test(s)

// Shown only when the server cannot be reached at all (the server itself
// returns localized messages for every other failure).
const networkError = (query: string) =>
  hasBangla(query)
    ? 'দুঃখিত, সার্ভারের সাথে সংযোগ করা যাচ্ছে না। অনুগ্রহ করে আবার চেষ্টা করুন।'
    : "Sorry, I couldn't reach the server. Please try again."

export function useChat() {
  const [messages, setMessages] = useState<ChatMessage[]>([])
  // isTyping: waiting for the first words (shows the typing dots)
  // isBusy:   a request is in flight (blocks the send button until it ends)
  const [isTyping, setIsTyping] = useState(false)
  const [isBusy, setIsBusy] = useState(false)
  const { sessionId, reset: resetSession } = useSession()
  const abortRef = useRef<AbortController | null>(null)
  const busyRef = useRef(false)

  const appendMsg = (msg: ChatMessage) => setMessages(prev => [...prev, msg])

  const patchMsg = (id: string, patch: Partial<ChatMessage>) =>
    setMessages(prev => prev.map(m => (m.id === id ? { ...m, ...patch } : m)))

  const send = useCallback(async (text: string) => {
    const query = text.trim()
    if (!query || busyRef.current) return

    busyRef.current = true
    setIsBusy(true)
    setIsTyping(true)
    appendMsg({ id: uid(), type: 'user', text: query })

    const botId = uid()
    let answer = ''
    let started = false
    const controller = new AbortController()
    abortRef.current = controller

    try {
      for await (const ev of sendMessageStream(query, sessionId, controller.signal)) {
        if (ev.type === 'chunk' && ev.text) {
          answer += ev.text
          if (!started) {
            // first words arrived: swap the typing dots for the live message
            started = true
            setIsTyping(false)
            appendMsg({ id: botId, type: 'bot', text: answer, isStreaming: true })
          } else {
            patchMsg(botId, { text: answer })
          }
        } else if (ev.type === 'error') {
          answer = ev.text || networkError(query)
          if (!started) {
            started = true
            setIsTyping(false)
            appendMsg({ id: botId, type: 'bot', text: answer })
          } else {
            patchMsg(botId, { text: answer })
          }
        }
      }
      if (!started) {
        appendMsg({ id: botId, type: 'bot', text: networkError(query) })
      } else {
        patchMsg(botId, { isStreaming: false })
      }
    } catch (err) {
      if ((err as Error)?.name === 'AbortError') return
      if (!started) appendMsg({ id: botId, type: 'bot', text: networkError(query) })
      else patchMsg(botId, { isStreaming: false })
    } finally {
      busyRef.current = false
      setIsBusy(false)
      setIsTyping(false)
    }
  }, [sessionId])

  const sendVoiceText = useCallback((transcript: string) => {
    send(transcript)
  }, [send])

  const clearChat = useCallback(() => {
    abortRef.current?.abort()
    busyRef.current = false
    setMessages([])
    setIsTyping(false)
    setIsBusy(false)
    resetSession()
  }, [resetSession])

  return { messages, isTyping, isBusy, send, sendVoiceText, clearChat }
}
