import { Fragment, type ReactNode } from 'react'

const TOKEN = /(\[S\d+(?:\s*,\s*S\d+)*\]|\*\*[^*]+\*\*|`[^`]+`)/g

function inline(text: string, knownIds: Set<string>, onCite: (id: string) => void): ReactNode[] {
  return text.split(TOKEN).map((part, index) => {
    if (part.startsWith('[S')) {
      const ids = part.slice(1, -1).split(',').map((s) => s.trim())
      return (
        <Fragment key={index}>
          {ids.map((id) =>
            knownIds.has(id) ? (
              <button
                key={id}
                type="button"
                onClick={() => onCite(id)}
                className="mx-0.5 inline-flex -translate-y-px items-center rounded-md bg-brand-100 px-1.5 text-xs font-semibold text-brand-800 transition-colors hover:bg-brand-200"
                aria-label={`Show source ${id}`}
              >
                {id}
              </button>
            ) : (
              <span key={id} className="mx-0.5 text-xs text-slate-400">[{id}]</span>
            ),
          )}
        </Fragment>
      )
    }
    if (part.startsWith('**')) return <strong key={index} className="font-semibold text-slate-900">{part.slice(2, -2)}</strong>
    if (part.startsWith('`')) return <code key={index} className="rounded bg-slate-100 px-1 py-0.5 font-mono text-[13px] text-slate-800">{part.slice(1, -1)}</code>
    return <Fragment key={index}>{part}</Fragment>
  })
}

/** Renders model text safely: paragraphs, bullets, bold, code and clickable [S#] markers. */
export function AnswerText({ text, sourceIds, onCite }: { text: string; sourceIds: string[]; onCite: (id: string) => void }) {
  const known = new Set(sourceIds)
  const blocks = text.split(/\n{2,}/)
  return (
    <div className="space-y-3 text-[15px] leading-relaxed text-slate-700">
      {blocks.map((block, index) => {
        const lines = block.split('\n')
        const isList = lines.every((l) => /^\s*([-*•]|\d+\.)\s+/.test(l))
        if (isList) {
          const ordered = /^\s*\d+\./.test(lines[0])
          const Tag = ordered ? 'ol' : 'ul'
          return (
            <Tag key={index} className={`space-y-1 pl-5 ${ordered ? 'list-decimal' : 'list-disc'} marker:text-slate-400`}>
              {lines.map((line, i) => (
                <li key={i}>{inline(line.replace(/^\s*([-*•]|\d+\.)\s+/, ''), known, onCite)}</li>
              ))}
            </Tag>
          )
        }
        return (
          <p key={index} className="whitespace-pre-wrap">
            {inline(block, known, onCite)}
          </p>
        )
      })}
    </div>
  )
}
