import { useRef } from 'react'

const SESSION_KEY = 'ngoab_session_id'

const makeId = (): string =>
  (typeof crypto !== 'undefined' && crypto.randomUUID?.())
    || `sess-${Date.now()}-${Math.random().toString(16).slice(2)}`

const load = (): string => {
  try {
    return localStorage.getItem(SESSION_KEY) || ''
  } catch {
    return ''
  }
}

const save = (id: string) => {
  try {
    localStorage.setItem(SESSION_KEY, id)
  } catch { /* ignore */ }
}

export function useSession() {
  const idRef = useRef<string>(load() || (() => { const id = makeId(); save(id); return id })())

  const reset = () => {
    const id = makeId()
    save(id)
    idRef.current = id
  }

  return { sessionId: idRef.current, reset }
}
