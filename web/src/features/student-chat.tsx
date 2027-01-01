import { useEffect, useRef, useState, type FormEvent } from 'react'
import axios from 'axios'
import { ArrowUp, Check, Sparkles, ThumbsDown, ThumbsUp, UserRound } from 'lucide-react'
import { ColigoLogo } from '@/components/brand/ColigoLogo'
import { RichText } from '@/components/common/RichText'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'
import { ChatCards, stepsOf, type ChatCard } from './cards'

type Entry = {
  from: 'student' | 'assistant' | 'staff'
  text: string
  error?: boolean
  /** The answer's number on the server, and the student's rating of it. */
  id?: number | null
  helpful?: boolean
  cards?: ChatCard[]
  steps?: string[]
}
type Saved = { id: string; lastReply: number; log: Entry[] }
type ChatReply = {
  response: string
  sources: string[]
  cards: ChatCard[]
  message_id: number | null
  suggested_followups: string[]
}
type StaffReply = { id: number; body: string }

const KEY = 'coligo.student-chat'
const STARTERS = [
  'My cutoff is 185, BC. Which colleges can I get?',
  'Compare PSG Tech, CIT and SKCET for CSE. My cutoff is 190, BC.',
  'My family earns 2 lakh a year. What help can I get with the fees?',
  'Show the counselling calendar'
]

// crypto.randomUUID only exists on https and localhost.
const newId = () =>
  [...crypto.getRandomValues(new Uint8Array(16))]
    .map((b) => b.toString(16).padStart(2, '0'))
    .join('')
const empty = (): Saved => ({ id: newId(), lastReply: 0, log: [] })
const restore = (): Saved => {
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) ?? 'null') as Saved | null
    return saved?.id && Array.isArray(saved.log) ? saved : empty()
  } catch {
    return empty()
  }
}

