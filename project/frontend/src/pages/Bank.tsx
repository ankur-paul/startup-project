import { useEffect, useId, useRef, useState } from 'react'
import { useSearchParams } from 'react-router'
import { BookOpen, ChevronRight, Filter, Search, Upload, X } from 'lucide-react'
import { useChapters, useQuestionPages, useTags } from '@/lib/queries'
import type { AnswerStyle, ChapterSummary, DisplayStatus, Question, QuestionFilters } from '@/lib/types'
import { BUILT_IN_STYLES, cn, plural, STYLE_LABELS } from '@/lib/utils'
import { ChapterTile } from '@/components/ChapterTile'
import { QuestionRow } from '@/components/QuestionRow'
import { STATUS_META } from '@/components/StatusBadge'
import { Button } from '@/components/ui/button'
import { Popover } from '@/components/ui/menu'
import { Input, PageHeader, Select } from '@/components/ui/misc'
import { EmptyState, ErrorState, RowSkeletons } from '@/components/States'
import { ImportDialog } from './Import'
import { bankSearch, FILTER_KEYS, openChapters, toggleOpen } from './bankUrl'

export function BankPage() {
  const [params, setParams] = useSearchParams()
  const [text, setText] = useState(params.get('q') ?? '')
  const [importOpen, setImportOpen] = useState(params.get('import') === '1')
  const inputRef = useRef<HTMLInputElement>(null)

  const filters: QuestionFilters = {
    q: params.get('q') ?? undefined,
    status: (params.get('status') as DisplayStatus) ?? undefined,
    chapter: params.get('chapter') ?? undefined,
    topic: params.get('topic') ?? undefined,
    style: (params.get('style') as AnswerStyle) ?? undefined,
  }
  const setParam = (k: string, v?: string) => {
    const next = new URLSearchParams(params)
    if (v) next.set(k, v)
    else next.delete(k)
    setParams(next, { replace: true })
  }

  // Search as the Teacher types, after a short pause (PLAN §5.3).
  useEffect(() => {
    const t = setTimeout(() => {
      if ((params.get('q') ?? '') !== text.trim()) setParam('q', text.trim() || undefined)
    }, 280)
    return () => clearTimeout(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [text])

  const activeFilters = FILTER_KEYS.filter((k) => filters[k])
  // Browsing shows chapter sections; any search text or filter shows one flat list (A40).
  const isSearching = !!filters.q || activeFilters.length > 0
  const chapters = useChapters()
  const results = useQuestionPages(filters, { enabled: isSearching })
  const list = isSearching ? results : chapters
  const found = results.data?.pages.flat()
  const bankEmpty = !isSearching && chapters.data?.length === 0
  const open = openChapters(params)
  const rowState = { bankSearch: bankSearch(params) }

  return (
    <div className="mx-auto max-w-[860px] px-6 py-8 lg:px-10">
      <PageHeader
        title="Answer Bank"
        actions={
          !bankEmpty && (
            <Button onClick={() => setImportOpen(true)}>
              <Upload className="size-4" /> Import files
            </Button>
          )
        }
      />

      {!bankEmpty && (
        <>
          <div className="flex gap-2">
            <div className="relative flex-1">
              <Search className="pointer-events-none absolute top-1/2 left-3.5 size-4 -translate-y-1/2 text-muted" />
              <Input
                ref={inputRef}
                autoFocus
                type="search"
                value={text}
                onChange={(e) => setText(e.target.value)}
                placeholder="Search by words or meaning — e.g. “carbocation stability”"
                className="h-11 rounded-xl pl-10 text-[15px]"
                aria-label="Search your Answer Bank"
              />
            </div>
            <FilterButton filters={filters} onChange={setParam} />
          </div>
          {activeFilters.length > 0 && (
            <div className="mt-3 flex flex-wrap gap-2">
              {activeFilters.map((k) => (
                <span key={k} className="inline-flex h-7 items-center gap-1 rounded-full bg-accent-soft pr-1 pl-3 text-xs text-accent">
                  {chipLabel(k, filters[k]!)}
                  <button
                    type="button"
                    onClick={() => setParam(k)}
                    className="rounded-full p-1 hover:bg-accent/15"
                    aria-label={`Remove filter ${chipLabel(k, filters[k]!)}`}
                  >
                    <X className="size-3" />
                  </button>
                </span>
              ))}
              {activeFilters.length > 1 && (
                <Button variant="link" size="sm" className="text-xs" onClick={() => setParams({}, { replace: true })}>
                  Clear all
                </Button>
              )}
            </div>
          )}
        </>
      )}

      <div className="mt-5">
        {list.isPending && <RowSkeletons count={6} />}
        {list.isError && <ErrorState error={list.error} onRetry={() => list.refetch()} />}
        {bankEmpty && (
          <EmptyState
            icon={<BookOpen />}
            title="Your Answer Bank is empty. Import your past Word files to fill it."
            action={
              <Button variant="primary" onClick={() => setImportOpen(true)}>
                <Upload className="size-4" /> Import files
              </Button>
            }
          />
        )}
        {isSearching && found && found.length === 0 && (
          <EmptyState
            title={filters.q ? `Nothing in your bank matches “${filters.q}”.` : 'No Questions match these filters.'}
            action={
              <Button
                onClick={() => {
                  setText('')
                  setParams({}, { replace: true })
                  inputRef.current?.focus()
                }}
              >
                Clear search
              </Button>
            }
          />
        )}
        {isSearching && found && found.length > 0 && (
          <>
            <p className="mb-1 text-xs text-muted" aria-live="polite">
              {plural(found.length, 'Question')}
              {results.hasNextPage ? '+' : ''} found
            </p>
            <QuestionList
              questions={found}
              rowState={rowState}
              dimmed={results.isFetching && !results.isFetchingNextPage}
              more={results}
            />
          </>
        )}
        {!isSearching && !!chapters.data?.length && (
          <div className={cn('divide-y divide-line border-y border-line', chapters.isFetching && 'opacity-70 transition-opacity')}>
            {chapters.data.map((c) => (
              <ChapterSection
                key={c.chapter ?? ''}
                summary={c}
                open={open.includes(c.chapter)}
                onToggle={() => setParams(toggleOpen(params, c.chapter), { replace: true })}
                rowState={rowState}
              />
            ))}
          </div>
        )}
      </div>

      <ImportDialog open={importOpen} onOpenChange={setImportOpen} />
    </div>
  )
}

type Pages = Pick<
  ReturnType<typeof useQuestionPages>,
  'hasNextPage' | 'fetchNextPage' | 'isFetchingNextPage' | 'isFetchNextPageError'
>

/** QuestionRows, then Show more while there's a next page. */
function QuestionList({
  questions,
  rowState,
  dimmed,
  hideChapter,
  more,
}: {
  questions: Question[]
  rowState: { bankSearch: string }
  dimmed?: boolean
  hideChapter?: boolean
  more: Pages
}) {
  return (
    <>
      <div className={cn('divide-y divide-line', dimmed && 'opacity-70 transition-opacity')}>
        {questions.map((q) => (
          <QuestionRow key={q.id} question={q} to={`/bank/questions/${q.id}`} state={rowState} hideChapter={hideChapter} />
        ))}
      </div>
      {more.isFetchNextPageError && (
        <p role="alert" className="mt-2 text-sm text-danger">
          Couldn't load more Questions. Try again.
        </p>
      )}
      {more.hasNextPage && (
        <div className="mt-3 mb-2">
          <Button onClick={() => more.fetchNextPage()} loading={more.isFetchingNextPage}>
            Show more
          </Button>
        </div>
      )}
    </>
  )
}

/** One chapter: a heading that opens it, then its Questions, 50 at a time (A40, A41). */
function ChapterSection({
  summary,
  open,
  onToggle,
  rowState,
}: {
  summary: ChapterSummary
  open: boolean
  onToggle: () => void
  rowState: { bankSearch: string }
}) {
  const panelId = useId()
  const name = summary.chapter ?? 'No chapter'
  return (
    <section aria-label={name}>
      <h2>
        <button
          type="button"
          aria-expanded={open}
          aria-controls={panelId}
          onClick={onToggle}
          className="-mx-3 flex w-[calc(100%+1.5rem)] items-center gap-3 rounded-xl px-3 py-3 text-left transition-colors hover:bg-surface"
        >
          <ChapterTile chapter={summary.chapter} count={summary.questionCount} />
          <span className="flex min-w-0 flex-1 flex-col gap-0.5">
            <span className="text-[15px] font-semibold">{name}</span>{' '}
            <span className="text-sm text-muted tabular-nums">
              {plural(summary.questionCount, 'Question')}
              {summary.toCheckCount > 0 && (
                <span className="text-unverified">
                  {' '}
                  <span aria-hidden>·</span> {summary.toCheckCount} need{summary.toCheckCount === 1 ? 's' : ''} attention
                </span>
              )}
            </span>
          </span>
          <ChevronRight
            className={cn('size-4 shrink-0 text-muted transition-transform', open && 'rotate-90')}
            aria-hidden
          />
        </button>
      </h2>
      {open && (
        <div id={panelId} className="pb-3 pl-14 max-sm:pl-0">
          <ChapterQuestions chapter={summary.chapter} rowState={rowState} />
        </div>
      )}
    </section>
  )
}

function ChapterQuestions({ chapter, rowState }: { chapter: string | null; rowState: { bankSearch: string } }) {
  const pages = useQuestionPages(chapter === null ? { noChapter: true } : { chapter })
  if (pages.isPending) return <RowSkeletons count={3} />
  if (pages.isError) return <ErrorState error={pages.error} onRetry={() => pages.refetch()} />
  const questions = pages.data.pages.flat()
  if (!questions.length) return <p className="py-3 text-sm text-muted">No Questions in this chapter any more.</p>
  return <QuestionList questions={questions} rowState={rowState} more={pages} hideChapter />
}

function chipLabel(k: (typeof FILTER_KEYS)[number], v: string) {
  if (k === 'status') return STATUS_META[v as DisplayStatus]?.label ?? v
  if (k === 'style') return STYLE_LABELS[v as AnswerStyle] ?? v
  return v
}

function FilterButton({ filters, onChange }: { filters: QuestionFilters; onChange: (k: string, v?: string) => void }) {
  const tags = useTags()
  const count = FILTER_KEYS.filter((k) => filters[k]).length
  return (
    <Popover
      align="end"
      className="w-72 space-y-3"
      trigger={
        <Button className="h-11 rounded-xl" aria-label="Filter">
          <Filter className="size-4" /> Filter{count > 0 && <span className="text-accent">· {count}</span>}
        </Button>
      }
    >
      <FilterSelect label="Status" value={filters.status} onChange={(v) => onChange('status', v)}>
        {(['verified', 'unverified', 'used_unreviewed', 'none'] as DisplayStatus[]).map((s) => (
          <option key={s} value={s}>
            {STATUS_META[s].label}
          </option>
        ))}
      </FilterSelect>
      <FilterSelect label="Chapter" value={filters.chapter} onChange={(v) => onChange('chapter', v)}>
        {tags.data?.chapters.map((c) => (
          <option key={c}>{c}</option>
        ))}
      </FilterSelect>
      <FilterSelect label="Topic" value={filters.topic} onChange={(v) => onChange('topic', v)}>
        {tags.data?.topics.map((c) => (
          <option key={c}>{c}</option>
        ))}
      </FilterSelect>
      <FilterSelect label="Answer Style" value={filters.style} onChange={(v) => onChange('style', v)}>
        {BUILT_IN_STYLES.map((s) => (
          <option key={s} value={s}>
            {STYLE_LABELS[s]}
          </option>
        ))}
      </FilterSelect>
    </Popover>
  )
}

function FilterSelect({
  label,
  value,
  onChange,
  children,
}: {
  label: string
  value?: string
  onChange: (v?: string) => void
  children: React.ReactNode
}) {
  const id = `filter-${label}`
  return (
    <div>
      <label htmlFor={id} className="mb-1 block text-xs font-medium text-muted">
        {label}
      </label>
      <Select id={id} value={value ?? ''} onChange={(e) => onChange(e.target.value || undefined)}>
        <option value="">Any</option>
        {children}
      </Select>
    </div>
  )
}
