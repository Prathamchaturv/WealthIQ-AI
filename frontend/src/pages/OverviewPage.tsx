import { lazy, Suspense, useEffect, useMemo, useState } from 'react'
import {
  ArrowUpRight,
  Banknote,
  CalendarDays,
  CreditCard,
  PiggyBank,
  Wallet,
} from 'lucide-react'
import { ChartCard } from '../components/ChartCard'
import { EmptyState } from '../components/EmptyState'
import { LoadingState } from '../components/LoadingState'
import { InsightCard } from '../components/InsightCard'
import { BudgetProgress } from '../components/BudgetProgress'
import { SavingsGoalCard } from '../components/SavingsGoalCard'
import { StatCard } from '../components/StatCard'
import { TransactionTable } from '../components/TransactionTable'
import { UpcomingBillCard } from '../components/UpcomingBillCard'
import { SafeToSpendCard } from '../components/twin/SafeToSpendCard'
import {
  getDashboardSummary,
  getFinancialInsights,
  type DashboardSummary,
  type FinancialInsight,
} from '../lib/finance'
import { formatCurrency } from '../lib/format'
import type { PageId, Transaction } from '../types'

const CashFlowChart = lazy(() =>
  import('../components/CashFlowChart').then((module) => ({
    default: module.CashFlowChart,
  })),
)
const ExpenseBreakdown = lazy(() =>
  import('../components/ExpenseBreakdown').then((module) => ({
    default: module.ExpenseBreakdown,
  })),
)

