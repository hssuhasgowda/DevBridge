import { PanelLeftClose, PanelLeftOpen, X } from 'lucide-react'
import { NavLink } from 'react-router-dom'
import { LogoMark } from './Logo'
import { NAV_GROUPS } from './nav'

interface SidebarProps {
  collapsed: boolean
  onToggleCollapsed: () => void
  mobileOpen: boolean
  onCloseMobile: () => void
}

function SidebarContent({ collapsed, onNavigate }: { collapsed: boolean; onNavigate?: () => void }) {
  return (
    <div className="flex h-full flex-col">
      <div className={`flex h-16 shrink-0 items-center gap-3 border-b border-white/5 ${collapsed ? 'justify-center px-2' : 'px-4'}`}>
        <LogoMark />
        {!collapsed && (
          <div className="min-w-0 leading-tight">
            <p className="text-[15px] font-semibold tracking-tight text-white">DevBridge</p>
            <p className="text-[10.5px] whitespace-nowrap text-ink-400">Engineering knowledge. Connected.</p>
          </div>
        )}
      </div>

      <nav className="flex-1 space-y-6 overflow-y-auto px-3 py-5" aria-label="Main">
        {NAV_GROUPS.map((group) => (
          <div key={group.heading}>
            {collapsed ? (
              <div className="mx-3 mb-2 border-t border-white/5" />
            ) : (
              <p className="mb-2 px-3 text-[11px] font-semibold tracking-wider text-ink-400 uppercase">{group.heading}</p>
            )}
            <ul className="space-y-0.5">
              {group.items.map(({ to, label, icon: Icon }) => (
                <li key={to}>
                  <NavLink
                    to={to}
                    end={to === '/'}
                    onClick={onNavigate}
                    title={collapsed ? label : undefined}
                    className={({ isActive }) =>
                      `group relative flex items-center gap-3 rounded-lg py-2 text-sm font-medium transition-colors ${
                        collapsed ? 'justify-center px-2' : 'px-3'
                      } ${isActive ? 'bg-white/10 text-white' : 'text-ink-300 hover:bg-white/5 hover:text-white'}`
                    }
                  >
                    {({ isActive }) => (
                      <>
                        {isActive && <span className="absolute top-1.5 bottom-1.5 left-0 w-0.5 rounded-full bg-brand-400" />}
                        <Icon className={`size-[18px] shrink-0 ${isActive ? 'text-brand-300' : ''}`} aria-hidden />
                        {!collapsed && <span className="truncate">{label}</span>}
                        {collapsed && <span className="sr-only">{label}</span>}
                      </>
                    )}
                  </NavLink>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </nav>

      {!collapsed && (
        <div className="m-3 rounded-xl border border-white/5 bg-white/[0.03] p-3.5">
          <p className="text-xs font-semibold text-white">Default workspace</p>
          <p className="mt-0.5 text-xs text-ink-400">Answers cite the documents you upload.</p>
        </div>
      )}
    </div>
  )
}

export function Sidebar({ collapsed, onToggleCollapsed, mobileOpen, onCloseMobile }: SidebarProps) {
  return (
    <>
      <aside
        className={`relative hidden shrink-0 bg-ink-900 transition-[width] duration-200 lg:block ${collapsed ? 'w-[68px]' : 'w-64'}`}
      >
        <SidebarContent collapsed={collapsed} />
        <button
          type="button"
          onClick={onToggleCollapsed}
          className="absolute right-3 bottom-3 rounded-lg p-1.5 text-ink-400 hover:bg-white/10 hover:text-white"
          style={collapsed ? { right: 'auto', left: '50%', transform: 'translateX(-50%)' } : undefined}
          aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
        >
          {collapsed ? <PanelLeftOpen className="size-[18px]" /> : <PanelLeftClose className="size-[18px]" />}
        </button>
      </aside>

      {mobileOpen && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 animate-fade-in bg-ink-950/60" onClick={onCloseMobile} aria-hidden />
          <aside className="relative h-full w-72 max-w-[85vw] animate-fade-in bg-ink-900 shadow-pop">
            <button
              type="button"
              onClick={onCloseMobile}
              className="absolute top-4 right-3 rounded-lg p-1.5 text-ink-300 hover:bg-white/10 hover:text-white"
              aria-label="Close navigation"
            >
              <X className="size-5" />
            </button>
            <SidebarContent collapsed={false} onNavigate={onCloseMobile} />
          </aside>
        </div>
      )}
    </>
  )
}
