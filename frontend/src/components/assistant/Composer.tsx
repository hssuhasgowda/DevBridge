import { ArrowUp } from 'lucide-react'
import { useEffect, useRef, type KeyboardEvent } from 'react'
import { Spinner } from '../common/Spinner'
import { ASK_MAX_QUESTION_CHARS } from '../../utils/validation'

interface ComposerProps {
  value: string
  onChange: (value: string) => void
  onSend: () => void
  busy: boolean
  disabled?: boolean
}

export function Composer({ value, onChange, onSend, busy, disabled }: ComposerProps) {
  const ref = useRef<HTMLTextAreaElement>(null)

  useEffect(() => {
    const el = ref.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, 220)}px`
  }, [value])

  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault()
      if (!busy && value.trim()) onSend()
    }
  }

  const over = value.length > ASK_MAX_QUESTION_CHARS
  const canSend = value.trim().length > 0 && !over && !busy && !disabled

  return (
    <div>
      <div className="relative rounded-2xl border border-slate-300 bg-white shadow-card transition-shadow focus-within:border-brand-500 focus-within:ring-4 focus-within:ring-brand-100">
        <label htmlFor="ask-input" className="sr-only">Your question</label>
        <textarea
          id="ask-input"
          ref={ref}
          rows={2}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={onKeyDown}
          disabled={disabled}
          placeholder="Ask about an implementation, a ticket or a design decision…"
          className="block max-h-[220px] w-full resize-none rounded-2xl bg-transparent px-4 pt-3.5 pr-16 pb-3.5 text-[15px] text-slate-900 placeholder:text-slate-400 focus:outline-none"
        />
        <button
          type="button"
          onClick={onSend}
          disabled={!canSend}
          aria-label="Send question"
          className="absolute right-2.5 bottom-2.5 flex size-10 items-center justify-center rounded-xl bg-brand-600 text-white shadow-sm transition-all hover:bg-brand-700 disabled:bg-slate-200 disabled:text-slate-400"
        >
          {busy ? <Spinner className="size-4" /> : <ArrowUp className="size-5" />}
        </button>
      </div>
      <div className="mt-1.5 flex justify-between px-1 text-xs text-slate-400">
        <span>Enter to send · Shift+Enter for a new line</span>
        <span className={over ? 'font-medium text-red-600' : ''}>{value.length}/{ASK_MAX_QUESTION_CHARS}</span>
      </div>
    </div>
  )
}
