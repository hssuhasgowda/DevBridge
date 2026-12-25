import { Database, FileText, LayoutDashboard, MessagesSquare, Search, Sparkles, type LucideIcon } from 'lucide-react'

export interface NavItem {
  to: string
  label: string
  icon: LucideIcon
  description: string
}

export interface NavGroup {
  heading: string
  items: NavItem[]
}

export const NAV_GROUPS: NavGroup[] = [
  {
    heading: 'Workspace',
    items: [
      { to: '/', label: 'Overview', icon: LayoutDashboard, description: 'Your engineering knowledge at a glance' },
      { to: '/assistant', label: 'AI Assistant', icon: Sparkles, description: 'Ask questions grounded in your documents' },
      { to: '/search', label: 'Search', icon: Search, description: 'Hybrid search across ingested documents' },
    ],
  },
  {
    heading: 'Knowledge',
    items: [
      { to: '/documents', label: 'Documents', icon: FileText, description: 'Upload and index PDF documents' },
      { to: '/knowledge', label: 'Knowledge Base', icon: Database, description: 'Structured implementation records' },
    ],
  },
  {
    heading: 'Activity',
    items: [
      { to: '/conversations', label: 'Conversations', icon: MessagesSquare, description: 'Assistant conversations from this session' },
    ],
  },
]

export const ALL_NAV_ITEMS = NAV_GROUPS.flatMap((g) => g.items)
