import { useCallback, useEffect, useState } from 'react'
import {
  AlertTriangle,
  ArrowDownRight,
  ArrowRight,
  CalendarClock,
  Coins,
  CreditCard,
  Lightbulb,
  RefreshCw,
  Target,
  TrendingUp,
} from 'lucide-react'
import { EmptyState } from '../components/EmptyState'
import { LoadingState } from '../components/LoadingState'
import { getFinancialInsights } from '../lib/finance'
import type { FinancialInsight } from '../lib/finance'
import type { PageId } from '../types'
import { PageHeader } from './PageHeader'

type InsightsPageProps = {
  onNavigate: (page: PageId) => void
}

const insightIcons = {
  spending_trend: TrendingUp,
  budget_warning: AlertTriangle,
  bill_risk: CalendarClock,
  cash_flow: AlertTriangle,
  savings_opportunity: ArrowDownRight,
  goal_pacing: Target,
  subscription_review: CreditCard,
  money_leak: Coins,
  subscription_price_increase: TrendingUp,
}

const insightLabels: Record<FinancialInsight['insight_type'], string> = {
  spending_trend: 'Spending trend',
  budget_warning: 'Budget',
  bill_risk: 'Bill reminder',
  cash_flow: 'Cash-flow risk',
  savings_opportunity: 'Savings opportunity',
  goal_pacing: 'Goal progress',
  subscription_review: 'Subscription review',
  money_leak: 'Money leak',
  subscription_price_increase: 'Price increase',
}

const insightPage: Record<FinancialInsight['insight_type'], PageId> = {
  spending_trend: 'transactions',
  budget_warning: 'budgets',
  bill_risk: 'bills',
  cash_flow: 'forecasts',
  savings_opportunity: 'goals',
  goal_pacing: 'goals',
  subscription_review: 'bills',
  money_leak: 'budgets',
  subscription_price_increase: 'bills',
}

