import { Fragment } from 'react'

function escape(text: string): string {
  return text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

/** Wraps query terms in <mark>. Renders text nodes only, never raw HTML. */
export function Highlight({ text, query }: { text: string; query: string }) {
  const terms = [...new Set(query.toLowerCase().split(/\s+/).filter((t) => t.length >= 3))]
  if (terms.length === 0) return <>{text}</>
  const pattern = new RegExp(`(${terms.map(escape).join('|')})`, 'gi')
  return (
    <>
      {text.split(pattern).map((part, index) => (
        <Fragment key={index}>
          {index % 2 === 1 ? <mark className="rounded-sm bg-brand-100 px-0.5 text-brand-900">{part}</mark> : part}
        </Fragment>
      ))}
    </>
  )
}
