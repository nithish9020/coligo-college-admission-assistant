import { Fragment, type ReactNode } from 'react'

/** The small part of Markdown that answers use: **bold**, *bold* (WhatsApp),
 *  links, lists and headings. Builds elements, never HTML strings. */
const inline = (text: string): ReactNode[] =>
  text
    .split(/(\*\*[^*]+\*\*|\*[^*\s][^*]*\*|\[[^\]]+\]\(https?:\/\/[^)\s]+\)|https?:\/\/[^\s)]+)/g)
    .map((part, i) => {
      const link = /^\[([^\]]+)\]\((https?:\/\/[^)]+)\)$/.exec(part)
      const url = link?.[2] ?? (/^https?:\/\//.test(part) ? part : null)
      if (url) {
        return (
          <a key={i} href={url} target='_blank' rel='noreferrer' className='text-link underline'>
            {link?.[1] ?? url}
          </a>
        )
      }
      const bold = /^\*{1,2}([^*]+)\*{1,2}$/.exec(part)
      return bold ? <strong key={i}>{bold[1]}</strong> : <Fragment key={i}>{part}</Fragment>
    })

const isRow = (line: string) => /^\s*\|.*\|\s*$/.test(line)
const cells = (line: string) =>
  line
    .trim()
    .slice(1, -1)
    .split('|')
    .map((c) => c.trim())

const Grid = ({ rows }: { rows: string[][] }) => (
  <div className='my-1 overflow-x-auto rounded-2xl border border-hairline'>
    <table className='w-full text-[12.5px]'>
      <tbody>
        {rows.map((row, r) => (
          <tr
            key={r}
            className={r === 0 ? 'bg-rail font-semibold' : 'border-t border-hairline-soft'}
          >
            {row.map((cell, c) => (
              <td key={c} className='px-3 py-1.5 align-top'>
                {inline(cell)}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  </div>
)

export const RichText = ({ text }: { text: string }) => {
  const blocks: ReactNode[] = []
  const lines = text.split('\n')
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i]
    if (isRow(line)) {
      const rows: string[][] = []
      for (; i < lines.length && isRow(lines[i]); i++) {
        if (!/^[\s|:-]+$/.test(lines[i])) rows.push(cells(lines[i]))
      }
      i--
      blocks.push(<Grid key={i} rows={rows} />)
      continue
    }
    const item = /^\s*(?:[-•*]|(\d+[.)]))\s+(.*)$/.exec(line)
    const note = /^_(.+)_$/.exec(line.trim())
    const heading = /^#{1,4}\s+(.*)$/.exec(line)
    if (item) {
      blocks.push(
        <p key={i} className='flex gap-2'>
          <span className='shrink-0 text-ink-faint'>{item[1] ?? '•'}</span>
          <span className='min-w-0'>{inline(item[2])}</span>
        </p>
      )
    } else if (heading) {
      blocks.push(
        <p key={i} className='pt-1 font-semibold'>
          {inline(heading[1])}
        </p>
      )
    } else if (note) {
      blocks.push(
        <p key={i} className='text-[12.5px] text-ink-muted'>
          {inline(note[1])}
        </p>
      )
    } else if (line.trim()) {
      blocks.push(<p key={i}>{inline(line)}</p>)
    }
  }
  return <div className='space-y-1.5 text-[13.5px] leading-relaxed break-words'>{blocks}</div>
}
