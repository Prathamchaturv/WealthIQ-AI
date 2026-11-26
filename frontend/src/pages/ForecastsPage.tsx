import { useEffect, useState } from 'react'
import {
  Activity,
  CalendarDays,
  CircleAlert,
  TrendingDown,
  TrendingUp,
  Wallet,
} from 'lucide-react'
import { ChartCard } from '../components/ChartCard'
import { EmptyState } from '../components/EmptyState'
import { ForecastChart } from '../components/ForecastChart'
import { LoadingState } from '../components/LoadingState'
import {
  getCashFlowForecast,
  type CashFlowForecast,
  type ForecastHorizon,
} from '../lib/finance'
import { formatCurrency } from '../lib/format'
import { PageHeader } from './PageHeader'

const HORIZONS: { value: ForecastHorizon; label: string }[] = [
  { value: '30d', label: 'Next 30 days' },
  { value: '3m', label: '3 months' },
  { value: '6m', label: '6 months' },
  { value: '12m', label: '12 months' },
]

export function ForecastsPage() {
  const [horizon, setHorizon] = useState<ForecastHorizon>('30d')
  const [currency, setCurrency] = useState('')
  const [forecast, setForecast] = useState<CashFlowForecast | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    getCashFlowForecast(horizon, currency || undefined)
      .then((result) => {
        if (active) {
          setForecast(result)
        }
      })
      .catch((requestError: unknown) => {
        if (active) {
          setError(
            requestError instanceof Error
              ? requestError.message
              : 'Unable to load your cash-flow forecast.',
          )
        }
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [currency, horizon])

  const retry = () => {
    setForecast(null)
    setError(null)
    setLoading(true)
    void getCashFlowForecast(horizon, currency || undefined)
      .then(setForecast)
      .catch((requestError: unknown) => {
        setError(
          requestError instanceof Error
            ? requestError.message
            : 'Unable to load your cash-flow forecast.',
        )
      })
      .finally(() => setLoading(false))
  }

  const changeHorizon = (value: ForecastHorizon) => {
    setForecast(null)
    setError(null)
    setLoading(true)
    setHorizon(value)
  }

  const changeCurrency = (value: string) => {
    setForecast(null)
    setError(null)
    setLoading(true)
    setCurrency(value)
  }

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Plan with a clearer view"
        title="Forecasts"
        description="A statistical baseline from your recorded transactions, never sample or generated history."
      >
        <div className="grid grid-cols-2 gap-2 sm:flex sm:items-end">
          <label className="text-[11px] font-medium text-slate-500">
            Forecast horizon
            <select
              value={horizon}
              onChange={(event) => changeHorizon(event.target.value as ForecastHorizon)}
              className="mt-1 block w-full rounded-lg border border-[#e1e6e0] bg-white px-2.5 py-2 text-xs text-[#2d3e35] outline-none focus:border-[#9dbfac] focus:ring-2 focus:ring-[#e5f0e9] sm:min-w-36"
            >
              {HORIZONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </label>
          <label className="text-[11px] font-medium text-slate-500">
            Currency
            <select
              value={currency || forecast?.currency || ''}
              onChange={(event) => changeCurrency(event.target.value)}
              disabled={!forecast?.available_currencies.length}
              className="mt-1 block w-full rounded-lg border border-[#e1e6e0] bg-white px-2.5 py-2 text-xs text-[#2d3e35] outline-none focus:border-[#9dbfac] focus:ring-2 focus:ring-[#e5f0e9] disabled:bg-[#f7f8f6] sm:min-w-24"
            >
              {(forecast?.available_currencies.length
                ? forecast.available_currencies
                : ['INR']
              ).map((code) => (
                <option key={code} value={code}>
                  {code}
                </option>
              ))}
            </select>
          </label>
        </div>
      </PageHeader>

      {loading && !forecast ? (
        <div className="rounded-2xl border border-[#e7e9e4] bg-white">
          <LoadingState label="Loading your cash-flow forecast" rows={5} />
        </div>
      ) : error || !forecast ? (
        <div className="rounded-2xl border border-[#e7e9e4] bg-white">
          <EmptyState
            title="Your forecast could not be loaded"
            description={error ?? 'The API did not return a forecast.'}
            actionLabel="Retry"
            onAction={retry}
          />
        </div>
      ) : (
        <>
          {forecast.data_sufficiency_warning && (
            <div
              role="status"
              className="flex items-start gap-3 rounded-xl border border-[#f1dfbd] bg-[#fffaf0] px-4 py-3.5 text-[#785c2f]"
            >
              <CircleAlert size={17} className="mt-0.5 shrink-0" aria-hidden="true" />
              <div>
                <p className="text-xs font-semibold">Limited transaction history</p>
                <p className="mt-1 text-xs leading-5">
                  {forecast.data_sufficiency_warning}
                </p>
              </div>
            </div>
          )}

          <section aria-label="Forecast summary" className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <ForecastMetric
              title="Expected income"
              value={forecast.expected_income}
              currency={forecast.currency}
              note={HORIZONS.find((item) => item.value === horizon)?.label ?? ''}
              icon={TrendingUp}
              tone="positive"
            />
            <ForecastMetric
              title="Expected expenses"
              value={forecast.expected_expenses}
              currency={forecast.currency}
              note={HORIZONS.find((item) => item.value === horizon)?.label ?? ''}
              icon={TrendingDown}
              tone="negative"
            />
            <ForecastMetric
              title="Expected net cash flow"
              value={forecast.expected_net_cash_flow}
              currency={forecast.currency}
              note={`From ${formatCurrency(Number(forecast.current_balance), forecast.currency)} current balance`}
              icon={Activity}
              tone={Number(forecast.expected_net_cash_flow) >= 0 ? 'positive' : 'negative'}
            />
            <ForecastMetric
              title="Projected ending balance"
              value={forecast.projected_ending_balance}
              currency={forecast.currency}
              note="Current balance plus forecast net cash flow"
              icon={Wallet}
              tone="neutral"
            />
          </section>

          <ChartCard
            title="Historical vs forecast net cash flow"
            description={
              forecast.granularity === 'day'
                ? 'Daily recorded activity and the next 30 days of baseline estimates'
                : `Monthly recorded activity and the next ${HORIZONS.find((item) => item.value === horizon)?.label.toLowerCase()}`
            }
            action={
              <div className="flex items-center gap-1.5 rounded-lg bg-[#f4f6f3] px-2.5 py-1.5 text-[10px] font-semibold text-[#65736b]">
                <CalendarDays size={13} aria-hidden="true" />
                {forecast.granularity === 'day' ? 'Daily' : 'Monthly'}
              </div>
            }
            bodyClassName="px-2 sm:px-4"
          >
            <ForecastChart
              historical={forecast.historical}
              forecast={forecast.forecast}
              currency={forecast.currency}
            />
            {forecast.historical.length === 0 && (
              <p className="mt-2 text-center text-[11px] text-slate-500">
                No transaction history is available yet. Forecast values use a zero baseline.
              </p>
            )}
          </ChartCard>

          <section className="grid gap-3 lg:grid-cols-2">
            <ChartCard title="How this forecast is calculated">
              <p className="text-xs font-semibold text-[#2d3e35]">
                {forecast.method_label}
              </p>
              <p className="mt-2 text-xs leading-5 text-slate-500">
                {forecast.explanation}
              </p>
              <p className="mt-3 text-[11px] leading-5 text-slate-500">
                Based on {forecast.transaction_count.toLocaleString('en-IN')} recorded
                transactions across {forecast.history_days} days of history. Forecasts
                are estimates, not financial advice or guaranteed outcomes.
              </p>
            </ChartCard>
            <ChartCard title="Forecast basis">
              <div className="grid grid-cols-2 gap-3">
                <BasisValue
                  label="Current balance"
                  value={formatCurrency(Number(forecast.current_balance), forecast.currency)}
                />
                <BasisValue
                  label="Projected ending balance"
                  value={formatCurrency(
                    Number(forecast.projected_ending_balance),
                    forecast.currency,
                  )}
                />
                <BasisValue label="Data sufficiency" value={forecast.data_sufficiency === 'adequate' ? 'Adequate' : 'Limited'} />
                <BasisValue label="Forecast method" value={forecast.method_label} />
              </div>
            </ChartCard>
          </section>
        </>
      )}
    </div>
  )
}

function ForecastMetric({
  title,
  value,
  currency,
  note,
  icon: Icon,
  tone,
}: {
  title: string
  value: string
  currency: string
  note: string
  icon: typeof TrendingUp
  tone: 'positive' | 'negative' | 'neutral'
}) {
  const colors = {
    positive: 'text-[#16845b] bg-[#edf6f0]',
    negative: 'text-[#c76659] bg-[#fff1ee]',
    neutral: 'text-[#66756e] bg-[#f0f3f0]',
  }
  return (
    <article className="min-w-0 rounded-2xl border border-[#e7e9e4] bg-white p-4 shadow-[0_1px_2px_rgba(27,39,35,0.03)] sm:p-5">
      <div className="flex items-center justify-between gap-2">
        <p className="text-[11px] font-medium text-slate-500">{title}</p>
        <span className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-xl ${colors[tone]}`}>
          <Icon size={16} strokeWidth={1.8} aria-hidden="true" />
        </span>
      </div>
      <p className="mt-3 truncate text-xl font-semibold tracking-[-0.03em] text-[#24352f] sm:text-[22px]">
        {formatCurrency(Number(value), currency)}
      </p>
      <p className="mt-1 truncate text-[10px] text-slate-500">{note}</p>
    </article>
  )
}

function BasisValue({ label, value }: { label: string; value: string }) {
  return (
    <div className="min-w-0 rounded-xl bg-[#f7f8f6] px-3 py-2.5">
      <p className="text-[10px] text-slate-500">{label}</p>
      <p className="mt-1 truncate text-xs font-semibold text-[#2d3e35]">{value}</p>
    </div>
  )
}
