import { Copy, Plus, Settings2 } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { ask } from '../api/assistantApi'
import { toApiError } from '../api/client'
import { getConversation } from '../api/conversationsApi'
import { AssistantBubble, ErrorBubble, ThinkingBubble, UserBubble } from '../components/assistant/ChatMessage'
import { Composer } from '../components/assistant/Composer'
import { WelcomeScreen } from '../components/assistant/WelcomeScreen'
import { Notice } from '../components/common/Notice'
import { Spinner } from '../components/common/Spinner'
import { useSession } from '../context/sessionContext'
import { useToast } from '../context/toastContext'
import { useDocumentTitle } from '../hooks/useDocumentTitle'
import type { ConversationResponse } from '../types/api'
import type { ChatMessage } from '../types/session'

let messageCounter = 0
const nextId = () => `m${Date.now()}-${messageCounter++}`

function friendlyError(code: string | null, status: number | null, message: string): string {
  switch (code) {
    case 'llm_not_configured':
      return 'The AI model is not configured on the server. Set ANTHROPIC_API_KEY in the backend environment and restart it. Search and documents still work.'
    case 'llm_rate_limited':
      return 'The model provider is rate limiting requests. Wait a moment and retry.'
    case 'llm_timeout':
    case 'search_timeout':
      return 'The request timed out. Try again, or turn reranking off in settings.'
    case 'context_too_large':
      return 'This conversation and its evidence no longer fit the model context window. Start a new conversation.'
    case 'conversation_full':
      return 'This conversation reached its message limit. Start a new conversation to continue.'
    case 'conversation_not_found':
      return 'This conversation no longer exists on the server. Start a new conversation.'
    default:
      return status === null ? message : message || 'The assistant could not answer. Please try again.'
  }
}

function rebuild(conversation: ConversationResponse): ChatMessage[] {
  return conversation.messages.map((m) => {
    const details = m.details ?? {}
    const citations = Array.isArray(details.citations) ? (details.citations as NonNullable<ChatMessage['restoredCitations']>) : undefined
    return {
      id: nextId(),
      role: m.role,
      content: m.content,
      createdAt: new Date(m.created_at).getTime(),
      restoredCitations: citations,
      restoredStatus: typeof details.status === 'string' ? details.status : undefined,
    }
  })
}

