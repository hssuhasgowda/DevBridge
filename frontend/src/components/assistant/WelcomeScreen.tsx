import { FileSearch, Quote, ShieldCheck, Sparkles } from 'lucide-react'

const PROMPTS = [
  'How do we handle retries for failed notifications?',
  'What approach did we use to validate duplicate invoices?',
  'Summarise the rollback steps for a failed database migration.',
  'Which ticket mentions the payment timeout, and what was the fix?',
]

const POINTS = [
  { icon: FileSearch, title: 'Searches your PDFs', text: 'Hybrid retrieval finds the relevant passages first.' },
  { icon: Quote, title: 'Cites every claim', text: 'Answers reference numbered sources you can open.' },
  { icon: ShieldCheck, title: 'Says when it does not know', text: 'Weak evidence produces a clear insufficient-evidence reply.' },
]

export function WelcomeScreen({ onPick }: { onPick: (prompt: string) => void }) {
  return (
    <div className="mx-auto flex max-w-3xl flex-col items-center px-4 py-10 text-center sm:py-16">
      <span className="mb-5 flex size-14 items-center justify-center rounded-2xl bg-gradient-to-br from-brand-500 to-brand-700 text-white shadow-lg shadow-brand-500/25">
        <Sparkles className="size-7" aria-hidden />
      </span>
      <h2 className="text-2xl font-semibold sm:text-3xl">Ask your engineering knowledge</h2>
      <p className="mt-2 max-w-xl text-slate-500">Questions are answered only from documents you have uploaded, with sources attached.</p>

      <div className="mt-8 grid w-full gap-2.5 sm:grid-cols-2">
        {PROMPTS.map((prompt) => (
          <button key={prompt} type="button" onClick={() => onPick(prompt)} className="card card-hover p-4 text-left text-sm text-slate-700 hover:text-slate-900">
            {prompt}
          </button>
        ))}
      </div>

      <ul className="mt-10 grid w-full gap-4 text-left sm:grid-cols-3">
        {POINTS.map(({ icon: Icon, title, text }) => (
          <li key={title} className="flex gap-3">
            <Icon className="mt-0.5 size-5 shrink-0 text-brand-600" aria-hidden />
            <div>
              <p className="text-sm font-semibold text-slate-900">{title}</p>
              <p className="text-xs text-slate-500">{text}</p>
            </div>
          </li>
        ))}
      </ul>
    </div>
  )
}
