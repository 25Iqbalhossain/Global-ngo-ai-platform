export type MessageType = 'user' | 'bot' | 'system'

export interface ChatMessage {
  id: string
  type: MessageType
  text: string
  isVoice?: boolean
  audioUrl?: string
  duration?: number   // seconds
  isStreaming?: boolean
}

export interface ChatResponse {
  answer: string
  sources: string[]
  context_chunks: number
  session_id: string
}

export interface StreamChunk {
  type: 'chunk' | 'done' | 'error'
  text?: string
  sources?: string[]
}
