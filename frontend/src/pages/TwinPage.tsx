import { lazy, Suspense, useEffect, useState } from 'react'
import type { FormEvent, ReactNode } from 'react'
import { AlertTriangle, CalendarClock, Check, Clock, FlaskConical, Sparkles, Table2, X } from 'lucide-react'
import { ChartCard } from '../components/ChartCard'
import { EmptyState } from '../components/EmptyState'
import { LoadingState } from '../components/LoadingState'
import {
  askAfford,
  getTwinBacktest,
  getTwinSimulation,
  type AffordAnswer,
  type TwinBacktest,
  type TwinSimulation,
} from '../lib/finance'
import { formatCurrency } from '../lib/format'
import type { PageId } from '../types'
import { PageHeader } from './PageHeader'

const FanChart = lazy(() => import('../components/twin/TwinCharts').then((module) => ({ default: module.FanChart })))
const ShortfallChart = lazy(() => import('../components/twin/TwinCharts').then((module) => ({ default: module.ShortfallChart })))
const BeforeAfterChart = lazy(() => import('../components/twin/TwinCharts').then((module) => ({ default: module.BeforeAfterChart })))

const HORIZONS = [3, 6, 12] as const

function percent(probability: number | null): string {
  if (probability === null) return '—'
  if (probability > 0 && probability < 0.01) return 'under 1%'
  return `${Math.round(probability * 100)}%`
}

function niceDate(value: string | null, withYear = true): string {
  if (!value) return '—'
  const [year, month, day] = value.split('-').map(Number)
  return new Date(year, month - 1, day).toLocaleDateString('en-IN', {
    day: 'numeric',
    month: 'short',
    ...(withYear ? { year: 'numeric' } : {}),
  })
}

function money(value: string | number, currency: string): string {
  return formatCurrency(Number(value), currency)
}

