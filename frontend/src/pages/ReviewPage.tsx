import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { Check, ClipboardCheck, Keyboard, Shuffle, UserRound, X } from 'lucide-react'
import { EmptyState } from '../components/EmptyState'
import { LoadingState } from '../components/LoadingState'
import {
  acceptGuesses,
  deletePersonTag,
  getCategories,
  getPeople,
  getReviewQueue,
  getSpotCheck,
  resolveReview,
  tagPerson,
  type CheckContext,
  type FinanceCategory,
  type PersonSuggestion,
  type PersonTag,
  type Relationship,
  type ReviewItem,
} from '../lib/finance'
import { categorizationLabel, confidencePercent, relationshipOptions } from '../lib/categorization'
import { formatCurrency } from '../lib/format'
import { PageHeader } from './PageHeader'

export type ReviewMode = 'queue' | 'spot'
type Mode = ReviewMode

function errorMessage(error: unknown, fallback: string): string {
  return error instanceof Error ? error.message : fallback
}

async function fetchReviewData(mode: Mode) {
  const [people, categories] = await Promise.all([getPeople(), getCategories()])
  if (mode === 'queue') {
    const queue = await getReviewQueue()
    return { people, categories, items: queue.items, queue, alreadyChecked: null }
  }
  const sample = await getSpotCheck(10)
  return { people, categories, items: sample.items, queue: null, alreadyChecked: sample.already_checked }
}

function plural(count: number, word: string): string {
  return `${count} ${word}${count === 1 ? '' : 's'}`
}

function isTyping(target: EventTarget | null): boolean {
  return target instanceof HTMLElement && ['INPUT', 'SELECT', 'TEXTAREA'].includes(target.tagName)
}

