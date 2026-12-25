import { ChevronRight, Menu, Search, UserRound } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import type { ApiStatus } from '../../hooks/useApiHealth'
import { ApiStatusPill } from './ApiStatusPill'
import { ALL_NAV_ITEMS } from './nav'

export function TopBar({ apiStatus, onOpenMobileNav }: { apiStatus: ApiStatus; onOpenMobileNav: () => void }) {
  const location = useLocation()
  const navigate = useNavigate()
  const [query, setQuery] = useState('')
  const inputRef = useRef<HTMLInputElement>(null)

  const current = ALL_NAV_ITEMS.find((i) => (i.to === '/' ? location.pathname === '/' : location.pathname.startsWith(i.to)))

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        inputRef.current?.focus()
      }
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [])

  const submit = (event: FormEvent) => {
    event.preventDefault()
    const trimmed = query.trim()
    if (!trimmed) return
    navigate(`/search?q=${encodeURIComponent(trimmed)}`)
    setQuery('')
    inputRef.current?.blur()
  }

  return (
    <header className="sticky top-0 z-30 flex h-16 shrink-0 items-center gap-3 border-b border-line bg-white/85 px-4 backdrop-blur sm:px-6">
      <button type="button" onClick={onOpenMobileNav} className="btn-icon btn-ghost lg:hidden" aria-label="Open navigation">
        <Menu className="size-5" />
      </button>

      <nav aria-label="Breadcrumb" className="hidden min-w-0 items-center gap-1.5 text-sm sm:flex">
        <Link to="/" className="text-slate-500 hover:text-slate-800">DevBridge</Link>
        <ChevronRight className="size-3.5 text-slate-300" aria-hidden />
        <span className="truncate font-medium text-slate-900">{current?.label ?? 'Not found'}</span>
      </nav>
      <span className="truncate text-sm font-semibold text-slate-900 sm:hidden">{current?.label ?? 'DevBridge'}</span>

      <form onSubmit={submit} role="search" className="relative mx-auto hidden w-full max-w-md md:block">
        <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-slate-400" aria-hidden />
        <input
          ref={inputRef}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          maxLength={500}
          placeholder="Search engineering knowledge…"
          aria-label="Global search"
          className="input bg-slate-50 pr-14 pl-9"
        />
        <kbd className="pointer-events-none absolute top-1/2 right-2.5 -translate-y-1/2 rounded border border-line bg-white px-1.5 py-0.5 font-sans text-[11px] text-slate-400">
          Ctrl K
        </kbd>
      </form>

      <div className="ml-auto flex items-center gap-2 md:ml-0">
        <Link to="/search" className="btn-icon btn-ghost md:hidden" aria-label="Search">
          <Search className="size-5" />
        </Link>
        <ApiStatusPill status={apiStatus} />
        <span
          className="flex size-9 items-center justify-center rounded-full bg-brand-100 text-brand-700"
          title="Profile placeholder. DevBridge has no authentication yet."
        >
          <UserRound className="size-[18px]" aria-hidden />
          <span className="sr-only">Profile placeholder</span>
        </span>
      </div>
    </header>
  )
}
