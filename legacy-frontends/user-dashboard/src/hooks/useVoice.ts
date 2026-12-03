import { useCallback, useEffect, useRef, useState } from 'react'
import { getWsUrl } from '../config/env'

export type VoiceStatus = 'idle' | 'recording' | 'processing'

interface UseVoiceOptions {
  sessionId: string
  onTranscript: (text: string) => void
  onVoiceBubble: (audioUrl: string, duration: number) => void
  onError: (msg: string) => void
  onStatusChange: (status: 'online' | 'offline' | 'error' | 'connecting') => void
}

export function useVoice({
  sessionId,
  onTranscript,
  onVoiceBubble,
  onError,
  onStatusChange,
}: UseVoiceOptions) {
  const [status,   setStatus]  = useState<VoiceStatus>('idle')
  const [recTime,  setRecTime] = useState(0)

  const socketRef   = useRef<WebSocket | null>(null)
  const recorderRef = useRef<MediaRecorder | null>(null)
  const chunksRef   = useRef<Blob[]>([])
  const streamRef   = useRef<MediaStream | null>(null)
  const timerRef    = useRef<ReturnType<typeof setInterval> | null>(null)
  const timeRef     = useRef(0)

  // ── Init WebSocket ─────────────────────────────────────────────────────
  useEffect(() => {
    const url = getWsUrl(`/ws/stt?session_id=${encodeURIComponent(sessionId)}`)
    let ws: WebSocket

    try {
      ws = new WebSocket(url)
      socketRef.current = ws
    } catch {
      onStatusChange('error')
      return
    }

    ws.onopen  = () => onStatusChange('online')
    ws.onclose = () => onStatusChange('offline')
    ws.onerror = () => onStatusChange('error')

    ws.onmessage = (ev) => {
      try {
        const data = JSON.parse(ev.data as string)
        if (data.type === 'error') {
          onError('Voice error — please try again.')
          setStatus('idle')
          return
        }
        if (data.transcript) {
          onTranscript(data.transcript as string)
        }
        const reply = (data.text ?? data.answer ?? data.reply) as string | undefined
        if (reply) {
          // The WS pipeline returns the bot answer; delegate to parent via transcript
          // so the chat hook handles adding the bubble uniformly.
          // (If your backend only sends the transcript and sends the chat answer via REST,
          // you can remove this block.)
        }
        setStatus('idle')
      } catch {
        setStatus('idle')
      }
    }

    return () => {
      ws.close()
    }
  }, [sessionId]) // eslint-disable-line react-hooks/exhaustive-deps

  // ── Start recording ────────────────────────────────────────────────────
  const startRecording = useCallback(async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      streamRef.current = stream
      chunksRef.current = []

      const recorder = new MediaRecorder(stream, { mimeType: 'audio/webm' })
      recorderRef.current = recorder

      recorder.ondataavailable = (e) => {
        if (e.data.size > 0) chunksRef.current.push(e.data)
      }

      recorder.onstop = () => {
        if (chunksRef.current.length === 0) return
        const blob    = new Blob(chunksRef.current, { type: 'audio/webm' })
        const audioUrl = URL.createObjectURL(blob)
        onVoiceBubble(audioUrl, timeRef.current)

        const ws = socketRef.current
        if (ws && ws.readyState === WebSocket.OPEN) {
          ws.send(blob)
          setStatus('processing')
        } else {
          onError('⚠️ Not connected to voice server.')
          setStatus('idle')
        }
      }

      recorder.start()
      timeRef.current = 0
      setRecTime(0)
      setStatus('recording')

      timerRef.current = setInterval(() => {
        timeRef.current++
        setRecTime(t => t + 1)
      }, 1000)
    } catch (err) {
      const name = err instanceof Error ? err.name : 'Unknown'
      onError(`Microphone error — ${name}`)
    }
  }, [onVoiceBubble, onError])

  // ── Stop recording ─────────────────────────────────────────────────────
  const stopRecording = useCallback(() => {
    if (timerRef.current) clearInterval(timerRef.current)
    if (recorderRef.current && recorderRef.current.state !== 'inactive') {
      recorderRef.current.stop()
    }
    streamRef.current?.getTracks().forEach(t => t.stop())
    streamRef.current = null
    setRecTime(0)
  }, [])

  const toggle = useCallback(() => {
    if (status === 'recording') stopRecording()
    else if (status === 'idle') startRecording()
  }, [status, startRecording, stopRecording])

  return { status, recTime, toggle }
}