export function ReviewPage({
  onCountChange,
  initialMode = 'queue',
}: {
  onCountChange?: (count: number) => void
  initialMode?: Mode
}) {
  const [mode, setMode] = useState<Mode>(initialMode)
  const [items, setItems] = useState<ReviewItem[]>([])
  const [total, setTotal] = useState(0)
  const [groupTotal, setGroupTotal] = useState(0)
  const [threshold, setThreshold] = useState<number | null>(null)
  const [spotChecked, setSpotChecked] = useState(0)
  const [tagged, setTagged] = useState<PersonTag[]>([])
  const [suggestions, setSuggestions] = useState<PersonSuggestion[]>([])
  const [categories, setCategories] = useState<FinanceCategory[]>([])
  const [focused, setFocused] = useState(0)
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [remember, setRemember] = useState(true)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [success, setSuccess] = useState<string | null>(null)
  const listRef = useRef<HTMLUListElement>(null)
  const context: CheckContext = mode === 'spot' ? 'spot_check' : 'review'

  const apply = useCallback(
    (data: Awaited<ReturnType<typeof fetchReviewData>>) => {
      setTagged(data.people.tagged)
      setSuggestions(data.people.suggestions)
      setCategories(data.categories)
      setItems(data.items)
      if (data.queue) {
        setTotal(data.queue.total)
        setGroupTotal(data.queue.group_total)
        setThreshold(confidencePercent(data.queue.threshold))
        onCountChange?.(data.queue.total)
      }
      if (data.alreadyChecked !== null) setSpotChecked(data.alreadyChecked)
    },
    [onCountChange],
  )

  const load = useCallback(async (nextMode: Mode) => apply(await fetchReviewData(nextMode)), [apply])

  useEffect(() => {
    let active = true
    fetchReviewData(mode)
      .then((data) => {
        if (active) apply(data)
      })
      .catch((requestError: unknown) => {
        if (active) setError(errorMessage(requestError, 'Unable to load the review queue.'))
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [apply, mode])

  const run = useCallback(
    async (doneIds: string[], action: () => Promise<string>) => {
      setBusy(true)
      setError(null)
      try {
        const message = await action()
        // Remove answered cards straight away so the next one is ready.
        setItems((current) => current.filter((item) => !doneIds.includes(item.transaction.id)))
        setSelected((current) => new Set([...current].filter((id) => !doneIds.includes(id))))
        setSuccess(message)
        if (mode === 'queue') {
          const queue = await getReviewQueue()
          setTotal(queue.total)
          setGroupTotal(queue.group_total)
          onCountChange?.(queue.total)
          setItems((current) => {
            const shown = new Set(current.map((item) => item.transaction.id))
            return [...current, ...queue.items.filter((item) => !shown.has(item.transaction.id))].slice(0, 50)
          })
        } else {
          setSpotChecked((count) => count + doneIds.length)
        }
      } catch (requestError) {
        setError(errorMessage(requestError, 'The change could not be saved.'))
      } finally {
        setBusy(false)
      }
    },
    [mode, onCountChange],
  )

  const choose = useCallback(
    (item: ReviewItem, categoryId: string) =>
      run([item.transaction.id], async () => {
        const result = await resolveReview(item.transaction.id, { category_id: categoryId, remember, context })
        const name = result.transaction.category_name ?? 'the category'
        return result.also_updated > 0
          ? `Saved as ${name}, plus ${plural(result.also_updated, 'more transaction')} from this payee.`
          : `Saved as ${name}.`
      }),
    [context, remember, run],
  )

  const accept = useCallback(
    (ids: string[]) =>
      run(ids, async () => {
        const result = await acceptGuesses({ transaction_ids: ids, remember, context })
        const extra = result.also_updated > 0 ? `, plus ${plural(result.also_updated, 'more')} from the same payees` : ''
        return `Confirmed ${plural(result.accepted, 'guess')}${extra}.`
      }),
    [context, remember, run],
  )

  const tag = useCallback(
    (key: string, displayName: string, relationship: Relationship) =>
      run([], async () => {
        const result = await tagPerson({ counterparty_key: key, display_name: displayName, relationship })
        await load(mode)
        const label = relationshipOptions.find((option) => option.value === relationship)?.label.toLowerCase()
        return `${result.tag.display_name} saved as ${label}. ${plural(result.updated_count, 'transaction')} recategorized.`
      }),
    [load, mode, run],
  )

  function untag(personTag: PersonTag) {
    void run([], async () => {
      await deletePersonTag(personTag.id)
      await load(mode)
      return `${personTag.display_name} removed. Existing transactions keep their category.`
    })
  }

  function switchMode(next: Mode) {
    if (next === mode) return
    setLoading(true)
    setSelected(new Set())
    setFocused(0)
    setSuccess(null)
    setMode(next)
  }

  const current = items[Math.min(focused, items.length - 1)]

  // Keyboard: ↑/↓ or J/K move, Enter or A accepts the guess, 1–3 pick a suggestion, X selects.
  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (busy || !current || isTyping(event.target) || event.ctrlKey || event.metaKey || event.altKey) return
      const key = event.key.toLowerCase()
      if (key === 'arrowdown' || key === 'j') {
        setFocused((index) => Math.min(index + 1, items.length - 1))
      } else if (key === 'arrowup' || key === 'k') {
        setFocused((index) => Math.max(index - 1, 0))
      } else if (key === 'enter' || key === 'a') {
        void accept([current.transaction.id])
      } else if (key === 'x') {
        const id = current.transaction.id
        setSelected((set) => {
          const next = new Set(set)
          if (next.has(id)) next.delete(id)
          else next.add(id)
          return next
        })
      } else if (['1', '2', '3'].includes(key)) {
        const choice = current.alternatives[Number(key) - 1]
        if (choice?.category_id) void choose(current, choice.category_id)
      } else {
        return
      }
      event.preventDefault()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [accept, busy, choose, current, items.length])

  useEffect(() => {
    listRef.current
      ?.querySelector<HTMLElement>(`[data-index="${focused}"]`)
      ?.scrollIntoView({ block: 'nearest' })
  }, [focused])

  const selectable = items.filter((item) => item.transaction.category_id)
  const allSelected = selectable.length > 0 && selectable.every((item) => selected.has(item.transaction.id))

  return (
    <div>
      <PageHeader
        eyebrow="Categorization"
        title="Review queue"
        description={`Transactions the categorizer was less than ${threshold ?? 55}% sure about wait here, one card per payee. Your answers are remembered for that payee.`}
      />

      <div role="tablist" aria-label="Review mode" className="mb-4 inline-flex rounded-xl border border-[#e2e7e1] bg-white p-1 text-xs">
        <TabButton active={mode === 'queue'} onClick={() => switchMode('queue')}>
          Needs review{total > 0 ? ` (${total})` : ''}
        </TabButton>
        <TabButton active={mode === 'spot'} onClick={() => switchMode('spot')}>
          <Shuffle size={12} aria-hidden="true" /> Spot check
        </TabButton>
      </div>

      {error && <p role="alert" className="mb-4 rounded-xl border border-[#f1d4cd] bg-[#fff7f4] px-4 py-3 text-xs text-[#a64c40]">{error}</p>}
      {success && <p role="status" className="mb-4 rounded-xl border border-[#d6e9dc] bg-[#f3faf5] px-4 py-3 text-xs text-[#2f6e4b]">{success}</p>}

      <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_340px]">
        <section className="rounded-2xl border border-[#e7e9e4] bg-white p-5">
          {mode === 'spot' && (
            <p className="mb-4 rounded-xl bg-[#f6f8f5] px-3.5 py-2.5 text-[11px] leading-5 text-slate-600">
              These are random transactions the categorizer handled on its own. Say whether each is right.
              A random check is the fairest way to measure accuracy on your real data, because the review
              queue only holds the uncertain ones. {spotChecked > 0 && `You have checked ${spotChecked} so far; results are on the AI Accuracy page.`}
            </p>
          )}

          <div className="mb-3 flex flex-wrap items-center gap-x-4 gap-y-2 text-[11px] text-slate-500">
            <label className="flex items-center gap-1.5">
              <input
                type="checkbox"
                checked={allSelected}
                disabled={selectable.length === 0}
                onChange={() =>
                  setSelected(allSelected ? new Set() : new Set(selectable.map((item) => item.transaction.id)))
                }
              />
              Select all
            </label>
            <label className="flex items-center gap-1.5" title="Waiting transactions from the same payee get the same answer">
              <input type="checkbox" checked={remember} onChange={(event) => setRemember(event.target.checked)} />
              Apply to the whole payee
            </label>
            <button
              type="button"
              disabled={busy || selected.size === 0}
              onClick={() => void accept([...selected])}
              className="ml-auto flex items-center gap-1 rounded-lg bg-[#16734f] px-3 py-1.5 text-[11px] font-semibold text-white hover:bg-[#105d3f] disabled:opacity-40"
            >
              <Check size={12} aria-hidden="true" /> Accept {selected.size || ''} selected {selected.size === 1 ? 'guess' : 'guesses'}
            </button>
          </div>
          <p className="mb-4 flex items-center gap-1.5 text-[10px] text-slate-400">
            <Keyboard size={12} aria-hidden="true" />
            ↑ ↓ move · Enter accept guess · 1–3 pick a suggestion · X select
          </p>

          {loading ? (
            <LoadingState label="Loading transactions" rows={4} />
          ) : items.length === 0 ? (
            mode === 'queue' ? (
              <EmptyState icon={ClipboardCheck} title="Nothing to review" description="Every transaction was categorized with enough confidence, or you have already reviewed it." />
            ) : (
              <EmptyState
                icon={Shuffle}
                title="Nothing left to spot check"
                description="Every auto-categorized transaction has been checked, or there are none yet."
                actionLabel="Load another sample"
                onAction={() => void load('spot')}
              />
            )
          ) : (
            <ul ref={listRef} className="space-y-2.5">
              {items.map((item, index) => (
                <ReviewCard
                  key={item.transaction.id}
                  index={index}
                  item={item}
                  mode={mode}
                  focused={index === Math.min(focused, items.length - 1)}
                  selected={selected.has(item.transaction.id)}
                  categories={categories}
                  busy={busy}
                  onFocus={() => setFocused(index)}
                  onToggle={() =>
                    setSelected((set) => {
                      const next = new Set(set)
                      if (next.has(item.transaction.id)) next.delete(item.transaction.id)
                      else next.add(item.transaction.id)
                      return next
                    })
                  }
                  onAccept={() => void accept([item.transaction.id])}
                  onChoose={(categoryId) => void choose(item, categoryId)}
                  onTag={(relationship) =>
                    void tag(item.transaction.counterparty_key as string, item.counterparty_name ?? item.transaction.description, relationship)
                  }
                />
              ))}
            </ul>
          )}
          {mode === 'queue' && groupTotal > items.length && !loading && (
            <p className="mt-3 text-[10px] text-slate-400">
              Showing {items.length} of {plural(groupTotal, 'payee')} ({plural(total, 'transaction')}). More load as you answer.
            </p>
          )}
          {mode === 'spot' && items.length > 0 && (
            <button type="button" onClick={() => void load('spot')} disabled={busy} className="mt-3 text-[11px] font-semibold text-[#477258] hover:underline">
              Load a different sample
            </button>
          )}
        </section>

        <PeoplePanel tagged={tagged} suggestions={suggestions} busy={busy} onTag={tag} onUntag={untag} />
      </div>
    </div>
  )
}

function TabButton({ active, onClick, children }: { active: boolean; onClick: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      role="tab"
      aria-selected={active}
      onClick={onClick}
      className={`flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-semibold transition ${
        active ? 'bg-[#eaf4ed] text-[#16734f]' : 'text-slate-500 hover:text-[#33443b]'
      }`}
    >
      {children}
    </button>
  )
}

function ReviewCard({
  index,
  item,
  mode,
  focused,
  selected,
  categories,
  busy,
  onFocus,
  onToggle,
  onAccept,
  onChoose,
  onTag,
}: {
  index: number
  item: ReviewItem
  mode: Mode
  focused: boolean
  selected: boolean
  categories: FinanceCategory[]
  busy: boolean
  onFocus: () => void
  onToggle: () => void
  onAccept: () => void
  onChoose: (categoryId: string) => void
  onTag: (relationship: Relationship) => void
}) {
  const { transaction } = item
  const allowed = useMemo(
    () => categories.filter((category) => category.category_type === transaction.direction || category.category_type === 'both'),
    [categories, transaction.direction],
  )
  const [other, setOther] = useState('')
  const percent = confidencePercent(transaction.categorization_confidence)
  const payee = item.counterparty_name ?? transaction.merchant ?? transaction.description
  const guess = transaction.category_name

  return (
    <li
      data-index={index}
      onClick={onFocus}
      className={`rounded-xl border p-3.5 transition ${
        focused ? 'border-[#9cc9ad] bg-[#fbfdfb] shadow-[0_0_0_3px_#e6f2ea]' : 'border-[#edf0eb]'
      }`}
    >
      <div className="flex items-start gap-3">
        <input
          type="checkbox"
          aria-label={`Select ${payee}`}
          checked={selected}
          disabled={!transaction.category_id}
          onChange={onToggle}
          className="mt-0.5"
        />
        <div className="min-w-0 flex-1">
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0">
              <p className="truncate text-xs font-semibold text-[#273831]" title={transaction.description}>
                {payee}
                {item.group_size > 1 && (
                  <span className="ml-2 rounded-full bg-[#f1f4f0] px-2 py-0.5 text-[10px] font-medium text-slate-500">
                    {item.group_size} waiting from this payee
                  </span>
                )}
              </p>
              <p className="mt-0.5 truncate text-[10px] text-slate-400" title={transaction.description}>
                {transaction.description} · {new Date(transaction.occurred_at).toLocaleDateString('en-IN')} · {transaction.account_name}
              </p>
            </div>
            <p className={`shrink-0 text-xs font-semibold ${transaction.direction === 'income' ? 'text-[#16845b]' : 'text-[#c76559]'}`}>
              {transaction.direction === 'income' ? '+' : '−'}
              {formatCurrency(Number(transaction.amount), transaction.currency)}
            </p>
          </div>
          {transaction.categorization_reason && (
            <p className="mt-1.5 text-[10px] leading-4 text-slate-400">
              {categorizationLabel(transaction.categorization_source)}
              {percent !== null && ` · ${percent}%`} — {transaction.categorization_reason}
            </p>
          )}

          <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
            {guess && (
              <button
                type="button"
                disabled={busy}
                onClick={(event) => {
                  event.stopPropagation()
                  onAccept()
                }}
                className="flex items-center gap-1 rounded-lg bg-[#16734f] px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-[#105d3f] disabled:opacity-50"
              >
                <Check size={12} aria-hidden="true" />
                {mode === 'spot' ? `Correct: ${guess}` : guess}
              </button>
            )}
            {item.alternatives.map((choice, choiceIndex) =>
              choice.category_id ? (
                <button
                  key={choice.category_name}
                  type="button"
                  disabled={busy}
                  onClick={(event) => {
                    event.stopPropagation()
                    onChoose(choice.category_id as string)
                  }}
                  title={`Text model: ${confidencePercent(choice.confidence)}%`}
                  className="rounded-lg border border-[#dfe5de] px-2.5 py-1 text-[11px] text-[#3f5c4b] hover:bg-[#f1f6f1] disabled:opacity-50"
                >
                  {focused && <kbd className="mr-1 text-[9px] text-slate-400">{choiceIndex + 1}</kbd>}
                  {choice.category_name}
                </button>
              ) : null,
            )}
            <label className="sr-only" htmlFor={`other-${transaction.id}`}>Another category</label>
            <select
              id={`other-${transaction.id}`}
              value={other}
              disabled={busy}
              onClick={(event) => event.stopPropagation()}
              onChange={(event) => {
                setOther('')
                if (event.target.value) onChoose(event.target.value)
              }}
              className="rounded-lg border border-[#dfe5de] bg-white px-2 py-1 text-[11px] text-slate-500"
            >
              <option value="">Other category…</option>
              {allowed.map((category) => (
                <option key={category.id} value={category.id}>{category.name}</option>
              ))}
            </select>
          </div>

          {item.is_person && transaction.counterparty_key && (
            <div className="mt-2.5 flex flex-wrap items-center gap-1.5 border-t border-[#f0f2ee] pt-2">
              <span className="flex items-center gap-1 text-[10px] text-slate-500">
                <UserRound size={11} aria-hidden="true" /> Looks like a person. Who is this?
              </span>
              {relationshipOptions.map((option) => (
                <button
                  key={option.value}
                  type="button"
                  disabled={busy}
                  title={`Goes to ${option.hint}`}
                  onClick={(event) => {
                    event.stopPropagation()
                    onTag(option.value)
                  }}
                  className="rounded-full border border-[#dfe5de] px-2.5 py-0.5 text-[10px] text-[#477258] hover:bg-[#f1f6f1] disabled:opacity-50"
                >
                  {option.label}
                </button>
              ))}
            </div>
          )}
        </div>
      </div>
    </li>
  )
}

function PeoplePanel({
  tagged,
  suggestions,
  busy,
  onTag,
  onUntag,
}: {
  tagged: PersonTag[]
  suggestions: PersonSuggestion[]
  busy: boolean
  onTag: (key: string, displayName: string, relationship: Relationship) => void
  onUntag: (tag: PersonTag) => void
}) {
  return (
    <section className="rounded-2xl border border-[#e7e9e4] bg-white p-5">
      <h3 className="text-sm font-semibold text-[#253830]">Who is this person?</h3>
      <p className="mt-1 text-[11px] leading-5 text-slate-500">
        Payments to people go to Friends &amp; Family. Tag a landlord, household help or tutor and their payments move to Housing or Education.
      </p>
      {suggestions.length === 0 ? (
        <p className="mt-4 text-[11px] text-slate-400">No untagged people found in your transactions.</p>
      ) : (
        <ul className="mt-4 space-y-2">
          {suggestions.map((person) => (
            <PersonRow key={person.counterparty_key} person={person} busy={busy} onTag={onTag} />
          ))}
        </ul>
      )}
      {tagged.length > 0 && (
        <div className="mt-6 border-t border-[#edf0eb] pt-4">
          <h4 className="text-[10px] font-semibold uppercase tracking-[0.12em] text-slate-400">Tagged</h4>
          <ul className="mt-2 space-y-1.5">
            {tagged.map((personTag) => (
              <li key={personTag.id} className="flex items-center justify-between gap-2 text-xs">
                <span className="min-w-0 truncate text-[#2c3b34]">
                  {personTag.display_name}
                  <span className="ml-1.5 text-[10px] text-slate-400">
                    {relationshipOptions.find((option) => option.value === personTag.relationship)?.label}
                    {personTag.category_name ? ` · ${personTag.category_name}` : ''}
                  </span>
                </span>
                <button type="button" onClick={() => onUntag(personTag)} disabled={busy} aria-label={`Remove tag for ${personTag.display_name}`} className="flex h-6 w-6 shrink-0 items-center justify-center rounded-lg text-slate-400 hover:bg-[#fff5f2] hover:text-[#b45a50] disabled:opacity-40">
                  <X size={12} />
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  )
}

function PersonRow({
  person,
  busy,
  onTag,
}: {
  person: PersonSuggestion
  busy: boolean
  onTag: (key: string, displayName: string, relationship: Relationship) => void
}) {
  const [relationship, setRelationship] = useState<Relationship>('friend')
  return (
    <li className="flex items-center gap-2 rounded-xl border border-[#edf0eb] px-3 py-2">
      <div className="min-w-0 flex-1">
        <p className="truncate text-xs font-medium text-[#273831]">{person.display_name}</p>
        <p className="text-[10px] text-slate-400">{plural(person.transaction_count, 'payment')}</p>
      </div>
      <label className="sr-only" htmlFor={`relationship-${person.counterparty_key}`}>Relationship</label>
      <select
        id={`relationship-${person.counterparty_key}`}
        value={relationship}
        onChange={(event) => setRelationship(event.target.value as Relationship)}
        className="rounded-lg border border-[#dfe5de] bg-white px-2 py-1 text-[11px]"
      >
        {relationshipOptions.map((option) => (
          <option key={option.value} value={option.value}>{option.label}</option>
        ))}
      </select>
      <button
        type="button"
        disabled={busy}
        onClick={() => onTag(person.counterparty_key, person.display_name, relationship)}
        className="rounded-lg bg-[#16734f] px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-[#105d3f] disabled:opacity-50"
      >
        Save
      </button>
    </li>
  )
}
