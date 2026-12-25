import { ArrowUpRight, Database, FileUp, Search, Sparkles, type LucideIcon } from 'lucide-react'
import { Link } from 'react-router-dom'

const ACTIONS: { to: string; icon: LucideIcon; title: string; text: string }[] = [
  { to: '/documents', icon: FileUp, title: 'Upload a document', text: 'Index a PDF so it can be searched and cited.' },
  { to: '/search', icon: Search, title: 'Search knowledge', text: 'Find passages across your documents.' },
  { to: '/assistant', icon: Sparkles, title: 'Ask the assistant', text: 'Get a sourced answer to an engineering question.' },
  { to: '/knowledge', icon: Database, title: 'Add knowledge', text: 'Capture a problem and its solution.' },
]

export function QuickActions() {
  return (
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      {ACTIONS.map(({ to, icon: Icon, title, text }) => (
        <Link key={to} to={to} className="card card-hover group flex flex-col p-5">
          <span className="mb-4 flex size-10 items-center justify-center rounded-xl bg-ink-900 text-brand-300 transition-colors group-hover:bg-brand-600 group-hover:text-white"><Icon className="size-5" aria-hidden /></span>
          <p className="flex items-center justify-between text-sm font-semibold text-slate-900">
            {title}
            <ArrowUpRight className="size-4 text-slate-300 transition-all group-hover:translate-x-0.5 group-hover:-translate-y-0.5 group-hover:text-brand-600" aria-hidden />
          </p>
          <p className="mt-1 text-sm text-slate-500">{text}</p>
        </Link>
      ))}
    </div>
  )
}
