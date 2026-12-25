import { useState, type FormEvent } from 'react'
import { ApiError, toApiError } from '../../api/client'
import { InlineError } from '../common/ErrorState'
import { Spinner } from '../common/Spinner'
import type { KnowledgeInput } from '../../types/api'
import { KNOWLEDGE_LIMITS, validateKnowledge, type KnowledgeErrors } from '../../utils/validation'

interface KnowledgeFormProps {
  formId: string
  initial?: KnowledgeInput
  onSubmit: (values: KnowledgeInput) => Promise<void>
  onBusyChange?: (busy: boolean) => void
}

const EMPTY: KnowledgeInput = { title: '', technology: '', module: '', problem: '', solution: '' }

export function KnowledgeForm({ formId, initial, onSubmit, onBusyChange }: KnowledgeFormProps) {
  const [values, setValues] = useState<KnowledgeInput>(initial ?? EMPTY)
  const [errors, setErrors] = useState<KnowledgeErrors>({})
  const [touched, setTouched] = useState<Partial<Record<keyof KnowledgeInput, boolean>>>({})
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<ApiError | null>(null)

  const update = (key: keyof KnowledgeInput, value: string) => {
    const next = { ...values, [key]: value }
    setValues(next)
    if (touched[key]) setErrors(validateKnowledge(next))
  }

  const blur = (key: keyof KnowledgeInput) => {
    setTouched((t) => ({ ...t, [key]: true }))
    setErrors(validateKnowledge(values))
  }

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    const found = validateKnowledge(values)
    setErrors(found)
    setTouched({ title: true, technology: true, module: true, problem: true, solution: true })
    if (Object.keys(found).length > 0) return
    setBusy(true)
    onBusyChange?.(true)
    setFailure(null)
    try {
      await onSubmit({
        title: values.title.trim(),
        technology: values.technology.trim(),
        module: values.module.trim(),
        problem: values.problem.trim(),
        solution: values.solution.trim(),
      })
    } catch (error) {
      const apiError = toApiError(error)
      setFailure(apiError)
      const server: KnowledgeErrors = {}
      for (const [field, message] of Object.entries(apiError.fieldErrors)) {
        if (field in KNOWLEDGE_LIMITS) server[field as keyof KnowledgeInput] = message
      }
      if (Object.keys(server).length > 0) setErrors(server)
    } finally {
      setBusy(false)
      onBusyChange?.(false)
    }
  }

  const field = (key: keyof KnowledgeInput, label: string, hint: string, rows?: number) => {
    const id = `${formId}-${key}`
    const error = touched[key] ? errors[key] : errors[key] && failure ? errors[key] : undefined
    const common = {
      id,
      value: values[key],
      disabled: busy,
      'aria-invalid': Boolean(error),
      'aria-describedby': `${id}-help`,
      className: `input ${error ? 'input-error' : ''}`,
      onChange: (e: { target: { value: string } }) => update(key, e.target.value),
      onBlur: () => blur(key),
    }
    return (
      <div>
        <label htmlFor={id} className="field-label">{label}</label>
        {rows ? <textarea rows={rows} {...common} className={`${common.className} resize-y`} /> : <input type="text" {...common} />}
        <p id={`${id}-help`} className={error ? 'field-error' : 'field-hint'}>{error ?? hint}</p>
      </div>
    )
  }

  return (
    <form id={formId} onSubmit={submit} noValidate className="space-y-4">
      {failure && !Object.keys(failure.fieldErrors).length && <InlineError message={failure.message} />}
      {field('title', 'Title', '5 to 150 characters. A short name for the implementation.')}
      <div className="grid gap-4 sm:grid-cols-2">
        {field('technology', 'Technology', 'For example Python, React, PostgreSQL (2 to 50).')}
        {field('module', 'Module', 'The area of the system it belongs to (2 to 100).')}
      </div>
      {field('problem', 'Problem', 'What needed solving? At least 10 characters.', 4)}
      {field('solution', 'Solution', 'How was it solved? At least 10 characters.', 6)}
      {busy && (
        <p className="flex items-center gap-2 text-sm text-slate-500"><Spinner className="size-4" /> Saving…</p>
      )}
    </form>
  )
}
