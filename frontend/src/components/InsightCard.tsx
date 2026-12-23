import {
  AlertTriangle,
  ArrowRight,
  CalendarClock,
  Coins,
  CreditCard,
  Target,
  TrendingUp,
} from 'lucide-react'
import type { FinancialInsight } from '../lib/finance'
import type { PageId } from '../types'

const insightIcons: Record<FinancialInsight['insight_type'], typeof TrendingUp> = {
  spending_trend: TrendingUp,
  budget_warning: AlertTriangle,
  bill_risk: CalendarClock,
  cash_flow: AlertTriangle,
  savings_opportunity: Target,
  goal_pacing: Target,
  subscription_review: CreditCard,
  money_leak: Coins,
  subscription_price_increase: TrendingUp,
}

const insightLabels: Record<FinancialInsight['insight_type'], string> = {
  spending_trend: 'Spending trend',
  budget_warning: 'Budget warning',
  bill_risk: 'Bill reminder',
  cash_flow: 'Cash-flow risk',
  savings_opportunity: 'Savings opportunity',
  goal_pacing: 'Goal progress',
  subscription_review: 'Subscription review',
  money_leak: 'Money leak',
  subscription_price_increase: 'Price increase',
}

const severityStyles: Record<FinancialInsight['severity'], string> = {
  high: 'bg-[#fff0ed] text-[#a54c40]',
  medium: 'bg-[#fff7e8] text-[#9a6b27]',
  low: 'bg-[#eef4ef] text-[#4c6a59]',
}

export function InsightCard({
  insight,
  onNavigate,
}: {
  insight: FinancialInsight
  onNavigate: (page: PageId) => void
}) {
  const Icon = insightIcons[insight.insight_type]
  const evidence = Object.entries(insight.supporting_data)
    .filter(([key]) => !['category', 'bill', 'goal', 'subscription', 'merchant'].includes(key))
    .slice(0, 2)

  return (
    <article className="flex h-full flex-col rounded-2xl border border-[#e7e9e4] bg-white p-5 shadow-[0_1px_2px_rgba(27,39,35,0.03)] sm:p-6">
      <div className="flex items-center justify-between gap-3">
        <span className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[10px] font-semibold ${severityStyles[insight.severity]}`}>
          <Icon size={12} aria-hidden="true" />
          {insightLabels[insight.insight_type]}
        </span>
        <span className="shrink-0 text-[10px] text-slate-400">{insight.currency}</span>
      </div>
      <h3 className="mt-4 text-sm font-semibold leading-5 text-[#293a32]">
        {insight.title}
      </h3>
      <p className="mt-2 flex-1 text-xs leading-5 text-slate-500">
        {insight.description}
      </p>
      {evidence.length > 0 && (
        <dl className="mt-4 grid grid-cols-2 gap-2 border-t border-[#edf0eb] pt-3">
          {evidence.map(([key, value]) => (
            <div key={key} className="min-w-0">
              <dt className="truncate text-[9px] font-medium uppercase tracking-[0.06em] text-slate-400">
                {key.replaceAll('_', ' ')}
              </dt>
              <dd className="mt-0.5 truncate text-[11px] font-semibold text-[#46574e]">
                {String(value)}
              </dd>
            </div>
          ))}
        </dl>
      )}
      <div className="mt-4 border-t border-[#edf0eb] pt-3">
        <p className="text-xs leading-5 text-[#52645a]">
          {insight.suggested_action}
        </p>
        <button
          type="button"
          onClick={() => onNavigate('insights')}
          className="mt-3 inline-flex items-center gap-1.5 text-[11px] font-semibold text-[#16845b] hover:text-[#116e4b]"
        >
          View all insights <ArrowRight size={13} aria-hidden="true" />
        </button>
      </div>
    </article>
  )
}
