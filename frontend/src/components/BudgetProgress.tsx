import { ArrowUpRight } from 'lucide-react'
import type { Budget } from '../types'
import { formatCurrency } from '../lib/format'

type BudgetProgressProps = {
  budgets: Budget[]
  onViewAll?: () => void
  periodLabel?: string
}

export function BudgetProgress({
  budgets,
  onViewAll,
  periodLabel = 'Current-month spending plans',
}: BudgetProgressProps) {
  return (
    <section className="rounded-2xl border border-[#e7e9e4] bg-white p-5 shadow-[0_1px_2px_rgba(27,39,35,0.03)] sm:p-6">
      <header className="flex items-start justify-between gap-3">
        <div>
          <h2 className="text-[15px] font-semibold text-[#20332d]">
            Budget progress
          </h2>
          <p className="mt-1 text-xs text-slate-500">{periodLabel}</p>
        </div>
        <span className="rounded-full bg-[#f1f3ef] px-2.5 py-1 text-[10px] font-medium text-slate-500">
          {budgets.length} categories
        </span>
      </header>

      <div className="mt-5 space-y-5">
        {budgets.map((budget) => {
          const progress = Math.round((budget.spent / budget.limit) * 100)
          const warning = progress >= 100 ? 'exceeded' : progress >= 80 ? 'approaching' : 'normal'
          const barColor = warning === 'exceeded' ? '#d96d61' : warning === 'approaching' ? '#d99b59' : budget.color

          return (
            <div key={budget.category}>
              <div className="flex items-baseline justify-between gap-3">
                <p className="text-xs font-medium text-[#394840]">
                  {budget.category}
                </p>
                <p className="shrink-0 text-[11px] text-slate-500">
                  <span
                    className={`font-semibold ${warning === 'exceeded' ? 'text-[#ce6659]' : 'text-[#394840]'}`}
                  >
                    {formatCurrency(budget.spent)}
                  </span>{' '}
                  / {formatCurrency(budget.limit)}
                </p>
              </div>
              <div
                className="mt-2 h-1.5 overflow-hidden rounded-full bg-[#edf0eb]"
                role="progressbar"
                aria-label={`${budget.category} budget`}
                aria-valuemin={0}
                aria-valuemax={budget.limit}
                aria-valuenow={Math.min(budget.spent, budget.limit)}
              >
                <div
                  className="h-full rounded-full transition-all"
                  style={{
                    width: `${Math.min(progress, 100)}%`,
                    backgroundColor: barColor,
                  }}
                />
              </div>
            </div>
          )
        })}
      </div>

      {onViewAll && (
        <button
          type="button"
          onClick={onViewAll}
          className="mt-5 inline-flex items-center gap-1 rounded-lg py-1 text-xs font-semibold text-[#16845b] hover:text-[#0f6847] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#16845b]"
        >
          View all budgets
          <ArrowUpRight size={14} aria-hidden="true" />
        </button>
      )}
    </section>
  )
}
