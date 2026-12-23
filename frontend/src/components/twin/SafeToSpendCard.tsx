import { useEffect, useState } from 'react'
import { ArrowUpRight, ShieldCheck } from 'lucide-react'
import { getSafeToSpend, type SafeToSpend } from '../../lib/finance'
import { formatCurrency } from '../../lib/format'

function longDate(value: string): string {
  const [year, month, day] = value.split('-').map(Number)
  return new Date(year, month - 1, day).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })
}

export function SafeToSpendCard({ currency, onOpenTwin }: { currency?: string; onOpenTwin: () => void }) {
  const [result, setResult] = useState<SafeToSpend | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loadedFor, setLoadedFor] = useState<string | undefined>(undefined)
  const loading = !error && (result === null || loadedFor !== currency)

  useEffect(() => {
    let active = true
    getSafeToSpend(currency)
      .then((data) => {
        if (active) {
          setResult(data)
          setError(null)
          setLoadedFor(currency)
        }
      })
      .catch((requestError: unknown) => {
        if (active) setError(requestError instanceof Error ? requestError.message : 'Unable to work out a safe amount.')
      })
    return () => {
      active = false
    }
  }, [currency])

  return (
    <section
      aria-labelledby="safe-to-spend-title"
      className="flex flex-col gap-4 rounded-2xl border border-[#d9e8de] bg-[#f6fbf7] p-5 sm:flex-row sm:items-center sm:justify-between"
    >
      <div className="flex min-w-0 items-start gap-3">
        <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-white text-[#16845b] shadow-sm">
          <ShieldCheck size={19} aria-hidden="true" />
        </span>
        <div className="min-w-0">
          <h2 id="safe-to-spend-title" className="text-[11px] font-semibold uppercase tracking-[0.08em] text-[#4f6b5a]">
            Safe to spend today
          </h2>
          {loading ? (
            <div className="mt-2 h-7 w-40 animate-pulse rounded-lg bg-[#e3efe6]" aria-label="Working out a safe amount" />
          ) : error ? (
            <p role="alert" className="mt-1 text-xs text-[#a64e43]">{error}</p>
          ) : result && result.amount !== null ? (
            <>
              <p className="mt-1 text-[26px] font-semibold tracking-[-0.04em] text-[#172a25]">
                {formatCurrency(Number(result.amount), result.currency)}
              </p>
              <p className="mt-0.5 text-[11px] leading-5 text-slate-500">
                On top of your usual spending, keeping the chance of running short under{' '}
                {Math.round(result.risk_limit * 100)}%{' '}
                {result.next_income_date
                  ? `until ${result.next_income_source ?? 'your next income'} on ${longDate(result.next_income_date)}.`
                  : `for the next ${result.window_days} days (no regular income found).`}
              </p>
              {result.data.is_mostly_demo_data && (
                <p className="mt-1 text-[10px] font-medium text-[#a87330]">Based mostly on demo data, not real transactions.</p>
              )}
            </>
          ) : (
            <p className="mt-1 text-xs leading-5 text-slate-500">{result?.data.message ?? 'Not enough history yet.'}</p>
          )}
        </div>
      </div>
      <button
        type="button"
        onClick={onOpenTwin}
        className="inline-flex shrink-0 items-center gap-1 self-start rounded-lg border border-[#cfe2d5] bg-white px-3 py-2 text-[11px] font-semibold text-[#16734f] hover:bg-[#eef6f0] sm:self-center"
      >
        Open Twin <ArrowUpRight size={12} aria-hidden="true" />
      </button>
    </section>
  )
}