export function AssistantPage() {
  useDocumentTitle('AI Assistant')
  const { notify } = useToast()
  const { chat, setChat, resetChat, recordConversation } = useSession()
  const [params, setParams] = useSearchParams()
  const [input, setInput] = useState('')
  const [rerank, setRerank] = useState(true)
  const [showSettings, setShowSettings] = useState(false)
  const [blockedReason, setBlockedReason] = useState<string | null>(null)
  const endRef = useRef<HTMLDivElement>(null)
  const chatRef = useRef(chat)

  useEffect(() => {
    chatRef.current = chat
  })

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [chat.messages.length, chat.pending])

  // A conversation chosen on the Conversations page arrives as URL parameters;
  // they stay in the URL (and show the loading state) until the fetch settles.
  const restoreId = params.get('conversation')
  const restoreProject = Number(params.get('project'))
  const restoring = Boolean(restoreId)

  useEffect(() => {
    if (!restoreId) return
    const finish = () => setParams({}, { replace: true })
    if (!Number.isInteger(restoreProject) || restoreProject < 1) {
      queueMicrotask(finish)
      return
    }
    let active = true
    getConversation(restoreId, restoreProject).then(
      (conversation) => {
        if (!active) return
        setChat({ conversationId: conversation.conversation_id, projectId: conversation.project_id, messages: rebuild(conversation), pending: false })
        setBlockedReason(null)
        finish()
      },
      (failure: unknown) => {
        if (!active) return
        notify('error', 'Could not open conversation', toApiError(failure).message)
        finish()
      },
    )
    return () => {
      active = false
    }
  }, [restoreId, restoreProject, setParams, setChat, notify])

  const send = useCallback(
    async (text: string) => {
      const question = text.trim()
      if (!question || chatRef.current.pending) return
      const base = chatRef.current
      const userMessage: ChatMessage = { id: nextId(), role: 'user', content: question, createdAt: Date.now() }
      setChat((c) => ({ ...c, pending: true, messages: [...c.messages.filter((m) => m.role !== 'error'), userMessage] }))
      setInput('')
      try {
        const response = await ask({
          question,
          rerank,
          ...(base.conversationId ? { conversation_id: base.conversationId } : {}),
          ...(base.conversationId && base.projectId ? { project_id: base.projectId } : {}),
        })
        recordConversation(response.conversation_id, response.project_id, question)
        const answer: ChatMessage = { id: nextId(), role: 'assistant', content: response.answer, createdAt: Date.now(), response }
        setChat((c) => ({ conversationId: response.conversation_id, projectId: response.project_id, pending: false, messages: [...c.messages, answer] }))
        setBlockedReason(null)
      } catch (failure) {
        const error = toApiError(failure)
        const content = friendlyError(error.code, error.status, error.message)
        if (error.code === 'llm_not_configured') setBlockedReason(content)
        const errorMessage: ChatMessage = { id: nextId(), role: 'error', content, createdAt: Date.now(), retryQuestion: question }
        setChat((c) => ({ ...c, pending: false, messages: [...c.messages, errorMessage] }))
      }
    },
    [rerank, recordConversation, setChat],
  )

  const retry = (question: string) => {
    setChat((c) => ({ ...c, messages: c.messages.filter((m) => m.role !== 'error').slice(0, -1) }))
    void send(question)
  }

  const copyId = async () => {
    if (!chat.conversationId) return
    try {
      await navigator.clipboard.writeText(chat.conversationId)
      notify('success', 'Conversation ID copied')
    } catch {
      notify('error', 'Could not copy', 'Clipboard access was denied.')
    }
  }

  const empty = chat.messages.length === 0

  return (
    <div className="flex h-full flex-col">
      <div className="flex shrink-0 flex-wrap items-center gap-2 border-b border-line bg-white px-4 py-2.5 sm:px-6">
        <div className="min-w-0 flex-1">
          {chat.conversationId ? (
            <button type="button" onClick={copyId} className="group inline-flex max-w-full items-center gap-2 rounded-md text-xs text-slate-500 hover:text-slate-800" title="Copy conversation ID">
              <span>Conversation</span>
              <code className="truncate rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px]">{chat.conversationId}</code>
              <Copy className="size-3 opacity-0 transition-opacity group-hover:opacity-100" aria-hidden />
            </button>
          ) : (
            <span className="text-xs text-slate-500">New conversation</span>
          )}
        </div>
        <button type="button" className="btn-ghost btn-sm" onClick={() => setShowSettings((s) => !s)} aria-expanded={showSettings}>
          <Settings2 className="size-4" /> Settings
        </button>
        <button type="button" className="btn-secondary btn-sm" onClick={() => { resetChat(); setBlockedReason(null) }} disabled={empty && !chat.conversationId}>
          <Plus className="size-4" /> New chat
        </button>
      </div>

      {showSettings && (
        <div className="shrink-0 animate-fade-in border-b border-line bg-slate-50 px-4 py-3 sm:px-6">
          <label className="flex cursor-pointer items-center gap-2 text-sm text-slate-700">
            <input type="checkbox" checked={rerank} onChange={(e) => setRerank(e.target.checked)} className="size-4 rounded border-slate-300 accent-brand-600" />
            Rerank retrieved passages
            <span className="text-xs text-slate-400">(more precise evidence, slightly slower)</span>
          </label>
        </div>
      )}

      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto max-w-3xl space-y-6 px-4 py-6 sm:px-6">
          {blockedReason && (
            <Notice tone="warning" title="AI answering is not available">
              {blockedReason}
            </Notice>
          )}
          {restoring && (
            <div className="flex items-center justify-center gap-2 py-16 text-sm text-slate-500"><Spinner /> Loading conversation…</div>
          )}
          {!restoring && empty && !chat.pending && <WelcomeScreen onPick={(prompt) => void send(prompt)} />}
          {chat.messages.map((message) =>
            message.role === 'user' ? (
              <UserBubble key={message.id} message={message} />
            ) : message.role === 'error' ? (
              <ErrorBubble key={message.id} message={message} onRetry={retry} busy={chat.pending} />
            ) : (
              <AssistantBubble key={message.id} message={message} />
            ),
          )}
          {chat.pending && <ThinkingBubble />}
          <div ref={endRef} />
        </div>
      </div>

      <div className="shrink-0 border-t border-line bg-white/90 px-4 py-3 backdrop-blur sm:px-6">
        <div className="mx-auto max-w-3xl">
          <Composer value={input} onChange={setInput} onSend={() => void send(input)} busy={chat.pending} disabled={restoring} />
        </div>
      </div>
    </div>
  )
}
