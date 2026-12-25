import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import type { ChatState, SessionConversation, UploadRecord } from '../types/session'
import { SessionContext, type SessionApi } from './sessionContext'

// The backend cannot list conversations or documents, so the browser remembers
// the ones created in this tab. sessionStorage clears when the tab closes.
const CONVERSATIONS_KEY = 'devbridge.session.conversations'
const UPLOADS_KEY = 'devbridge.session.uploads'
const EMPTY_CHAT: ChatState = { conversationId: null, projectId: null, messages: [], pending: false }

function load<T>(key: string): T[] {
  try {
    const raw = sessionStorage.getItem(key)
    return raw ? (JSON.parse(raw) as T[]) : []
  } catch {
    return []
  }
}

function persist(key: string, value: unknown): void {
  try {
    sessionStorage.setItem(key, JSON.stringify(value))
  } catch {
    // Storage full or unavailable: the in-memory state still works.
  }
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const [conversations, setConversations] = useState<SessionConversation[]>(() =>
    load<SessionConversation>(CONVERSATIONS_KEY),
  )
  const [uploads, setUploads] = useState<UploadRecord[]>(() => load<UploadRecord>(UPLOADS_KEY))
  const [chat, setChatState] = useState<ChatState>(EMPTY_CHAT)

  useEffect(() => persist(CONVERSATIONS_KEY, conversations), [conversations])
  useEffect(() => persist(UPLOADS_KEY, uploads), [uploads])

  const setChat = useCallback<SessionApi['setChat']>((update) => setChatState(update), [])
  const resetChat = useCallback(() => setChatState(EMPTY_CHAT), [])

  const recordConversation = useCallback((id: string, projectId: number, title: string) => {
    const now = Date.now()
    setConversations((current) => {
      const existing = current.find((c) => c.id === id)
      if (existing) {
        return [
          { ...existing, updatedAt: now },
          ...current.filter((c) => c.id !== existing.id),
        ]
      }
      return [
        {
          id,
          projectId,
          title: title.slice(0, 120),
          createdAt: now,
          updatedAt: now,
        },
        ...current,
      ]
    })
  }, [])

  const forgetConversation = useCallback((id: string) => {
    setConversations((current) => current.filter((c) => c.id !== id))
    setChatState((current) => (current.conversationId === id ? EMPTY_CHAT : current))
  }, [])

  const recordUpload = useCallback((upload: UploadRecord) => {
    setUploads((current) => [upload, ...current])
  }, [])

  const replaceUpload = useCallback((upload: UploadRecord) => {
    setUploads((current) => current.map((u) => (u.id === upload.id ? upload : u)))
  }, [])

  const value = useMemo<SessionApi>(
    () => ({
      conversations,
      uploads,
      chat,
      setChat,
      resetChat,
      recordConversation,
      forgetConversation,
      recordUpload,
      replaceUpload,
    }),
    [conversations, uploads, chat, setChat, resetChat, recordConversation, forgetConversation, recordUpload, replaceUpload],
  )

  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>
}