function todayValue(): string {
  const now = new Date()
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`
}

function ChartFallback() {
  return <div className="h-[240px] animate-pulse rounded-xl bg-[#f4f6f3]" aria-label="Loading chart" />
}

export function TwinPage({ onNavigate }: { onNavigate: (page: PageId) => void }) {
  const [months, setMonths] = useState<number>(12)
  const [currency, setCurrency] = useState<string | undefined>(undefined)
  const [simulation, setSimulation] = useState<TwinSimulation | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [showTable, setShowTable] = useState(false)
  const [reload, setReload] = useState(0)

  useEffect(() => {
    let active = true
    getTwinSimulation(months, currency)
      .then((data) => {
        if (active) {
          setSimulation(data)
          setError(null)
        }
      })
      .catch((requestError: unknown) => {
        if (active) setError(requestError instanceof Error ? requestError.message : 'Unable to run the simulation.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [months, currency, reload])

  function change(update: () => void) {
    setLoading(true)
    update()
  }

  const header = (
    <PageHeader
      eyebrow="WealthIQ Twin"
      title="Your financial twin"
      description="1,000 possible futures of your balance, simulated from your own transactions, bills and goals. A range, not a promise."
    >
      {simulation && simulation.daily.length > 0 && (
        <div className="flex flex-wrap items-center gap-2">
          {simulation.available_currencies.length > 1 && (
            <select
              aria-label="Currency"
              value={simulation.currency}
              onChange={(event) => change(() => setCurrency(event.target.value))}
              className="rounded-lg border border-[#e2e7e1] bg-white px-2.5 py-1.5 text-xs text-[#33443b]"
            >
              {simulation.available_currencies.map((code) => (
                <option key={code} value={code}>{code}</option>
              ))}
            </select>
          )}
          <div role="group" aria-label="Horizon" className="inline-flex rounded-xl border border-[#e2e7e1] bg-white p-1 text-xs">
            {HORIZONS.map((option) => (
              <button
                key={option}
                type="button"
                aria-pressed={months === option}
                onClick={() => change(() => setMonths(option))}
                className={`rounded-lg px-3 py-1.5 font-semibold ${months === option ? 'bg-[#eaf4ed] text-[#16734f]' : 'text-slate-500 hover:text-[#33443b]'}`}
              >
                {option} months
              </button>
            ))}
          </div>
        </div>
      )}
    </PageHeader>
  )

  if (loading && !simulation) {
    return (
      <div>
        {header}
        <section className="rounded-2xl border border-[#e7e9e4] bg-white p-3">
          <LoadingState label="Simulating 1,000 futures" rows={6} />
        </section>
      </div>
    )
  }

  if (error && !simulation) {
    return (
      <div>
        {header}
        <section className="rounded-2xl border border-[#e7e9e4] bg-white p-5">
          <EmptyState
            icon={AlertTriangle}
            title="The simulation could not be loaded"
            description={error}
            actionLabel="Try again"
            onAction={() => change(() => setReload((count) => count + 1))}
          />
        </section>
      </div>
    )
  }

  if (!simulation) return null
  const ready = simulation.daily.length > 0
  const { currency: code } = simulation

  return (
    <div className="space-y-5">
      {header}
      {error && <p role="alert" className="rounded-xl border border-[#f1d4cd] bg-[#fff7f4] px-4 py-3 text-xs text-[#a64c40]">{error}</p>}

      {!ready ? (
        <section className="rounded-2xl border border-[#e7e9e4] bg-white p-5">
          <EmptyState
            icon={Sparkles}
            title="Your twin needs more history"
            description={simulation.data.message ?? 'Record a few weeks of transactions first.'}
            actionLabel="Go to Transactions"
            onAction={() => onNavigate('transactions')}
          />
        </section>
      ) : (
        <>
          <section
            aria-live="polite"
            className={`rounded-2xl border p-5 ${
              (simulation.shortfall_probability ?? 0) >= 0.1
                ? 'border-[#f1d8d2] bg-[#fff8f6]'
                : 'border-[#d9e8de] bg-[#f6fbf7]'
            } ${loading ? 'opacity-60' : ''}`}
          >
            <div className="flex items-start gap-3">
              <span className={`mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-white ${(simulation.shortfall_probability ?? 0) >= 0.1 ? 'text-[#b4544a]' : 'text-[#16845b]'}`}>
                {(simulation.shortfall_probability ?? 0) >= 0.1 ? <AlertTriangle size={16} aria-hidden="true" /> : <Check size={16} aria-hidden="true" />}
              </span>
              <div>
                <p className="text-[15px] font-semibold leading-6 text-[#20332b]">{simulation.summary}</p>
                {simulation.data.message && (
                  <p className="mt-1 text-[11px] leading-5 text-[#8a6a33]">{simulation.data.message}</p>
                )}
              </div>
            </div>
          </section>

          <section aria-label="Twin summary" className="grid grid-cols-2 gap-3 xl:grid-cols-4">
            <Tile label="Balance today" value={money(simulation.starting_balance, code)} />
            <Tile label={`Chance of going below zero · ${months} months`} value={percent(simulation.shortfall_probability)} />
            <Tile label="Risk passes 10% on" value={simulation.earliest_risk_date ? niceDate(simulation.earliest_risk_date) : 'Not in this period'} />
            <Tile
              label={`Median balance · ${simulation.monthly[simulation.monthly.length - 1]?.label ?? ''}`}
              value={simulation.monthly.length ? money(simulation.monthly[simulation.monthly.length - 1].end_balance.median, code) : '—'}
            />
          </section>

          <ChartCard
            title="Balance over time"
            description="The line is the median future; the shaded band holds 8 out of 10 simulated futures (10th to 90th percentile)."
            action={
              <button
                type="button"
                onClick={() => setShowTable((value) => !value)}
                aria-pressed={showTable}
                className="inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-lg border border-[#e8ebe6] bg-[#fafbf9] px-2.5 py-1.5 text-[10px] font-medium text-slate-500 hover:text-[#33443b]"
              >
                <Table2 size={12} aria-hidden="true" /> {showTable ? 'Show chart' : 'Show table'}
              </button>
            }
          >
            {showTable ? (
              <MonthlyTable simulation={simulation} />
            ) : (
              <Suspense fallback={<ChartFallback />}>
                <FanChart simulation={simulation} />
              </Suspense>
            )}
          </ChartCard>

          <div className="grid gap-5 xl:grid-cols-3">
            <ChartCard
              title="Chance of going below zero, by month"
              description="Share of simulated futures in which the balance dips below zero at any point that month."
              className="xl:col-span-2"
            >
              <Suspense fallback={<ChartFallback />}>
                <ShortfallChart simulation={simulation} />
              </Suspense>
              {simulation.monthly.every((month) => month.shortfall_probability === 0) && (
                <p className="mt-2 text-[11px] text-slate-500">No simulated future goes below zero in any month, so there are no bars.</p>
              )}
            </ChartCard>
            <ChartCard title="What moves your balance most" description="The biggest sources of risk and uncertainty.">
              {simulation.drivers.length === 0 ? (
                <p className="text-xs text-slate-400">Nothing stands out.</p>
              ) : (
                <ul className="space-y-3">
                  {simulation.drivers.map((driver) => (
                    <li key={driver.label}>
                      <p className="text-xs font-semibold text-[#2c3b34]">{driver.label}</p>
                      <p className="mt-0.5 text-[11px] leading-5 text-slate-500">{driver.detail}</p>
                    </li>
                  ))}
                </ul>
              )}
            </ChartCard>
          </div>

          <AffordPanel currency={code} disabled={!ready} />

          <div className="grid gap-5 xl:grid-cols-2">
            <ChartCard title="Coming up" description="Fixed payments in the next 90 days that every simulated future includes.">
              {simulation.upcoming_fixed_events.length === 0 ? (
                <p className="text-xs text-slate-400">No tracked bills, regular payments or goal contributions in the next 90 days.</p>
              ) : (
                <ul className="divide-y divide-[#f0f2ee]">
                  {simulation.upcoming_fixed_events.map((event) => (
                    <li key={`${event.date}-${event.label}`} className="flex items-center justify-between gap-3 py-2 text-xs">
                      <span className="min-w-0 truncate text-[#2c3b34]">
                        {event.label}
                        <span className="ml-1.5 text-[10px] text-slate-400">{event.kind === 'goal' ? 'goal saving' : 'payment'} · {niceDate(event.date, false)}</span>
                      </span>
                      <span className="shrink-0 font-semibold tabular-nums text-[#c76559]">−{money(event.amount, code)}</span>
                    </li>
                  ))}
                </ul>
              )}
            </ChartCard>
            <AssumptionsCard simulation={simulation} />
          </div>

          <BacktestPanel currency={code} />
        </>
      )}
    </div>
  )
}

function Tile({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-2xl border border-[#e7e9e4] bg-white p-4">
      <p className="text-[11px] font-medium leading-4 text-slate-500">{label}</p>
      <p className="mt-1.5 break-words text-[20px] font-semibold tracking-[-0.03em] text-[#172a25] sm:text-[22px]">{value}</p>
    </div>
  )
}

function MonthlyTable({ simulation }: { simulation: TwinSimulation }) {
  const code = simulation.currency
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[640px] text-left text-[11px]">
        <caption className="sr-only">Simulated balance by month</caption>
        <thead>
          <tr className="border-b border-[#edf0eb] text-[10px] uppercase tracking-[0.08em] text-slate-400">
            <th className="py-2 font-medium">Month</th>
            <th className="py-2 text-right font-medium">Low (10th)</th>
            <th className="py-2 text-right font-medium">Median</th>
            <th className="py-2 text-right font-medium">High (90th)</th>
            <th className="py-2 text-right font-medium">Below zero</th>
            <th className="py-2 text-right font-medium">Income (median)</th>
            <th className="py-2 text-right font-medium">Spending (median)</th>
            <th className="py-2 text-right font-medium">Fixed payments</th>
          </tr>
        </thead>
        <tbody>
          {simulation.monthly.map((month) => (
            <tr key={month.month} className="border-b border-[#f3f5f2] tabular-nums last:border-0">
              <td className="py-2 text-[#2c3b34]">{month.label}</td>
              <td className="py-2 text-right text-slate-500">{money(month.end_balance.low, code)}</td>
              <td className="py-2 text-right font-semibold text-[#2c3b34]">{money(month.end_balance.median, code)}</td>
              <td className="py-2 text-right text-slate-500">{money(month.end_balance.high, code)}</td>
              <td className="py-2 text-right text-slate-500">{percent(month.shortfall_probability)}</td>
              <td className="py-2 text-right text-slate-500">{money(month.median_income, code)}</td>
              <td className="py-2 text-right text-slate-500">{money(month.median_spending, code)}</td>
              <td className="py-2 text-right text-slate-500">{money(month.fixed_outflows, code)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-2 text-[10px] text-slate-400">Balances are at the end of each month. The first month is the rest of the current month.</p>
    </div>
  )
}

function AssumptionsCard({ simulation }: { simulation: TwinSimulation }) {
  const assumptions = simulation.assumptions
  if (!assumptions) return null
  const code = simulation.currency
  return (
    <ChartCard title="What the twin assumed" description={`${assumptions.paths.toLocaleString('en-IN')} simulated futures from ${simulation.data.history_days} days of history.`}>
      <ul className="space-y-1.5 text-[11px] leading-5 text-slate-600">
        {assumptions.regular_income.map((stream) => (
          <li key={`in-${stream.name}`}>
            Regular income: <strong className="font-semibold text-[#2c3b34]">{stream.name}</strong>, about {money(stream.typical_amount, code)} around day {stream.day_of_month}.
          </li>
        ))}
        {assumptions.regular_payments.map((stream) => (
          <li key={`out-${stream.name}`}>
            Regular payment: <strong className="font-semibold text-[#2c3b34]">{stream.name}</strong>, about {money(stream.typical_amount, code)} around day {stream.day_of_month}.
          </li>
        ))}
        {assumptions.regular_income.length === 0 && <li>No regular income found; all income is treated as irregular.</li>}
        <li>{assumptions.recurring_bills} tracked recurring bill{assumptions.recurring_bills === 1 ? '' : 's'}; goal saving of {money(assumptions.goal_contributions_per_month, code)} a month.</li>
      </ul>
      <details className="mt-3 text-[11px] text-slate-500">
        <summary className="cursor-pointer font-semibold text-[#477258]">How the simulation works</summary>
        <ul className="mt-2 list-disc space-y-1 pl-4 leading-5">
          {assumptions.notes.map((note) => (
            <li key={note}>{note}</li>
          ))}
        </ul>
      </details>
    </ChartCard>
  )
}

const verdictStyle = {
  yes: { label: 'Yes', icon: Check, box: 'border-[#cfe5d6] bg-[#f3faf5]', badge: 'bg-[#16734f] text-white' },
  wait: { label: 'Wait', icon: Clock, box: 'border-[#f0dfc0] bg-[#fdf8ee]', badge: 'bg-[#8a5a12] text-white' },
  no: { label: 'No', icon: X, box: 'border-[#f1d4cd] bg-[#fff7f4]', badge: 'bg-[#a64c40] text-white' },
  unknown: { label: 'Not sure yet', icon: AlertTriangle, box: 'border-[#e7e9e4] bg-[#fafbf9]', badge: 'bg-slate-500 text-white' },
} as const

function AffordPanel({ currency, disabled }: { currency: string; disabled: boolean }) {
  const [item, setItem] = useState('')
  const [amount, setAmount] = useState('')
  const [date, setDate] = useState('')
  const [answer, setAnswer] = useState<AffordAnswer | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      setAnswer(await askAfford({ item_name: item, amount, date: date || null, currency }))
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Unable to answer right now.')
    } finally {
      setBusy(false)
    }
  }

  const style = answer ? verdictStyle[answer.verdict] : null
  const Icon = style?.icon

  return (
    <ChartCard
      title="Can I afford this?"
      description={`Checks the purchase against the same simulated futures. The answer is yes when the chance of going below zero in the next 90 days stays at 5% or less.`}
    >
      <form onSubmit={(event) => void submit(event)} className="grid gap-3 sm:grid-cols-[minmax(0,2fr)_minmax(0,1fr)_minmax(0,1fr)_auto] sm:items-end">
        <Field label="What is it?">
          <input required maxLength={80} value={item} onChange={(event) => setItem(event.target.value)} placeholder="New laptop" className="w-full rounded-lg border border-[#dfe5de] bg-white px-3 py-2 text-xs" />
        </Field>
        <Field label={`Price (${currency})`}>
          <input required inputMode="decimal" pattern="^\d+(\.\d{1,2})?$" value={amount} onChange={(event) => setAmount(event.target.value)} placeholder="60000" className="w-full rounded-lg border border-[#dfe5de] bg-white px-3 py-2 text-xs tabular-nums" />
        </Field>
        <Field label="When (optional)">
          <input type="date" min={todayValue()} value={date} onChange={(event) => setDate(event.target.value)} className="w-full rounded-lg border border-[#dfe5de] bg-white px-3 py-2 text-xs" />
        </Field>
        <button type="submit" disabled={busy || disabled} className="rounded-lg bg-[#16734f] px-4 py-2 text-xs font-semibold text-white hover:bg-[#105d3f] disabled:opacity-50">
          {busy ? 'Checking…' : 'Check'}
        </button>
      </form>
      {error && <p role="alert" className="mt-3 text-xs text-[#a64c40]">{error}</p>}

      {answer && style && Icon && (
        <div aria-live="polite" className="mt-5 space-y-5">
          <div className={`rounded-xl border p-4 ${style.box}`}>
            <div className="flex flex-wrap items-center gap-2">
              <span className={`inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[11px] font-bold ${style.badge}`}>
                <Icon size={12} aria-hidden="true" /> {style.label}
              </span>
              <p className="text-sm font-semibold text-[#20332b]">{answer.headline}</p>
            </div>
            <ul className="mt-3 space-y-1 text-[11px] leading-5 text-slate-600">
              {answer.explanation.map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ul>
            {answer.verdict !== 'unknown' && (
              <dl className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-3">
                <Stat label="Chance of going below zero if bought" value={percent(answer.shortfall_probability)} />
                <Stat label="Without it" value={percent(answer.shortfall_probability_without)} />
                <Stat
                  label="Earliest safe date"
                  value={answer.earliest_safe_date ? niceDate(answer.earliest_safe_date) : 'None in the next 12 months'}
                  icon={<CalendarClock size={12} aria-hidden="true" />}
                />
              </dl>
            )}
          </div>

          {answer.verdict !== 'unknown' && (
            <div className="grid gap-5 xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
              <div>
                <h3 className="text-xs font-semibold text-[#253830]">Median balance, with and without it</h3>
                <Suspense fallback={<ChartFallback />}>
                  <BeforeAfterChart answer={answer} />
                </Suspense>
              </div>
              <div className="space-y-5">
                <div>
                  <h3 className="text-xs font-semibold text-[#253830]">Pay in installments</h3>
                  <p className="mt-0.5 text-[10px] text-slate-400">Equal monthly payments, before any interest or fees.</p>
                  <table className="mt-2 w-full text-left text-[11px]">
                    <thead>
                      <tr className="border-b border-[#edf0eb] text-[10px] uppercase tracking-[0.08em] text-slate-400">
                        <th className="py-1.5 font-medium">Plan</th>
                        <th className="py-1.5 text-right font-medium">Per month</th>
                        <th className="py-1.5 text-right font-medium">Below-zero chance</th>
                      </tr>
                    </thead>
                    <tbody>
                      {answer.installments.map((option) => (
                        <tr key={option.months} className="border-b border-[#f3f5f2] tabular-nums last:border-0">
                          <td className="py-1.5 text-[#2c3b34]">{option.months} months</td>
                          <td className="py-1.5 text-right text-slate-600">{money(option.monthly_amount, answer.currency)}</td>
                          <td className="py-1.5 text-right">
                            <span className={option.within_risk_limit ? 'text-[#16734f]' : 'text-[#a64c40]'}>
                              {option.within_risk_limit ? <Check size={11} className="mr-1 inline" aria-label="within the limit" /> : <X size={11} className="mr-1 inline" aria-label="over the limit" />}
                              {percent(option.shortfall_probability)}
                            </span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                {(answer.goal_effects.length > 0 || answer.goal_note) && (
                  <div>
                    <h3 className="text-xs font-semibold text-[#253830]">Effect on your goals</h3>
                    {answer.goal_note && <p className="mt-0.5 text-[10px] leading-4 text-slate-500">{answer.goal_note}</p>}
                    <ul className="mt-2 space-y-1.5 text-[11px]">
                      {answer.goal_effects.map((goal) => (
                        <li key={goal.goal_id} className="flex flex-wrap items-center justify-between gap-2">
                          <span className="text-[#2c3b34]">{goal.name}</span>
                          <span className="tabular-nums text-slate-500">
                            {goal.date_before ? niceDate(goal.date_before) : 'No date'} → <strong className="font-semibold text-[#2c3b34]">{goal.date_after ? niceDate(goal.date_after) : 'No date'}</strong>
                          </span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      )}
    </ChartCard>
  )
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="block text-[11px] font-medium text-slate-500">
      <span className="mb-1 block">{label}</span>
      {children}
    </label>
  )
}

function Stat({ label, value, icon }: { label: string; value: string; icon?: ReactNode }) {
  return (
    <div>
      <dt className="text-[10px] leading-4 text-slate-500">{label}</dt>
      <dd className="mt-0.5 flex items-center gap-1 text-sm font-semibold text-[#20332b]">{icon}{value}</dd>
    </div>
  )
}

function BacktestPanel({ currency }: { currency: string }) {
  const [result, setResult] = useState<TwinBacktest | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function run() {
    setBusy(true)
    setError(null)
    try {
      setResult(await getTwinBacktest(currency))
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'The backtest could not run.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <ChartCard
      title="How accurate are the forecasts?"
      description="Each method predicts past 30-day windows using only the history before them, and is scored against what actually happened."
      action={
        <button type="button" onClick={() => void run()} disabled={busy} className="inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-lg border border-[#cfe2d5] bg-white px-3 py-1.5 text-[11px] font-semibold text-[#16734f] hover:bg-[#eef6f0] disabled:opacity-50">
          <FlaskConical size={12} aria-hidden="true" /> {busy ? 'Testing… (a few seconds)' : result ? 'Run again' : 'Run backtest'}
        </button>
      }
    >
      {error && <p role="alert" className="text-xs text-[#a64c40]">{error}</p>}
      {!result ? (
        <p className="text-[11px] text-slate-400">Not run yet. It compares the current baseline, a day-of-month seasonal method and Prophet on your own data.</p>
      ) : (
        <>
          <p className={`text-[11px] leading-5 ${result.enough_data && !result.data.is_mostly_demo_data ? 'text-slate-600' : 'text-[#8a6a33]'}`}>{result.message}</p>
          <div className="mt-3 overflow-x-auto">
            <table className="w-full min-w-[560px] text-left text-[11px]">
              <thead>
                <tr className="border-b border-[#edf0eb] text-[10px] uppercase tracking-[0.08em] text-slate-400">
                  <th className="py-2 font-medium">Method</th>
                  <th className="py-2 text-right font-medium">30-day net error</th>
                  <th className="py-2 text-right font-medium">Balance path error</th>
                  <th className="py-2 text-right font-medium">Error vs monthly spending</th>
                  <th className="py-2 text-right font-medium">Windows</th>
                </tr>
              </thead>
              <tbody>
                {result.methods.map((method) => (
                  <tr key={method.key} className="border-b border-[#f3f5f2] align-top tabular-nums last:border-0">
                    <td className="py-2 pr-3">
                      <p className="font-semibold text-[#2c3b34]">
                        {method.label}
                        {result.best_method === method.key && <span className="ml-1.5 rounded-full bg-[#eaf4ed] px-2 py-0.5 text-[9px] font-semibold text-[#16734f]">lowest error</span>}
                      </p>
                      <p className="mt-0.5 max-w-xs text-[10px] leading-4 text-slate-400">{method.available ? method.description : method.unavailable_reason}</p>
                    </td>
                    <td className="py-2 text-right text-slate-600">{method.net_30d_mae !== null ? money(method.net_30d_mae, result.currency) : '—'}</td>
                    <td className="py-2 text-right text-slate-600">{method.balance_path_mae !== null ? money(method.balance_path_mae, result.currency) : '—'}</td>
                    <td className="py-2 text-right text-slate-600">{method.scaled_net_error !== null ? `${Math.round(method.scaled_net_error * 100)}%` : '—'}</td>
                    <td className="py-2 text-right text-slate-500">{method.windows}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="mt-2 text-[10px] text-slate-400">Lower is better. A method is marked only when it is more than 10% better than the next.</p>
        </>
      )}
    </ChartCard>
  )
}