/** The public student page. Staff replies to an escalated question show here. */
const StudentChat = () => {
  const [chat, setChat] = useState(restore)
  const [tips, setTips] = useState<string[]>([])
  const [question, setQuestion] = useState('')
  const [busy, setBusy] = useState(false)
  const end = useRef<HTMLDivElement>(null)
  const asked = useRef<HTMLDivElement>(null)
  const { id, lastReply, log } = chat
  const started = log.length > 0

  useEffect(() => {
    try {
      localStorage.setItem(KEY, JSON.stringify(chat))
    } catch {
      // Private mode: the chat still works for this visit.
    }
  }, [chat])
  useEffect(() => {
    // Braces matter: newer browsers return a promise here.
    // An answer is read from its question down; until then, show the newest line.
    const answered = log.at(-1)?.from === 'assistant'
    const target = answered ? asked.current : end.current
    void target?.scrollIntoView({ behavior: 'smooth', block: answered ? 'start' : 'end' })
    // Only when a line is added, not when an answer is rated.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [log.length, busy])

  useEffect(() => {
    if (!started) return
    const check = async () => {
      if (document.hidden) return
      try {
        const params = { session_id: id, after: lastReply }
        const { data } = await axios.get<StaffReply[]>('/chat/replies', { params })
        if (!data.length) return
        setChat((c) =>
          c.id !== id || c.lastReply !== lastReply
            ? c
            : {
                ...c,
                lastReply: data[data.length - 1].id,
                log: [...c.log, ...data.map((r) => ({ from: 'staff' as const, text: r.body }))]
              }
        )
      } catch {
        // Checked again in a moment.
      }
    }
    void check()
    const timer = setInterval(() => void check(), 15_000)
    return () => clearInterval(timer)
  }, [id, lastReply, started])

  const ask = async (text: string) => {
    const message = text.trim()
    if (!message || busy) return
    const add = (entry: Entry) =>
      setChat((c) => (c.id === id ? { ...c, log: [...c.log, entry] } : c))
    setQuestion('')
    setTips([])
    setBusy(true)
    add({ from: 'student', text: message })
    try {
      const body = { message, session_id: id }
      const { data } = await axios.post<ChatReply>('/chat', body, { timeout: 120_000 })
      add({
        from: 'assistant',
        text: data.response,
        id: data.message_id,
        cards: data.cards,
        steps: stepsOf(data.sources)
      })
      setTips(data.suggested_followups.slice(0, 3))
    } catch {
      add({
        from: 'assistant',
        text: 'I could not answer just now. Please ask again.',
        error: true
      })
    } finally {
      setBusy(false)
    }
  }
  const rate = async (entry: Entry, helpful: boolean) => {
    const set = (value?: boolean) =>
      setChat((c) => ({
        ...c,
        log: c.log.map((e) => (e.id === entry.id ? { ...e, helpful: value } : e))
      }))
    set(helpful)
    try {
      await axios.post('/chat/feedback', { session_id: id, message_id: entry.id, helpful })
    } catch {
      set(entry.helpful)
    }
  }
  const chips = started ? tips : STARTERS

  return (
    <div className='page-wash flex h-dvh flex-col text-ink'>
      <header className='surface mx-auto mt-3 flex w-[calc(100%-1.5rem)] max-w-3xl items-center justify-between rounded-full py-2.5 pr-3 pl-5'>
        <ColigoLogo />
        <Button
          variant='plain'
          size='sm'
          disabled={busy || !started}
          onClick={() => {
            setChat(empty())
            setTips([])
          }}
        >
          New chat
        </Button>
      </header>
      <main className='min-h-0 flex-1 overflow-y-auto'>
        <div className='mx-auto max-w-3xl space-y-4 px-4 py-6' aria-live='polite'>
          {!started && (
            <div className='px-2 pt-10 pb-4 text-center'>
              <Sparkles className='mx-auto mb-4 h-8 w-8 text-brand' />
              <h1 className='text-[26px] font-semibold tracking-tight'>
                Your AI admission counsellor
              </h1>
              <p className='mx-auto mt-2 max-w-lg text-[14px] text-ink-muted'>
                Just ask, in English, Tamil or Tanglish. It checks the official records, compares
                colleges, works out the cost and shows you the answer.
              </p>
            </div>
          )}
          {log.map((entry, i) => (
            <div
              key={i}
              ref={i === log.findLastIndex((e) => e.from === 'student') ? asked : undefined}
              className='scroll-mt-4'
            >
              <div
                className={cn(
                  'w-fit max-w-[88%] rounded-[26px] px-5 py-3.5',
                  entry.from === 'student' && 'ml-auto rounded-br-lg bg-brand text-white',
                  entry.from === 'assistant' && 'surface rounded-bl-lg',
                  entry.from === 'staff' && 'rounded-bl-lg border border-pass/20 bg-pass-soft',
                  entry.error && 'text-fail'
                )}
              >
                {entry.from === 'staff' && (
                  <p className='mb-1 flex items-center gap-1.5 text-[12px] font-semibold text-pass'>
                    <UserRound className='h-3.5 w-3.5' /> Reply from admission staff
                  </p>
                )}
                {entry.from === 'student' ? (
                  <p className='text-[14px] break-words'>{entry.text}</p>
                ) : (
                  <RichText text={entry.text} />
                )}
                {entry.steps && entry.steps.length > 0 && (
                  <p className='mt-3 flex flex-wrap gap-x-4 gap-y-1 text-[12px] text-ink-muted'>
                    {entry.steps.map((step) => (
                      <span key={step} className='flex items-center gap-1'>
                        <Check className='h-3.5 w-3.5 text-pass' /> {step}
                      </span>
                    ))}
                  </p>
                )}
                {entry.from === 'assistant' && entry.id && (
                  <div className='mt-2 -mb-1 -ml-1.5 flex gap-1'>
                    {(
                      [
                        [true, ThumbsUp, 'This helped'],
                        [false, ThumbsDown, 'This did not help']
                      ] as const
                    ).map(([value, Icon, label]) => (
                      <button
                        key={label}
                        type='button'
                        aria-label={label}
                        title={label}
                        aria-pressed={entry.helpful === value}
                        onClick={() => void rate(entry, value)}
                        className={cn(
                          'flex size-8 cursor-pointer items-center justify-center rounded-full',
                          entry.helpful === value
                            ? 'bg-brand-soft text-brand'
                            : 'text-ink-faint hover:bg-hover hover:text-ink'
                        )}
                      >
                        <Icon className='h-3.5 w-3.5' />
                      </button>
                    ))}
                  </div>
                )}
              </div>
              {entry.cards && entry.cards.length > 0 && <ChatCards cards={entry.cards} />}
            </div>
          ))}
          {busy && (
            <div className='surface w-fit animate-pulse rounded-[26px] rounded-bl-lg px-5 py-3.5 text-[13.5px] text-ink-muted'>
              Looking it up…
            </div>
          )}
          <div ref={end} />
        </div>
      </main>
      <footer className='mx-auto w-full max-w-3xl px-3 pb-4'>
        {!busy && chips.length > 0 && (
          <div className='no-scrollbar mb-3 flex gap-2 overflow-x-auto px-1 sm:flex-wrap sm:justify-center'>
            {chips.map((tip) => (
              <Button key={tip} variant='plain' size='sm' onClick={() => void ask(tip)}>
                {tip}
              </Button>
            ))}
          </div>
        )}
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault()
            void ask(question)
          }}
          className='surface flex items-center gap-2 rounded-full p-2 pl-6'
        >
          <input
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            maxLength={500}
            autoComplete='off'
            aria-label='Your question'
            placeholder='Type your question'
            className='min-w-0 flex-1 bg-transparent text-[15px] outline-none placeholder:text-ink-faint'
          />
          <Button type='submit' size='icon' disabled={busy || !question.trim()} aria-label='Send'>
            <ArrowUp />
          </Button>
        </form>
        <p className='mt-2 text-center text-[11.5px] text-ink-muted'>
          Check important details on tneaonline.org.
        </p>
      </footer>
    </div>
  )
}

export default StudentChat
