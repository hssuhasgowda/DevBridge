import { Compass } from 'lucide-react'
import { Link } from 'react-router-dom'
import { EmptyState } from '../components/common/EmptyState'
import { useDocumentTitle } from '../hooks/useDocumentTitle'

export function NotFoundPage() {
  useDocumentTitle('Page not found')
  return (
    <div className="mx-auto max-w-3xl px-4 py-16">
      <div className="card">
        <EmptyState icon={Compass} title="Page not found" description="This address does not match any DevBridge page." action={<Link to="/" className="btn-primary">Back to overview</Link>} />
      </div>
    </div>
  )
}
