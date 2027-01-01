import { useEffect, useRef, useState, type FormEvent } from 'react'
import { ArrowUp, FileText, Lock, Sparkles } from 'lucide-react'
import { RichText } from '@/components/common/RichText'
import { PageHeader } from '@/components/layout/PageHeader'
import { Button } from '@/components/ui/button'
import { api, errorText } from '@/lib/api'
import { useColleges, useSelectedCollege } from '@/lib/hooks'
import type { AskResponse } from '@/lib/types'

type Turn = { question: string; result?: AskResponse; error?: string }

/** The sources the answer cites, or all of them if it cites none. */
const citedSources = ({ answer, sources }: AskResponse) => {
  const cited = new Set(
    [...answer.matchAll(/\[([\d,\s]+)\]/g)].flatMap((m) => m[1].split(',').map(Number))
  )
  const all = sources.map((source, i) => ({ source, n: i + 1 }))
  const used = all.filter(({ n }) => cited.has(n))
  return used.length ? used : all
}

const Sources = ({ result }: { result: AskResponse }) => (
  <ol className='mt-4 space-y-1.5 border-t border-hairline-soft pt-3'>
    {citedSources(result).map(({ source: s, n }) => (
      <li key={n}>
        <details className='group rounded-2xl px-3 py-2 open:bg-rail hover:bg-rail'>
          <summary className='flex cursor-pointer list-none items-center gap-2 text-[12.5px]'>
            <span className='text-ink-muted tabular-nums'>[{n}]</span>
            <FileText className='h-3.5 w-3.5 shrink-0 text-brand' />
            <span className='truncate font-medium'>{s.title}</span>
            <span className='truncate text-ink-muted'>{s.college_name ?? 'Official TNEA'}</span>
            {s.visibility === 'INTERNAL' && (
              <span className='ml-auto flex shrink-0 items-center gap-1 text-ink-muted'>
                <Lock className='h-3 w-3' /> Staff only
              </span>
            )}
          </summary>
          <p className='mt-2 text-[12.5px] whitespace-pre-wrap text-ink-muted'>{s.excerpt}</p>
        </details>
      </li>
    ))}
  </ol>
)

const AskPage = () => {
  const college_id = useSelectedCollege()
  const { data: colleges = [] } = useColleges()
  const scope = colleges.find((c) => c.id === college_id)?.college_name
  const [turns, setTurns] = useState<Turn[]>([])
  const [question, setQuestion] = useState('')
  const end = useRef<HTMLDivElement>(null)
  const last = turns.at(-1)
  const busy = Boolean(last && !last.result && !last.error)
  useEffect(() => {
    // Braces matter: newer browsers return a promise here, and React would
    // take it for a clean-up function.
    void end.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [turns])

  const ask = async (event: FormEvent) => {
    event.preventDefault()
    const text = question.trim()
    if (text.length < 3 || busy) return
    setQuestion('')
    setTurns((t) => [...t, { question: text }])
    const settle = (change: Partial<Turn>) =>
      setTurns((t) => t.map((turn, i) => (i === t.length - 1 ? { ...turn, ...change } : turn)))
    try {
      const { data } = await api.post<AskResponse>('/ask', { question: text, college_id })
      settle({ result: data })
    } catch (e) {
      settle({ error: errorText(e) })
    }
  }

  return (
    <div className='animate-rise mx-auto flex min-h-full max-w-3xl flex-col'>
      <PageHeader title='Ask documents' />
      <div className='flex-1 space-y-6'>
        {turns.length === 0 && (
          <div className='surface px-8 py-12 text-center'>
            <Sparkles className='mx-auto mb-3 h-7 w-7 text-brand' />
            <h2 className='t-title'>Ask anything your documents cover</h2>
            <p className='mx-auto mt-1 max-w-md text-[13px] text-ink-muted'>
              {scope
                ? `Answers come from documents of ${scope}, including staff-only ones.`
                : 'Answers come from your colleges’ documents, including staff-only ones, and the public library.'}{' '}
              Every answer shows its sources.
            </p>
          </div>
        )}
        {turns.map((turn, i) => (
          <div key={i} className='space-y-3'>
            <p className='ml-auto w-fit max-w-[85%] rounded-[26px] rounded-br-lg bg-brand px-5 py-3 text-[13.5px] text-white'>
              {turn.question}
            </p>
            <div className='surface rounded-bl-lg px-6 py-5' aria-live='polite'>
              {turn.result ? (
                <>
                  <RichText text={turn.result.answer} />
                  {turn.result.sources.length > 0 && <Sources result={turn.result} />}
                </>
              ) : turn.error ? (
                <p className='text-[13px] text-fail'>{turn.error}</p>
              ) : (
                <p className='animate-pulse text-[13px] text-ink-muted'>Reading the documents…</p>
              )}
            </div>
          </div>
        ))}
        <div ref={end} />
      </div>
      <form
        onSubmit={(e) => void ask(e)}
        className='surface sticky bottom-0 mt-6 flex items-center gap-2 rounded-full p-2 pl-6 shadow-pop'
      >
        <input
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          maxLength={1000}
          autoFocus
          aria-label='Your question'
          placeholder='For example: What is the hostel fee for first years?'
          className='min-w-0 flex-1 bg-transparent text-[14px] outline-none placeholder:text-ink-faint'
        />
        <Button
          type='submit'
          size='icon'
          disabled={busy || question.trim().length < 3}
          aria-label='Ask'
        >
          <ArrowUp />
        </Button>
      </form>
    </div>
  )
}

export default AskPage
