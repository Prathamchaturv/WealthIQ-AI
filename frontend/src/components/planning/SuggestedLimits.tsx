import { useEffect, useState } from 'react'
import { ArrowDown, ArrowUp, Info, Lightbulb, Minus } from 'lucide-react'
import {
  applyBudgetSuggestions,
  getBudgetSuggestions,
  type BudgetSuggestionItem,
  type BudgetSuggestions,
} from '../../lib/finance'
import { formatCurrency } from '../../lib/format'

function monthName(value: string): string {
  const [year, month] = value.split('-').map(Number)
  return new Date(year, month - 1, 1).toLocaleDateString('en-IN', { month: 'long', year: 'numeric' })
}

function Change({ item, currency }: { item: BudgetSuggestionItem; currency: string }) {
  if (item.change === null) return <span className="text-[10px] text-slate-400">No limit yet</span>
  const change = Number(item.change)
  const Icon = change > 0 ? ArrowUp : change < 0 ? ArrowDown : Minus
  const label = change === 0 ? 'No change' : `${change > 0 ? 'Up' : 'Down'} ${formatCurrency(Math.abs(change), currency)}`
  return (
    <span className="inline-flex items-center gap-1 text-[10px] font-medium text-slate-600">
      <Icon size={11} aria-hidden="true" /> {label}
    </span>
  )
}

