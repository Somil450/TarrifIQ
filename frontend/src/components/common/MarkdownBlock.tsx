import React from 'react'

function renderInline(text: string): React.ReactNode[] {
  // Split on **bold**, `code`, or plain segments without dangerouslySetInnerHTML
  const parts: React.ReactNode[] = []
  const tokenRegex = /(\*\*[^*]+\*\*|`[^`]+`)/g
  let lastIndex = 0
  let match: RegExpExecArray | null
  let key = 0

  while ((match = tokenRegex.exec(text)) !== null) {
    if (match.index > lastIndex) {
      parts.push(text.slice(lastIndex, match.index))
    }
    const token = match[0]
    if (token.startsWith('**') && token.endsWith('**')) {
      const inner = token.slice(2, -2)
      parts.push(
        <strong key={key++} className="font-semibold text-white">
          {inner}
        </strong>,
      )
    } else if (token.startsWith('`') && token.endsWith('`')) {
      const inner = token.slice(1, -1)
      parts.push(
        <code
          key={key++}
          className="px-1.5 py-0.5 rounded bg-zinc-900 border border-white/10 text-emerald-300 font-mono text-[11px]"
        >
          {inner}
        </code>,
      )
    }
    lastIndex = match.index + token.length
  }
  if (lastIndex < text.length) {
    parts.push(text.slice(lastIndex))
  }
  return parts
}

export function MarkdownBlock({ content }: { content: string }) {
  const lines = (content || '').replace(/\r\n/g, '\n').split('\n')
  const blocks: React.ReactNode[] = []
  let i = 0
  let key = 0

  while (i < lines.length) {
    const line = lines[i]
    const trimmed = line.trim()

    if (!trimmed) {
      i += 1
      continue
    }

    if (/^---+$/.test(trimmed)) {
      blocks.push(<hr key={key++} className="border-white/[0.08] my-3" />)
      i += 1
      continue
    }

    // Headings (#, ##, ###, ####)
    const headingMatch = trimmed.match(/^(#{1,4})\s+(.+)$/)
    if (headingMatch) {
      const level = headingMatch[1].length
      const title = headingMatch[2].replace(/\*\*/g, '')
      blocks.push(
        <div
          key={key++}
          className={
            level <= 2
              ? 'font-display text-[13px] font-semibold text-zinc-100 border-b border-white/[0.08] pb-1.5 pt-2.5 first:pt-0'
              : 'font-mono text-[11px] uppercase tracking-[0.08em] font-semibold text-emerald-400 pt-2.5 first:pt-0'
          }
        >
          {renderInline(title)}
        </div>,
      )
      i += 1
      continue
    }

    // Markdown table
    if (trimmed.startsWith('|') && i + 1 < lines.length && lines[i + 1].trim().startsWith('|')) {
      const tableRows: string[][] = []
      while (i < lines.length && lines[i].trim().startsWith('|')) {
        const rowLine = lines[i].trim()
        const isSeparator = /^\|[\s:-]+(\|[\s:-]+)*\|?$/.test(rowLine)
        if (!isSeparator) {
          const cells = rowLine
            .replace(/^\|/, '')
            .replace(/\|$/, '')
            .split('|')
            .map((c) => c.trim())
          tableRows.push(cells)
        }
        i += 1
      }
      if (tableRows.length > 0) {
        const [header, ...body] = tableRows
        blocks.push(
          <div key={key++} className="overflow-x-auto rounded-lg border border-slate-800 my-1.5">
            <table className="w-full text-[11px] text-left">
              <thead className="bg-slate-950/70 text-slate-300">
                <tr>
                  {header.map((h, ci) => (
                    <th key={ci} className="px-2.5 py-1.5 font-medium border-b border-slate-800">
                      {renderInline(h)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70 text-slate-300">
                {body.map((r, ri) => (
                  <tr key={ri}>
                    {r.map((cell, ci) => (
                      <td key={ci} className="px-2.5 py-1.5">
                        {renderInline(cell)}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>,
        )
      }
      continue
    }

    // Unordered list
    if (/^[-*•]\s+/.test(trimmed)) {
      const items: string[] = []
      while (i < lines.length && /^[-*•]\s+/.test(lines[i].trim())) {
        items.push(lines[i].trim().replace(/^[-*•]\s+/, ''))
        i += 1
      }
      blocks.push(
        <ul key={key++} className="space-y-1 pl-4 list-disc marker:text-cyan-400 text-slate-200">
          {items.map((it, idx) => (
            <li key={idx} className="leading-relaxed">
              {renderInline(it)}
            </li>
          ))}
        </ul>,
      )
      continue
    }

    // Ordered list
    if (/^\d+\.\s+/.test(trimmed)) {
      const items: string[] = []
      while (i < lines.length && /^\d+\.\s+/.test(lines[i].trim())) {
        items.push(lines[i].trim().replace(/^\d+\.\s+/, ''))
        i += 1
      }
      blocks.push(
        <ol key={key++} className="space-y-1 pl-4 list-decimal marker:text-cyan-400 text-slate-200">
          {items.map((it, idx) => (
            <li key={idx} className="leading-relaxed">
              {renderInline(it)}
            </li>
          ))}
        </ol>,
      )
      continue
    }

    // Normal paragraph (collect consecutive non-special lines)
    const paraLines: string[] = []
    while (
      i < lines.length &&
      lines[i].trim() !== '' &&
      !/^(#{1,4})\s+/.test(lines[i].trim()) &&
      !/^[-*•]\s+/.test(lines[i].trim()) &&
      !/^\d+\.\s+/.test(lines[i].trim()) &&
      !/^---+$/.test(lines[i].trim()) &&
      !lines[i].trim().startsWith('|')
    ) {
      paraLines.push(lines[i].trim())
      i += 1
    }
    blocks.push(
      <p key={key++} className="text-slate-200 leading-relaxed">
        {renderInline(paraLines.join(' '))}
      </p>,
    )
  }

  return <div className="space-y-2 text-xs">{blocks}</div>
}
