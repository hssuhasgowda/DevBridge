import { createContext, useContext } from 'react'
import type { ChatState, SessionConversation, UploadRecord } from '../types/session'

export interface SessionApi {
  conversations: SessionConversation[]
  uploads: UploadRecord[]
  chat: ChatState
  setChat: (update: ChatState | ((current: ChatState) => ChatState)) => void
  resetChat: () => void
  recordConversation: (id: string, projectId: number, title: string) => void
  forgetConversation: (id: string) => void
  recordUpload: (upload: UploadRecord) => void
  replaceUpload: (upload: UploadRecord) => void
}

export const SessionContext = createContext<SessionApi | null>(null)

export function useSession(): SessionApi {
  const value = useContext(SessionContext)
  if (!value) throw new Error('useSession must be used inside SessionProvider')
  return value
}