function dateOnly(value: Date): string {
  const year = value.getFullYear()
  const month = String(value.getMonth() + 1).padStart(2, '0')
  const day = String(value.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

function dashboardRange(range: string): [string, string] {
  const end = new Date()
  const start = new Date(end.getFullYear(), end.getMonth(), 1)
  if (range === 'three-months') start.setMonth(start.getMonth() - 2)
  if (range === 'six-months') start.setMonth(start.getMonth() - 5)
  if (range === 'year-to-date') start.setMonth(0)
  return [dateOnly(start), dateOnly(end)]
}

function formatDateOnly(value: string): string {
  const [year, month, day] = value.split('-').map(Number)
  return new Date(year, month - 1, day).toLocaleDateString('en-IN', {
    day: 'numeric',
    month: 'short',
  })
}

type OverviewPageProps = {
  query: string
  firstName: string
  onNavigate: (page: PageId) => void
  onDemoModeChange: (demoMode: boolean) => void
}

export function OverviewPage({
  query,
  firstName,
  onNavigate,
  onDemoModeChange,
}: OverviewPageProps) {
  const [summary, setSummary] = useState<DashboardSummary | null>(null)
  const [insights, setInsights] = useState<FinancialInsight[]>([])
  const [loading, setLoading] = useState(true)
  const [insightsLoading, setInsightsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [insightsError, setInsightsError] = useState<string | null>(null)
  const [insightsReload, setInsightsReload] = useState(0)
  const [currency, setCurrency] = useState('')
  const [range, setRange] = useState('this-month')
  const [dateFrom, dateTo] = useMemo(() => dashboardRange(range), [range])

  useEffect(() => {
    let active = true
    getDashboardSummary(currency || undefined, dateFrom, dateTo)
      .then((data) => {
        if (active) {
          setSummary(data)
          onDemoModeChange(data.demo_mode)
        }
      })
      .catch((requestError: unknown) => {
        if (active) {
          setError(
            requestError instanceof Error
              ? requestError.message
              : 'Unable to load your financial summary.',
          )
        }
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [currency, dateFrom, dateTo, onDemoModeChange])

  useEffect(() => {
    let active = true
    getFinancialInsights()
      .then((result) => {
        if (active) setInsights(result)
      })
      .catch((requestError: unknown) => {
        if (active) {
          setInsightsError(
            requestError instanceof Error
              ? requestError.message
              : 'Unable to load personalized insights.',
          )
        }
      })
      .finally(() => {
        if (active) setInsightsLoading(false)
      })
    return () => {
      active = false
    }
  }, [insightsReload])

  const recentTransactions = useMemo<Transaction[]>(() => {
    if (!summary) return []
    const search = query.trim().toLocaleLowerCase()
    return summary.recent_transactions
      .filter((transaction) =>
        !search ||
        [
          transaction.description,
          transaction.merchant ?? '',
          transaction.category_name ?? '',
          transaction.account_name,
        ].some((value) => value.toLocaleLowerCase().includes(search)),
      )
      .map((transaction) => ({
        id: transaction.id,
        name: transaction.merchant || transaction.description,
        detail: transaction.account_name,
        category: transaction.category_name ?? 'Uncategorized',
        date: new Date(transaction.occurred_at).toLocaleDateString('en-IN'),
        amount: Number(transaction.amount),
        direction: transaction.direction,
        status: 'Completed',
        currency: transaction.currency,
        categorizationSource: transaction.categorization_source,
        categorizationConfidence: transaction.categorization_confidence,
      }))
  }, [query, summary])

  if (loading && !summary) {
    return (
      <div className="rounded-2xl border border-[#e7e9e4] bg-white">
        <LoadingState label="Loading your financial overview" rows={6} />
      </div>
    )
  }

  if (error || !summary) {
    return (
      <div className="rounded-2xl border border-[#e7e9e4] bg-white">
        <EmptyState
          title="Your overview could not be loaded"
          description={error ?? 'The API did not return a financial summary.'}
          actionLabel="Retry"
          onAction={() => {
            setSummary(null)
            setLoading(true)
            setError(null)
            void getDashboardSummary(currency || undefined, dateFrom, dateTo)
              .then((data) => {
                setSummary(data)
                onDemoModeChange(data.demo_mode)
              })
              .catch((requestError: unknown) => {
                setError(
                  requestError instanceof Error
                    ? requestError.message
                    : 'Unable to load your financial summary.',
                )
              })
              .finally(() => setLoading(false))
          }}
        />
      </div>
    )
  }

  const cashFlow = summary.cash_flow.map((month) => ({
    month: month.month,
    income: Number(month.income),
    expenses: Number(month.expenses),
  }))
  const expenseCategories = summary.expense_categories.map((category) => ({
    name: category.name,
    amount: Number(category.amount),
    color: category.color,
  }))
  const totalIncome = Number(summary.monthly_income)
  const totalExpenses = Number(summary.monthly_expenses)
  const savings = totalIncome - totalExpenses
  const noAccountData = summary.currencies.length === 0
  const budgetItems = summary.budget_progress.map((budget) => ({
    category: budget.category,
    spent: Number(budget.spent),
    limit: Number(budget.limit),
    color: budget.color,
  }))
  const billItems = summary.upcoming_bills.map((bill) => ({
    name: bill.name,
    provider: bill.frequency,
    dueDate: formatDateOnly(bill.due_date),
    amount: Number(bill.amount),
    initials: bill.name.slice(0, 1).toUpperCase(),
    color: '#16845b',
  }))
  const goalItems = summary.savings_goals.map((goal, index) => ({
    name: goal.name,
    target: Number(goal.target_amount),
    saved: Number(goal.current_amount),
    dueDate: goal.target_date
      ? formatDateOnly(goal.target_date)
      : goal.estimated_completion_date
        ? `Est. ${formatDateOnly(goal.estimated_completion_date)}`
        : 'No date',
    color: ['#16845b', '#d89a5c', '#7088a3'][index % 3],
    icon: (['shield', 'travel', 'home'] as const)[index % 3],
  }))
  const visibleInsights = insights
    .filter((insight) => insight.currency === summary.currency)
    .sort((left, right) => {
      const priority = { high: 0, medium: 1, low: 2 }
      return priority[left.severity] - priority[right.severity]
    })
    .slice(0, 3)

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-[13px] text-slate-500">
            Welcome back, <span className="font-semibold text-[#33463b]">{firstName}</span>
          </p>
          <p className="mt-1 text-[11px] text-slate-400">
            Your financial snapshot · {summary.period_label}.
          </p>
        </div>
        <label className="inline-flex items-center gap-2 rounded-lg border border-[#e7e9e4] bg-white px-3 py-2 text-[11px] font-medium text-slate-500">
          <CalendarDays size={13} aria-hidden="true" />
          {summary.currencies.length > 1 ? (
            <select
              aria-label="Dashboard currency"
              value={summary.currency}
              onChange={(event) => {
                setError(null)
                setLoading(true)
                setCurrency(event.target.value)
              }}
              className="bg-transparent outline-none"
            >
              {summary.currencies.map((availableCurrency) => (
                <option key={availableCurrency} value={availableCurrency}>{availableCurrency}</option>
              ))}
            </select>
          ) : (
            <span>{summary.currency}</span>
          )}
          <select
            aria-label="Dashboard date range"
            value={range}
            onChange={(event) => {
              setError(null)
              setLoading(true)
              setRange(event.target.value)
            }}
            className="bg-transparent outline-none"
          >
            <option value="this-month">This month</option>
            <option value="three-months">Last 3 months</option>
            <option value="six-months">Last 6 months</option>
            <option value="year-to-date">Year to date</option>
          </select>
        </label>
      </div>

      {error && (
        <p role="alert" className="rounded-xl border border-[#f1d8d2] bg-[#fff7f5] px-4 py-3 text-xs text-[#a64e43]">
          {error}
        </p>
      )}

      <section
        aria-label="Financial summary"
        className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4"
      >
        <article className="flex min-h-[148px] flex-col justify-between rounded-2xl border border-[#203746] bg-[#203746] p-5 text-white shadow-[0_8px_24px_rgba(32,55,70,0.12)]">
          <div className="flex items-start justify-between gap-3">
            <div>
              <p className="text-[11px] font-medium uppercase tracking-[0.08em] text-white/65">Net balance</p>
              <p className="mt-1 text-[10px] text-white/50">Across your active {summary.currency} accounts</p>
            </div>
            <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-white/10 text-[#a6d7b6]">
              <Wallet size={18} strokeWidth={1.8} aria-hidden="true" />
            </span>
          </div>
          <p className="mt-4 break-words text-[25px] font-semibold tracking-[-0.04em] sm:text-[27px]">
            {formatCurrency(Number(summary.total_balance), summary.currency)}
          </p>
        </article>
        <StatCard
          label={range === 'this-month' ? 'Monthly income' : 'Income in period'}
          value={formatCurrency(totalIncome, summary.currency)}
          comparison={summary.period_label}
          trend="neutral"
          icon={Banknote}
          iconTone="green"
          valueTone="positive"
        />
        <StatCard
          label={range === 'this-month' ? 'Monthly expenses' : 'Expenses in period'}
          value={formatCurrency(totalExpenses, summary.currency)}
          comparison={summary.period_label}
          trend="neutral"
          icon={CreditCard}
          iconTone="coral"
          valueTone="negative"
        />
        <StatCard
          label="Savings rate"
          value={`${Number(summary.savings_rate).toLocaleString('en-IN')}%`}
          comparison={`${formatCurrency(savings, summary.currency)} saved in this period`}
          trend={savings < 0 ? 'negative' : 'neutral'}
          icon={PiggyBank}
          iconTone="amber"
          valueTone={savings < 0 ? 'negative' : 'positive'}
        />
      </section>

      {!noAccountData && <SafeToSpendCard currency={summary.currency} onOpenTwin={() => onNavigate('twin')} />}

      <section className="grid min-w-0 grid-cols-1 gap-5 xl:grid-cols-3">
        <ChartCard
          title="Cash flow"
          description={`Income and expenses · ${summary.period_label}`}
          action={
            <span className="rounded-lg border border-[#e8ebe6] bg-[#fafbf9] px-2.5 py-1.5 text-[10px] font-medium text-slate-500">
              {summary.currency}
            </span>
          }
          className="xl:col-span-2"
          bodyClassName="pb-4 sm:pb-5"
        >
          {noAccountData ? (
            <EmptyState
              title="No account activity yet"
              description="Add an account and record transactions to see your cash flow."
              actionLabel="Manage accounts"
              onAction={() => onNavigate('accounts')}
            />
          ) : (
            <Suspense fallback={<LoadingState label="Loading cash flow chart" rows={3} />}>
              <CashFlowChart data={cashFlow} currency={summary.currency} />
            </Suspense>
          )}
        </ChartCard>

        <ChartCard
          title="Where your money goes"
          description={`${formatCurrency(totalExpenses, summary.currency)} spent in this period`}
        >
          {expenseCategories.length === 0 ? (
            <EmptyState
              title="No expenses recorded"
              description="Categorized expenses will appear here after you add transactions."
            />
          ) : (
            <Suspense fallback={<LoadingState label="Loading expense breakdown" rows={2} />}>
              <ExpenseBreakdown categories={expenseCategories} currency={summary.currency} />
            </Suspense>
          )}
        </ChartCard>
      </section>

      <section className="grid min-w-0 grid-cols-1 gap-5 xl:grid-cols-3">
        <ChartCard
          title={query.trim() ? 'Matching transactions' : 'Recent transactions'}
          description={query.trim() ? `Results for “${query.trim()}”` : 'Your latest recorded account activity'}
          className="xl:col-span-2"
          bodyClassName="pt-2"
          action={
            <button type="button" onClick={() => onNavigate('transactions')} className="inline-flex items-center gap-1 rounded-lg px-1 py-1 text-[11px] font-semibold text-[#16845b] hover:text-[#0f6847]">
              View all <ArrowUpRight size={13} aria-hidden="true" />
            </button>
          }
        >
          {recentTransactions.length === 0 && query.trim() ? (
            <EmptyState title="No matching transactions" description="Try a different search term or view all recorded activity." />
          ) : (
            <TransactionTable
              transactions={recentTransactions}
              onViewAll={() => onNavigate('transactions')}
            />
          )}
        </ChartCard>

        {budgetItems.length ? (
          <BudgetProgress
            budgets={budgetItems}
            periodLabel={summary.month_label}
            onViewAll={() => onNavigate('budgets')}
          />
        ) : (
          <ChartCard title="Budget progress" description="Current-month spending limits">
            <EmptyState
              title="No budgets set up"
              description="Create category budgets to track current-month spending."
              actionLabel="Set a budget"
              onAction={() => onNavigate('budgets')}
            />
          </ChartCard>
        )}
      </section>

      <section className="grid min-w-0 grid-cols-1 gap-5 xl:grid-cols-3">
        <ChartCard
          title="Savings goals"
          description="Track progress toward the things that matter to you"
          className="xl:col-span-2"
        >
          {goalItems.length ? (
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              {goalItems.slice(0, 4).map((goal) => (
                <SavingsGoalCard key={goal.name} goal={goal} />
              ))}
            </div>
          ) : (
            <EmptyState
              title="No savings goals yet"
              description="Create a goal and record contributions to track progress."
              actionLabel="Create a goal"
              onAction={() => onNavigate('goals')}
            />
          )}
        </ChartCard>

        <ChartCard title="Upcoming bills" description="Bills and subscriptions you track">
          {billItems.length ? (
            <div className="space-y-3">
              <p className="text-[11px] text-slate-500">
                Estimated monthly recurring: {formatCurrency(Number(summary.monthly_recurring_total), summary.currency)}
              </p>
              {billItems.map((bill) => (
                <UpcomingBillCard key={`${bill.name}-${bill.dueDate}`} bill={bill} />
              ))}
              <button type="button" onClick={() => onNavigate('bills')} className="text-xs font-semibold text-[#16845b] hover:text-[#0f6847]">Manage bills</button>
            </div>
          ) : (
            <EmptyState
              title="No upcoming bills"
              description="Track recurring payments here. WealthIQ will not initiate payments."
              actionLabel="Manage bills"
              onAction={() => onNavigate('bills')}
            />
          )}
        </ChartCard>
      </section>

      <ChartCard title="AI financial insights" description="Personalized observations from your recorded activity">
        {insightsLoading ? (
          <LoadingState label="Loading personalized insights" rows={2} />
        ) : insightsError ? (
          <EmptyState
            title="Insights could not be loaded"
            description={insightsError}
            actionLabel="Try again"
            onAction={() => {
              setInsightsLoading(true)
              setInsightsError(null)
              setInsightsReload((value) => value + 1)
            }}
          />
        ) : visibleInsights.length === 0 ? (
          <EmptyState
            title="No current insights"
            description="There are no current personalized observations for this currency. Insights update as your financial records change."
            actionLabel="Explore insights"
            onAction={() => onNavigate('insights')}
          />
        ) : (
          <div className="grid gap-3 lg:grid-cols-2">
            {visibleInsights.map((insight) => (
              <InsightCard
                key={insight.id}
                insight={insight}
                onNavigate={onNavigate}
              />
            ))}
            <button
              type="button"
              onClick={() => onNavigate('insights')}
              className="text-left text-[11px] font-semibold text-[#16845b] hover:text-[#116e4b]"
            >
              Explore all insights
            </button>
          </div>
        )}
      </ChartCard>
    </div>
  )
}
