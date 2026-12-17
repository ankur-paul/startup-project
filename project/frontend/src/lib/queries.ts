import { QueryClient, useInfiniteQuery, useQuery, type QueryKey } from '@tanstack/react-query'
import { api, ApiError } from './api'
import type { QuestionFilters } from './types'

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 15_000,
      retry: (count, err) => !(err instanceof ApiError && err.status >= 400 && err.status < 500) && count < 2,
      refetchOnWindowFocus: false,
    },
  },
})

export const keys = {
  me: ['me'] as const,
  settings: ['settings'] as const,
  conversations: ['conversations'] as const,
  conversation: (id: string) => ['conversations', id] as const,
  questions: (f: QuestionFilters) => ['questions', f] as const,
  questionPages: (f: QuestionFilters) => ['questions', 'pages', f] as const,
  question: (id: string) => ['question', id] as const,
  tags: ['tags'] as const,
  chapters: ['chapters'] as const,
  versions: (id: string) => ['versions', id] as const,
  review: ['review'] as const,
  papers: ['papers'] as const,
  paper: (id: string) => ['paper', id] as const,
  preview: (id: string) => ['preview', id] as const,
}

const BANK_ROOTS = new Set(['questions', 'question', 'tags', 'chapters', 'versions', 'review', 'papers', 'paper', 'preview'])

/** Anything that changes a Question, Answer or Paper can affect every bank view. Refetch them all. */
export function invalidateBank() {
  return queryClient.invalidateQueries({
    predicate: (q) => BANK_ROOTS.has(String((q.queryKey as QueryKey)[0])),
  })
}

export const useMe = () => useQuery({ queryKey: keys.me, queryFn: api.me, retry: false, staleTime: Infinity })
export const useReview = () => useQuery({ queryKey: keys.review, queryFn: api.review })
export const useReviewCount = () => {
  const q = useReview()
  const d = q.data
  return d ? d.answersToCheck.length + d.possibleDuplicates.length + d.importResults.length : 0
}
export const useQuestions = (f: QuestionFilters) =>
  useQuery({ queryKey: keys.questions(f), queryFn: () => api.questions(f), placeholderData: (prev) => prev })

/** How many Questions a Bank list loads at a time (A38). */
export const PAGE_SIZE = 50

/**
 * A Bank list, `PAGE_SIZE` at a time: `fetchNextPage` loads the next page while the last one was full.
 * With `q`, the API returns the best 50 in one go and there's no next page (A38). Keyed under
 * `'questions'`, so `invalidateBank` refreshes it.
 */
export const useQuestionPages = (f: QuestionFilters, { enabled = true } = {}) =>
  useInfiniteQuery({
    queryKey: keys.questionPages(f),
    queryFn: ({ pageParam }) =>
      f.q ? api.questions(f) : api.questions({ ...f, limit: PAGE_SIZE, offset: pageParam }),
    initialPageParam: 0,
    getNextPageParam: (last, all) => (!f.q && last.length === PAGE_SIZE ? all.length * PAGE_SIZE : undefined),
    placeholderData: (prev) => prev,
    enabled,
  })
export const useQuestion = (id: string | undefined) =>
  useQuery({ queryKey: keys.question(id ?? ''), queryFn: () => api.question(id!), enabled: !!id })
export const useTags = () => useQuery({ queryKey: keys.tags, queryFn: api.tags })
export const useChapters = () => useQuery({ queryKey: keys.chapters, queryFn: api.chapters })
export const usePapers = () => useQuery({ queryKey: keys.papers, queryFn: api.papers })
export const usePaper = (id: string) => useQuery({ queryKey: keys.paper(id), queryFn: () => api.paper(id) })
export const useConversations = () => useQuery({ queryKey: keys.conversations, queryFn: api.conversations })
export const useSettings = () => useQuery({ queryKey: keys.settings, queryFn: api.settings })
