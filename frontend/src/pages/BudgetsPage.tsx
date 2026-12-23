import { useCallback, useEffect, useMemo, useState } from 'react'
import type { FormEvent } from 'react'
import { AlertTriangle, CheckCircle2, Pencil, Plus, Trash2, Wallet } from 'lucide-react'
import { EmptyState } from '../components/EmptyState'
import { SuggestedLimits } from '../components/planning/SuggestedLimits'
import { FormDialog } from '../components/FormDialog'
import { LoadingState } from '../components/LoadingState'
import {
  createBudget,
  deleteBudget,
  getAccounts,
  getBudgets,
  getCategories,
  updateBudget,
  type BudgetPayload,
  type FinanceAccount,
  type FinanceBudget,
  type FinanceCategory,
} from '../lib/finance'
import { formatCurrency } from '../lib/format'
import { PageHeader } from './PageHeader'

const blankDraft: BudgetPayload = { category_id: '', amount: '', currency: 'INR' }

function fetchBudgetPage(currency: string) {
  return Promise.all([
    getBudgets(currency || undefined),
    getCategories('expense'),
    getAccounts(),
  ])
}

export function BudgetsPage() {
  const [budgets, setBudgets] = useState<FinanceBudget[]>([])
  const [categories, setCategories] = useState<FinanceCategory[]>([])
  const [accounts, setAccounts] = useState<FinanceAccount[]>([])
  const [currency, setCurrency] = useState('')
  const [draft, setDraft] = useState<BudgetPayload>(blankDraft)
  const [editing, setEditing] = useState<FinanceBudget | null>(null)
  const [formOpen, setFormOpen] = useState(false)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [success, setSuccess] = useState<string | null>(null)
  const [suggestionVersion, setSuggestionVersion] = useState(0)

  const currencies = useMemo(
    () => [...new Set(accounts.map((account) => account.currency))].sort(),
    [accounts],
  )

  const refresh = useCallback(async () => {
    setSuggestionVersion((value) => value + 1)
    try {
      const [nextBudgets, nextCategories, nextAccounts] = await fetchBudgetPage(currency)
      setError(null)
      setBudgets(nextBudgets)
      setCategories(nextCategories.filter((category) => category.category_type !== 'income'))
      setAccounts(nextAccounts)
      if (!currency) {
        const preferred = nextAccounts.some((account) => account.currency === 'INR')
          ? 'INR'
          : nextAccounts[0]?.currency ?? 'INR'
        setCurrency(preferred)
      }
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Unable to load budgets.')
    } finally {
      setLoading(false)
    }
  }, [currency])

  useEffect(() => {
    let active = true
    fetchBudgetPage(currency)
      .then(([nextBudgets, nextCategories, nextAccounts]) => {
        if (!active) return
        setError(null)
        setBudgets(nextBudgets)
        setCategories(nextCategories.filter((category) => category.category_type !== 'income'))
        setAccounts(nextAccounts)
        if (!currency) {
          setCurrency(
            nextAccounts.some((account) => account.currency === 'INR')
              ? 'INR'
              : nextAccounts[0]?.currency ?? 'INR',
          )
        }
      })
      .catch((requestError: unknown) => {
        if (active) {
          setError(requestError instanceof Error ? requestError.message : 'Unable to load budgets.')
        }
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [currency])

  const selectedBudgets = budgets.filter((budget) => budget.currency === currency)
  const planned = selectedBudgets.reduce((sum, budget) => sum + Number(budget.amount), 0)
  const spent = selectedBudgets.reduce((sum, budget) => sum + Number(budget.spent), 0)
  const remaining = planned - spent
  const warnings = selectedBudgets.filter((budget) => budget.warning_level !== 'normal')

  function openCreate() {
    setEditing(null)
    setDraft({
      ...blankDraft,
      currency,
      category_id: categories.find(
        (category) => !selectedBudgets.some((budget) => budget.category_id === category.id),
      )?.id ?? '',
    })
    setFormOpen(true)
    setError(null)
  }

  function openEdit(budget: FinanceBudget) {
    setEditing(budget)
    setDraft({
      category_id: budget.category_id,
      amount: budget.amount,
      currency: budget.currency,
    })
    setFormOpen(true)
    setError(null)
  }

  async function saveBudget(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    setSuccess(null)
    try {
      if (editing) {
        await updateBudget(editing.id, {
          category_id: draft.category_id,
          amount: Number(draft.amount).toFixed(2),
        })
      } else {
        await createBudget({ ...draft, amount: Number(draft.amount).toFixed(2) })
      }
      setFormOpen(false)
      setSuccess(editing ? 'Budget updated.' : 'Monthly budget created.')
      await refresh()
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Unable to save this budget.')
    } finally {
      setBusy(false)
    }
  }

  async function removeBudget(budget: FinanceBudget) {
    if (!window.confirm(`Delete the ${budget.category_name} budget for this month?`)) return
    setBusy(true)
    setError(null)
    try {
      await deleteBudget(budget.id)
      setSuccess('Budget deleted.')
      await refresh()
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Unable to delete this budget.')
    } finally {
      setBusy(false)
    }
  }

  const availableCategories = categories.filter(
    (category) =>
      !selectedBudgets.some((budget) => budget.category_id === category.id) ||
      category.id === draft.category_id,
  )

  return (
    <div>
      <PageHeader
        eyebrow="Plan with intention"
        title="Budgets"
        description="Set a monthly limit by category and track actual spending against it."
      >
        <button
          type="button"
          onClick={openCreate}
          disabled={!categories.some((category) => !selectedBudgets.some((budget) => budget.category_id === category.id))}
          className="inline-flex items-center gap-2 rounded-xl bg-[#16845b] px-3.5 py-2.5 text-xs font-semibold text-white hover:bg-[#116e4b] disabled:opacity-50"
        >
          <Plus size={14} aria-hidden="true" /> Add budget
        </button>
      </PageHeader>

      {currencies.length > 1 && (
        <label className="mb-4 inline-flex items-center gap-2 text-xs text-slate-500">
          Currency
          <select
            value={currency}
            onChange={(event) => setCurrency(event.target.value)}
            className="rounded-lg border border-[#e7e9e4] bg-white px-2.5 py-2"
          >
            {currencies.map((item) => <option key={item}>{item}</option>)}
          </select>
        </label>
      )}

      {error && <p role="alert" className="mb-4 rounded-xl border border-[#f1d8d2] bg-[#fff7f5] px-4 py-3 text-xs text-[#a64e43]">{error}</p>}
      {success && <p role="status" className="mb-4 rounded-xl border border-[#dcebe1] bg-[#f2f8f4] px-4 py-3 text-xs text-[#28704e]">{success}</p>}

      {loading ? (
        <div className="rounded-2xl border border-[#e7e9e4] bg-white"><LoadingState label="Loading monthly budgets" rows={4} /></div>
      ) : (
        <>
          <section className="mb-5 grid grid-cols-1 gap-3 sm:grid-cols-3">
            <BudgetSummary label="Planned this month" value={formatCurrency(planned, currency)} icon={Wallet} />
            <BudgetSummary label="Spent so far" value={formatCurrency(spent, currency)} icon={CheckCircle2} tone="green" />
            <BudgetSummary
              label={warnings.length ? 'Categories to review' : 'Remaining'}
              value={warnings.length ? String(warnings.length) : formatCurrency(remaining, currency)}
              icon={warnings.length ? AlertTriangle : Wallet}
              tone={warnings.length ? 'coral' : 'default'}
            />
          </section>

          {currency && (
            <SuggestedLimits
              currency={currency}
              version={suggestionVersion}
              onApplied={(message) => {
                setSuccess(message)
                void refresh()
              }}
            />
          )}

          <section className="rounded-2xl border border-[#e7e9e4] bg-white p-5 sm:p-6">
            <div className="mb-4 flex items-center justify-between gap-3">
              <div>
                <h2 className="text-sm font-semibold text-[#293a32]">Monthly category limits</h2>
                <p className="mt-1 text-xs text-slate-500">Spending uses posted expenses in the current calendar month.</p>
              </div>
              <span className="rounded-full bg-[#f1f3ef] px-2.5 py-1 text-[10px] font-medium text-slate-500">{selectedBudgets.length} budgets</span>
            </div>
            {selectedBudgets.length === 0 ? (
              <EmptyState
                title="No budgets for this month"
                description="Create a category budget to see current-month spending and warnings."
                actionLabel="Create a budget"
                onAction={openCreate}
              />
            ) : (
              <div className="space-y-5">
                {selectedBudgets.map((budget) => {
                  const percentage = Number(budget.percentage_used)
                  const barColor = budget.warning_level === 'exceeded'
                    ? '#d96d61'
                    : budget.warning_level === 'approaching'
                      ? '#d99b59'
                      : '#16845b'
                  return (
                    <article key={budget.id} className="rounded-xl border border-[#edf0eb] p-4">
                      <div className="flex flex-wrap items-start justify-between gap-3">
                        <div>
                          <div className="flex items-center gap-2">
                            <h3 className="text-sm font-semibold text-[#293a32]">{budget.category_name}</h3>
                            {budget.warning_level !== 'normal' && (
                              <span className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${budget.warning_level === 'exceeded' ? 'bg-[#fff1ee] text-[#b65347]' : 'bg-[#fff7e9] text-[#a87330]'}`}>
                                {budget.warning_level === 'exceeded' ? 'Over budget' : 'Approaching limit'}
                              </span>
                            )}
                          </div>
                          <p className="mt-1 text-xs text-slate-500">
                            {formatCurrency(Number(budget.spent), currency)} spent of {formatCurrency(Number(budget.amount), currency)}
                            <span className="ml-2 rounded-full bg-[#f1f3ef] px-2 py-0.5 text-[10px] font-medium text-slate-500">
                              {budget.limit_source === 'suggested' ? 'Suggested limit' : 'Set by you'}
                            </span>
                          </p>
                          {budget.limit_reason && (
                            <p className="mt-1 max-w-2xl text-[10px] leading-4 text-slate-400">{budget.limit_reason}</p>
                          )}
                        </div>
                        <div className="flex gap-1">
                          <button type="button" aria-label={`Edit ${budget.category_name} budget`} onClick={() => openEdit(budget)} disabled={busy} className="rounded-lg p-2 text-slate-500 hover:bg-[#f4f6f3] disabled:opacity-50"><Pencil size={14} /></button>
                          <button type="button" aria-label={`Delete ${budget.category_name} budget`} onClick={() => void removeBudget(budget)} disabled={busy} className="rounded-lg p-2 text-[#b45a50] hover:bg-[#fff5f2] disabled:opacity-50"><Trash2 size={14} /></button>
                        </div>
                      </div>
                      <div className="mt-3 h-2 overflow-hidden rounded-full bg-[#edf0eb]" role="progressbar" aria-label={`${budget.category_name} budget`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.min(percentage, 100)}>
                        <div className="h-full rounded-full" style={{ width: `${Math.min(percentage, 100)}%`, backgroundColor: barColor }} />
                      </div>
                      <p className="mt-2 text-[10px] text-slate-400">
                        {percentage.toLocaleString('en-IN', { maximumFractionDigits: 1 })}% used · {formatCurrency(Number(budget.remaining), currency)} remaining
                      </p>
                    </article>
                  )
                })}
              </div>
            )}
          </section>
        </>
      )}

      {formOpen && (
        <FormDialog title={editing ? 'Edit monthly budget' : 'Create monthly budget'} onClose={() => setFormOpen(false)}>
          <form onSubmit={(event) => void saveBudget(event)} className="space-y-4">
            <label className="block text-xs font-medium text-[#52645a]">
              Category
              <select required value={draft.category_id} onChange={(event) => setDraft({ ...draft, category_id: event.target.value })} className="mt-1.5 w-full rounded-xl border border-[#e5e9e3] bg-white px-3 py-2.5 text-sm">
                <option value="">Choose an expense category</option>
                {availableCategories.map((category) => <option key={category.id} value={category.id}>{category.name}</option>)}
              </select>
            </label>
            <label className="block text-xs font-medium text-[#52645a]">
              Monthly amount
              <input required min="0.01" step="0.01" type="number" value={draft.amount} onChange={(event) => setDraft({ ...draft, amount: event.target.value })} className="mt-1.5 w-full rounded-xl border border-[#e5e9e3] px-3 py-2.5 text-sm" />
            </label>
            {!editing && (
              <label className="block text-xs font-medium text-[#52645a]">
                Currency
                <select value={draft.currency} onChange={(event) => setDraft({ ...draft, currency: event.target.value })} className="mt-1.5 w-full rounded-xl border border-[#e5e9e3] bg-white px-3 py-2.5 text-sm">
                  {[...new Set(['INR', ...accounts.map((account) => account.currency)])].map((item) => <option key={item}>{item}</option>)}
                </select>
              </label>
            )}
            {error && <p role="alert" className="text-xs text-[#a64e43]">{error}</p>}
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setFormOpen(false)} className="rounded-xl border border-[#e5e9e3] px-4 py-2.5 text-xs font-semibold text-slate-600">Cancel</button>
              <button type="submit" disabled={busy || !draft.category_id} className="rounded-xl bg-[#16845b] px-4 py-2.5 text-xs font-semibold text-white disabled:opacity-50">{busy ? 'Saving…' : editing ? 'Save changes' : 'Create budget'}</button>
            </div>
          </form>
        </FormDialog>
      )}
    </div>
  )
}

function BudgetSummary({
  label,
  value,
  icon: Icon,
  tone = 'default',
}: {
  label: string
  value: string
  icon: typeof Wallet
  tone?: 'default' | 'green' | 'coral'
}) {
  const toneClass = tone === 'green' ? 'text-[#16845b]' : tone === 'coral' ? 'text-[#ce6659]' : 'text-[#263830]'
  return (
    <div className="flex items-start justify-between gap-3 rounded-2xl border border-[#e7e9e4] bg-white p-4">
      <div>
        <p className="text-[11px] font-medium text-slate-500">{label}</p>
        <p className={`mt-2 text-lg font-semibold tracking-tight ${toneClass}`}>{value}</p>
      </div>
      <Icon size={17} className="mt-1 text-slate-400" aria-hidden="true" />
    </div>
  )
}
