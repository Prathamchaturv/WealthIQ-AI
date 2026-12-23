import { useEffect, useState } from 'react'
import { PiggyBank } from 'lucide-react'
import {
  acceptSurplus,
  dismissSurplus,
  getSurplusHistory,
  suggestSurplus,
  type SurplusSuggestion,
} from '../../lib/finance'
import { formatCurrency } from '../../lib/format'

const STATUS_LABEL: Record<SurplusSuggestion['status'], string> = {
  none: 'No surplus',
  suggested: 'Suggested',
  accepted: 'Added to goals',
  dismissed: 'Skipped',
  expired: 'Replaced by a newer suggestion',
}

function shortDate(value: string | null): string {
  if (!value) return ''
  return new Date(value).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })
}

export function SurplusCard({
  currency,
  version,
  onAccepted,
}: {
  currency: string
  version: number
  onAccepted: (message: string) => void
}) {
  const [suggestion, setSuggestion] = useState<SurplusSuggestion | null>(null)
  const [history, setHistory] = useState<SurplusSuggestion[]>([])
  const [amounts, setAmounts] = useState<Record<string, string>>({})
  const [loadedKey, setLoadedKey] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const key = `${currency}:${version}`
  const loading = !error && loadedKey !== key

  useEffect(() => {
    if (!currency) return
    let active = true
    Promise.all([suggestSurplus(currency), getSurplusHistory()])
      .then(([next, past]) => {
        if (!active) return
        setSuggestion(next)
        setHistory(past.filter((item) => item.id !== next.id && item.status !== 'expired').slice(0, 3))
        setAmounts(Object.fromEntries(next.items.map((item) => [item.id ?? item.goal_name, item.suggested_amount])))
        setError(null)
        setLoadedKey(`${currency}:${version}`)
      })
      .catch((requestError: unknown) => {
        if (active) setError(requestError instanceof Error ? requestError.message : 'Unable to check for a surplus.')
      })
    return () => {
      active = false
    }
  }, [currency, version])

  async function accept() {
    if (!suggestion?.id) return
    setBusy(true)
    setError(null)
    try {
      const items = suggestion.items
        .filter((item) => item.id)
        .map((item) => ({ item_id: item.id as string, amount: Number(amounts[item.id as string] || 0).toFixed(2) }))
      const result = await acceptSurplus(suggestion.id, items)
      setSuggestion(result)
      const total = result.items.reduce((sum, item) => sum + Number(item.accepted_amount ?? 0), 0)
      onAccepted(`${formatCurrency(total, result.currency)} recorded toward your goals. No money was moved.`)
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Unable to record these contributions.')
    } finally {
      setBusy(false)
    }
  }

  async function dismiss() {
    if (!suggestion?.id) return
    setBusy(true)
    try {
      setSuggestion(await dismissSurplus(suggestion.id))
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Unable to skip this suggestion.')
    } finally {
      setBusy(false)
    }
  }

  const total = suggestion
    ? suggestion.items.reduce((sum, item) => sum + Number(amounts[item.id ?? item.goal_name] || 0), 0)
    : 0
  const invalid = suggestion?.items.some((item) => {
    const value = Number(amounts[item.id ?? item.goal_name] || 0)
    return value < 0 || value > Number(item.suggested_amount) || Number.isNaN(value)
  })

  return (
    <section aria-labelledby="surplus-title" className="mb-5 rounded-2xl border border-[#d9e8de] bg-[#f8fbf8] p-5 sm:p-6">
      <div className="flex items-start gap-3">
        <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-white text-[#16845b] shadow-sm">
          <PiggyBank size={17} aria-hidden="true" />
        </span>
        <div className="min-w-0 flex-1">
          <h2 id="surplus-title" className="text-sm font-semibold text-[#293a32]">Surplus to goals</h2>
          <p className="mt-1 text-xs text-slate-500">
            Money left after bills and budgets, split across your goals. Accepting records contributions in WealthIQ only; no money is moved.
          </p>
        </div>
      </div>

      {error && <p role="alert" className="mt-4 text-xs text-[#a64e43]">{error}</p>}
      {loading ? (
        <div className="mt-4 h-20 animate-pulse rounded-xl bg-[#e8f0ea]" aria-label="Checking for a surplus" />
      ) : suggestion ? (
        <div className="mt-4">
          {suggestion.status === 'suggested' || suggestion.status === 'none' ? (
            <>
              {suggestion.status === 'suggested' && (
                <p className="text-[24px] font-semibold tracking-[-0.03em] text-[#172a25]">
                  {formatCurrency(Number(suggestion.surplus_amount), suggestion.currency)}
                  <span className="ml-2 text-xs font-normal text-slate-500">surplus after bills, budgets and a one-month buffer</span>
                </p>
              )}
              <p className="mt-1 text-xs leading-5 text-[#33463c]">{suggestion.explanation}</p>
            </>
          ) : (
            <p role="status" className="text-xs font-medium text-[#28704e]">
              {STATUS_LABEL[suggestion.status]}
              {suggestion.decided_at ? ` on ${shortDate(suggestion.decided_at)}` : ''}.
            </p>
          )}

          {suggestion.items.length > 0 && (
            <ul className="mt-4 divide-y divide-[#e7eee8] rounded-xl border border-[#e3ece5] bg-white">
              {suggestion.items.map((item) => {
                const itemKey = item.id ?? item.goal_name
                return (
                  <li key={itemKey} className="flex flex-col gap-2 px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
                    <div className="min-w-0">
                      <p className="text-sm font-semibold text-[#293a32]">{item.goal_name}</p>
                      <p className="mt-0.5 text-[11px] leading-4 text-slate-500">{item.reason}</p>
                    </div>
                    {suggestion.status === 'suggested' ? (
                      <label className="flex shrink-0 items-center gap-2 text-[11px] text-slate-500">
                        <span className="sr-only">Amount for {item.goal_name}</span>
                        <input
                          type="number"
                          min="0"
                          max={item.suggested_amount}
                          step="1"
                          value={amounts[itemKey] ?? ''}
                          onChange={(event) => setAmounts({ ...amounts, [itemKey]: event.target.value })}
                          className="w-32 rounded-lg border border-[#e5e9e3] px-2.5 py-1.5 text-right text-sm"
                        />
                        <span>{suggestion.currency}</span>
                      </label>
                    ) : (
                      <p className="shrink-0 text-sm font-semibold text-[#16845b]">
                        {formatCurrency(Number(item.accepted_amount ?? item.suggested_amount), suggestion.currency)}
                      </p>
                    )}
                  </li>
                )
              })}
            </ul>
          )}

          {suggestion.status === 'suggested' && (
            <div className="mt-4 flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => void accept()}
                disabled={busy || invalid || total <= 0}
                className="rounded-xl bg-[#16845b] px-4 py-2.5 text-xs font-semibold text-white hover:bg-[#116e4b] disabled:opacity-50"
              >
                {busy ? 'Recording…' : `Add ${formatCurrency(total, suggestion.currency)} to goals`}
              </button>
              <button
                type="button"
                onClick={() => void dismiss()}
                disabled={busy}
                className="rounded-xl border border-[#e5e9e3] bg-white px-4 py-2.5 text-xs font-semibold text-slate-600 disabled:opacity-50"
              >
                Not now
              </button>
              {invalid && <p className="text-[11px] text-[#a64e43]">Amounts can be lowered, not raised above the suggestion.</p>}
            </div>
          )}

          {suggestion.lines.length > 0 && (
            <details className="mt-4">
              <summary className="cursor-pointer text-[11px] font-medium text-[#4f6b5a]">How this was worked out</summary>
              <dl className="mt-2 max-w-md space-y-1 text-[11px]">
                {suggestion.lines.map((line) => (
                  <div key={line.label} className="flex justify-between gap-4">
                    <dt className="text-slate-500">{line.label}</dt>
                    <dd className="font-medium text-[#33463c]">{formatCurrency(Number(line.amount), suggestion.currency)}</dd>
                  </div>
                ))}
              </dl>
            </details>
          )}
          {suggestion.data_message && <p className="mt-3 text-[10px] leading-4 text-[#8a5f25]">{suggestion.data_message}</p>}

          {history.length > 0 && (
            <div className="mt-4 border-t border-[#e3ece5] pt-3">
              <h3 className="text-[11px] font-semibold text-[#4f6b5a]">Earlier suggestions</h3>
              <ul className="mt-1.5 space-y-1 text-[11px] text-slate-500">
                {history.map((item) => (
                  <li key={item.id}>
                    {shortDate(item.created_at)}: {formatCurrency(Number(item.surplus_amount), item.currency)} suggested,{' '}
                    {STATUS_LABEL[item.status].toLowerCase()}
                    {item.status === 'accepted' &&
                      ` (${formatCurrency(item.items.reduce((sum, row) => sum + Number(row.accepted_amount ?? 0), 0), item.currency)})`}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      ) : null}
    </section>
  )
}