export function SuggestedLimits({
  currency,
  version,
  onApplied,
}: {
  currency: string
  version: number
  onApplied: (message: string) => void
}) {
  const [data, setData] = useState<BudgetSuggestions | null>(null)
  const [loadedKey, setLoadedKey] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const key = `${currency}:${version}`
  const loading = !error && loadedKey !== key

  useEffect(() => {
    if (!currency) return
    let active = true
    getBudgetSuggestions(currency)
      .then((result) => {
        if (!active) return
        setData(result)
        setError(null)
        setLoadedKey(`${currency}:${version}`)
      })
      .catch((requestError: unknown) => {
        if (active) setError(requestError instanceof Error ? requestError.message : 'Unable to suggest limits.')
      })
    return () => {
      active = false
    }
  }, [currency, version])

  async function apply(categoryIds?: string[]) {
    if (!data) return
    setBusy(categoryIds?.[0] ?? 'all')
    setError(null)
    try {
      const result = await applyBudgetSuggestions({ currency: data.currency, category_ids: categoryIds })
      const count = result.applied.length
      const skipped = result.skipped_manual.length
        ? ` Kept your own limit for ${result.skipped_manual.join(', ')}.`
        : ''
      onApplied(`${count} suggested limit${count === 1 ? '' : 's'} applied.${skipped}`)
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Unable to apply the suggestion.')
    } finally {
      setBusy(null)
    }
  }

  const committedBills = data
    ? data.committed.filter((item) => item.kind !== 'goal').reduce((sum, item) => sum + Number(item.amount), 0)
    : 0
  const committedGoals = data
    ? data.committed.filter((item) => item.kind === 'goal').reduce((sum, item) => sum + Number(item.amount), 0)
    : 0
  const pending = data?.items.filter((item) => item.change === null || Number(item.change) !== 0) ?? []

  return (
    <section aria-labelledby="suggested-limits-title" className="mb-5 rounded-2xl border border-[#d9e8de] bg-[#f8fbf8] p-5 sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex min-w-0 items-start gap-3">
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-white text-[#16845b] shadow-sm">
            <Lightbulb size={17} aria-hidden="true" />
          </span>
          <div className="min-w-0">
            <h2 id="suggested-limits-title" className="text-sm font-semibold text-[#293a32]">
              Suggested limits{data ? ` for ${monthName(data.month_start)}` : ''}
            </h2>
            <p className="mt-1 text-xs text-slate-500">
              Based on recent income, bills due this month and your goal saving. Limits you set by hand are kept.
            </p>
          </div>
        </div>
        {data?.available && (
          <button
            type="button"
            onClick={() => void apply()}
            disabled={busy !== null || pending.every((item) => item.manual_override)}
            className="shrink-0 whitespace-nowrap rounded-xl bg-[#16845b] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[#116e4b] disabled:opacity-50"
          >
            {busy === 'all' ? 'Applying…' : 'Apply suggestions'}
          </button>
        )}
      </div>

      {error && <p role="alert" className="mt-4 text-xs text-[#a64e43]">{error}</p>}
      {loading ? (
        <div className="mt-4 space-y-2" aria-label="Working out suggested limits">
          {[0, 1, 2].map((row) => <div key={row} className="h-10 animate-pulse rounded-lg bg-[#e8f0ea]" />)}
        </div>
      ) : data && !data.available ? (
        <p className="mt-4 rounded-xl bg-white px-4 py-3 text-xs text-slate-600">{data.message}</p>
      ) : data ? (
        <>
          <p className="mt-4 text-xs leading-5 text-[#33463c]">{data.summary}</p>
          <dl className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4">
            {[
              ['Expected income', Number(data.expected_income)],
              ['Bills and regular payments', committedBills],
              ['Goal saving', committedGoals],
              ['Left for spending', Number(data.room)],
            ].map(([label, value]) => (
              <div key={label as string} className="rounded-xl bg-white px-3 py-2.5">
                <dt className="text-[10px] text-slate-500">{label}</dt>
                <dd className="mt-0.5 text-sm font-semibold text-[#263830]">{formatCurrency(value as number, data.currency)}</dd>
              </div>
            ))}
          </dl>
          <p className="mt-2 flex items-start gap-1.5 text-[10px] leading-4 text-slate-500">
            <Info size={11} className="mt-0.5 shrink-0" aria-hidden="true" /> {data.income_note}
          </p>

          <ul className="mt-4 divide-y divide-[#e7eee8] rounded-xl border border-[#e3ece5] bg-white">
            {data.items.map((item) => (
              <li key={item.category_id} className="px-4 py-3">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="min-w-0">
                    <p className="flex flex-wrap items-center gap-2 text-sm font-semibold text-[#293a32]">
                      {item.category_name}
                      <span className="rounded-full bg-[#f1f3ef] px-2 py-0.5 text-[10px] font-medium text-slate-500">
                        {item.kind === 'essential' ? 'Essential' : 'Flexible'}
                      </span>
                      {item.manual_override && (
                        <span className="rounded-full bg-[#fff7e9] px-2 py-0.5 text-[10px] font-medium text-[#8a5f25]">Your own limit</span>
                      )}
                    </p>
                    <p className="mt-0.5 text-[11px] text-slate-500">
                      Typical {formatCurrency(Number(item.typical), data.currency)}
                      {item.current_limit !== null && ` · now ${formatCurrency(Number(item.current_limit), data.currency)}`}
                    </p>
                  </div>
                  <div className="flex items-center gap-3">
                    <div className="text-right">
                      <p className="text-sm font-semibold text-[#16845b]">{formatCurrency(Number(item.suggested), data.currency)}</p>
                      <Change item={item} currency={data.currency} />
                    </div>
                    <button
                      type="button"
                      onClick={() => void apply([item.category_id])}
                      disabled={busy !== null || item.change === '0.00'}
                      className="whitespace-nowrap rounded-lg border border-[#cfe2d5] bg-white px-2.5 py-1.5 text-[11px] font-semibold text-[#16845b] hover:bg-[#f2f8f4] disabled:opacity-40"
                    >
                      {item.change === '0.00' ? 'In use' : busy === item.category_id ? 'Applying…' : item.manual_override ? 'Use this instead' : 'Apply'}
                    </button>
                  </div>
                </div>
                <details className="mt-1.5">
                  <summary className="cursor-pointer text-[11px] font-medium text-[#4f6b5a]">Why this limit</summary>
                  <ul className="mt-1.5 list-disc space-y-0.5 pl-5 text-[11px] leading-5 text-slate-600">
                    {item.reasons.map((reason) => <li key={reason}>{reason}</li>)}
                  </ul>
                </details>
              </li>
            ))}
          </ul>
          {data.is_mostly_demo_data && (
            <p className="mt-3 text-[10px] text-[#8a5f25]">Based mostly on demo or sandbox data, not real transactions.</p>
          )}
        </>
      ) : null}
    </section>
  )
}