function InsightTile({
  insight,
  onNavigate,
}: {
  insight: FinancialInsight
  onNavigate: (page: PageId) => void
}) {
  const Icon = insightIcons[insight.insight_type]
  const severityStyles = {
    high: 'border-[#f1d8d2] bg-[#fff9f7] text-[#a54c40]',
    medium: 'border-[#efe2c9] bg-[#fffdf7] text-[#9a6b27]',
    low: 'border-[#dfeae2] bg-[#fbfdfb] text-[#47735a]',
  }[insight.severity]
  const evidence = Object.entries(insight.supporting_data)
    .filter(([key]) => !['category', 'bill', 'goal', 'subscription', 'merchant'].includes(key))
    .slice(0, 3)

  return (
    <article className="flex h-full flex-col rounded-2xl border border-[#e7e9e4] bg-white p-5 shadow-[0_1px_2px_rgba(27,39,35,0.03)]">
      <div className="flex items-start justify-between gap-3">
        <span className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[10px] font-semibold ${severityStyles}`}>
          <Icon size={12} aria-hidden="true" />
          {insightLabels[insight.insight_type]}
        </span>
        <span className="shrink-0 text-[10px] text-slate-400">
          {insight.currency} · {new Date(insight.created_at).toLocaleDateString('en-IN', {
            day: 'numeric',
            month: 'short',
          })}
        </span>
      </div>
      <h3 className="mt-4 text-sm font-semibold leading-5 text-[#293a32]">
        {insight.title}
      </h3>
      <p className="mt-2 text-xs leading-5 text-slate-500">
        {insight.description}
      </p>
      {evidence.length > 0 && (
        <dl className="mt-4 grid grid-cols-1 gap-2 rounded-xl bg-[#f7f8f6] p-3 sm:grid-cols-3">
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
      <div className="mt-4 flex-1 border-t border-[#edf0eb] pt-3">
        <p className="text-[9px] font-semibold uppercase tracking-[0.08em] text-[#789081]">
          Suggested action
        </p>
        <p className="mt-1 text-xs leading-5 text-[#52645a]">
          {insight.suggested_action}
        </p>
      </div>
      <button
        type="button"
        onClick={() => onNavigate(insightPage[insight.insight_type])}
        className="mt-3 inline-flex w-fit items-center gap-1.5 text-[11px] font-semibold text-[#16845b] hover:text-[#116e4b]"
      >
        Review related records <ArrowRight size={13} aria-hidden="true" />
      </button>
    </article>
  )
}

function InsightSection({
  title,
  description,
  items,
  onNavigate,
}: {
  title: string
  description: string
  items: FinancialInsight[]
  onNavigate: (page: PageId) => void
}) {
  if (items.length === 0) return null
  return (
    <section className="mt-7">
      <div className="mb-3">
        <h3 className="text-sm font-semibold text-[#2c3b34]">{title}</h3>
        <p className="mt-1 text-xs text-slate-500">{description}</p>
      </div>
      <div className="grid gap-3 lg:grid-cols-2">
        {items.map((insight) => (
          <InsightTile
            key={insight.id}
            insight={insight}
            onNavigate={onNavigate}
          />
        ))}
      </div>
    </section>
  )
}

export function InsightsPage({ onNavigate }: InsightsPageProps) {
  const [insights, setInsights] = useState<FinancialInsight[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const refresh = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      setInsights(await getFinancialInsights())
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : 'Unable to load personalized insights.',
      )
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    let active = true
    getFinancialInsights()
      .then((result) => {
        if (active) setInsights(result)
      })
      .catch((requestError: unknown) => {
        if (active) {
          setError(
            requestError instanceof Error
              ? requestError.message
              : 'Unable to load personalized insights.',
          )
        }
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [])

  const highPriority = insights.filter((insight) => insight.severity === 'high')
  const spendingTrends = insights.filter(
    (insight) => insight.insight_type === 'spending_trend',
  )
  const savingsOpportunities = insights.filter((insight) =>
    ['savings_opportunity', 'goal_pacing', 'subscription_review'].includes(
      insight.insight_type,
    ),
  )
  const financialRisks = insights.filter((insight) =>
    insight.severity !== 'high' &&
    ['bill_risk', 'cash_flow', 'budget_warning'].includes(insight.insight_type),
  )

  return (
    <div>
      <PageHeader
        eyebrow="Personalized analysis"
        title="AI Insights"
        description="Deterministic, data-led observations from your transactions, budgets, bills and goals."
      >
        <button
          type="button"
          onClick={() => void refresh()}
          disabled={loading}
          className="inline-flex h-9 items-center justify-center gap-2 rounded-xl border border-[#e5e9e3] bg-white px-3 text-xs font-semibold text-[#52645a] transition hover:bg-[#f6f8f5] disabled:cursor-wait disabled:opacity-60"
        >
          <RefreshCw size={14} className={loading ? 'animate-spin' : ''} aria-hidden="true" />
          Refresh
        </button>
      </PageHeader>

      <div className="mb-5 flex items-start gap-3 rounded-xl border border-[#e1e9e2] bg-[#f3f8f3] px-4 py-3">
        <Lightbulb size={16} className="mt-0.5 shrink-0 text-[#4f8061]" aria-hidden="true" />
        <p className="text-xs leading-5 text-[#52645a]">
          These observations are calculated from your recorded financial activity. Forecasts are estimates, not guarantees, and transaction history cannot determine whether a subscription is still useful to you.
        </p>
      </div>

      {loading ? (
        <section className="rounded-2xl border border-[#e7e9e4] bg-white">
          <LoadingState label="Analyzing your financial activity" rows={4} />
        </section>
      ) : error ? (
        <section className="rounded-2xl border border-[#f1d8d2] bg-white p-5">
          <p role="alert" className="text-sm text-[#a54c40]">{error}</p>
          <button
            type="button"
            onClick={() => void refresh()}
            className="mt-3 rounded-lg bg-[#16845b] px-3 py-2 text-xs font-semibold text-white hover:bg-[#116e4b]"
          >
            Try again
          </button>
        </section>
      ) : insights.length === 0 ? (
        <section className="rounded-2xl border border-[#e7e9e4] bg-white">
          <EmptyState
            title="No new patterns to highlight"
            description="There are no current budget, bill, cash-flow or spending observations from the financial records available to analyze."
            icon={Lightbulb}
          />
        </section>
      ) : (
        <>
          {highPriority.length > 0 && (
            <section className="rounded-2xl border border-[#f0d9d3] bg-[#fffaf8] p-4 sm:p-5">
              <div className="mb-3 flex items-center gap-2">
                <AlertTriangle size={16} className="text-[#b45a4e]" aria-hidden="true" />
                <h3 className="text-sm font-semibold text-[#713f38]">Important alerts</h3>
                <span className="rounded-full bg-[#f8e6e1] px-2 py-0.5 text-[10px] font-semibold text-[#a54c40]">
                  {highPriority.length}
                </span>
              </div>
              <div className="grid gap-3 lg:grid-cols-2">
                {highPriority.map((insight) => (
                  <InsightTile
                    key={insight.id}
                    insight={insight}
                    onNavigate={onNavigate}
                  />
                ))}
              </div>
            </section>
          )}

          <InsightSection
            title="Spending trends"
            description="Changes are compared with the previous complete calendar month."
            items={spendingTrends}
            onNavigate={onNavigate}
          />
          <InsightSection
            title="Savings opportunities"
            description="Suggestions include only measurable changes in your spending or goal contribution pace."
            items={savingsOpportunities}
            onNavigate={onNavigate}
          />
          <InsightSection
            title="Upcoming financial risks"
            description="Bill dates, current budget use and trend-based cash-flow projections."
            items={financialRisks}
            onNavigate={onNavigate}
          />

          <section className="mt-7 rounded-2xl border border-[#e7e9e4] bg-white p-5">
            <h3 className="text-sm font-semibold text-[#2c3b34]">Recommended actions</h3>
            <ul className="mt-3 divide-y divide-[#edf0eb]">
              {insights.map((insight) => (
                <li key={`action-${insight.id}`} className="flex flex-col gap-2 py-3 sm:flex-row sm:items-center sm:justify-between">
                  <div className="flex min-w-0 items-start gap-2">
                    <ArrowRight size={14} className="mt-0.5 shrink-0 text-[#16845b]" aria-hidden="true" />
                    <div className="min-w-0">
                      <p className="text-xs font-semibold text-[#3d4d44]">{insight.title}</p>
                      <p className="mt-1 text-xs leading-5 text-slate-500">{insight.suggested_action}</p>
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => onNavigate(insightPage[insight.insight_type])}
                    className="ml-5 shrink-0 text-left text-[11px] font-semibold text-[#16845b] hover:text-[#116e4b] sm:ml-0"
                  >
                    Review
                  </button>
                </li>
              ))}
            </ul>
          </section>
        </>
      )}
    </div>
  )
}
