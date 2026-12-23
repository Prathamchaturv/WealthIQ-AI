import { useCallback, useEffect, useMemo, useState } from 'react'
import type { FormEvent } from 'react'
import { ArrowUpRight, CircleCheck, Pencil, Plus, Target, Trash2 } from 'lucide-react'
import { EmptyState } from '../components/EmptyState'
import { SurplusCard } from '../components/planning/SurplusCard'
import { FormDialog } from '../components/FormDialog'
import { LoadingState } from '../components/LoadingState'
import {
  addSavingsContribution,
  createSavingsGoal,
  deleteSavingsGoal,
  getAccounts,
  getSavingsContributions,
  getSavingsGoals,
  updateSavingsGoal,
  type FinanceAccount,
  type FinanceSavingsGoal,
  type SavingsContribution,
  type SavingsGoalPayload,
} from '../lib/finance'
import { formatCurrency } from '../lib/format'
import { PageHeader } from './PageHeader'

const blankDraft: SavingsGoalPayload = {
  name: '',
  target_amount: '',
  current_amount: '0',
  currency: 'INR',
  target_date: null,
}

function fetchGoalsPage(currency: string) {
  return Promise.all([getSavingsGoals(currency || undefined), getAccounts()])
}

function localDate(value: string | null): string | null {
  if (!value) return null
  const [year, month, day] = value.split('-').map(Number)
  return new Date(year, month - 1, day).toLocaleDateString('en-IN', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  })
}

export function SavingsGoalsPage() {
  const [goals, setGoals] = useState<FinanceSavingsGoal[]>([])
  const [accounts, setAccounts] = useState<FinanceAccount[]>([])
  const [currency, setCurrency] = useState('')
  const [draft, setDraft] = useState<SavingsGoalPayload>(blankDraft)
  const [editing, setEditing] = useState<FinanceSavingsGoal | null>(null)
  const [formOpen, setFormOpen] = useState(false)
  const [contributionGoal, setContributionGoal] = useState<FinanceSavingsGoal | null>(null)
  const [contributionAmount, setContributionAmount] = useState('')
  const [contributionNote, setContributionNote] = useState('')
  const [historyGoal, setHistoryGoal] = useState<string | null>(null)
  const [history, setHistory] = useState<SavingsContribution[]>([])
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [success, setSuccess] = useState<string | null>(null)
  const [surplusVersion, setSurplusVersion] = useState(0)

  const currencies = useMemo(
    () => [...new Set(accounts.map((account) => account.currency))].sort(),
    [accounts],
  )

  const refresh = useCallback(async () => {
    try {
      const [nextGoals, nextAccounts] = await fetchGoalsPage(currency)
      setError(null)
      setGoals(nextGoals)
      setAccounts(nextAccounts)
      if (!currency) {
        setCurrency(
          nextAccounts.some((account) => account.currency === 'INR')
            ? 'INR'
            : nextAccounts[0]?.currency ?? 'INR',
        )
      }
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Unable to load savings goals.')
    } finally {
      setLoading(false)
    }
  }, [currency])

  useEffect(() => {
    let active = true
    fetchGoalsPage(currency)
      .then(([nextGoals, nextAccounts]) => {
        if (!active) return
        setError(null)
        setGoals(nextGoals)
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
          setError(requestError instanceof Error ? requestError.message : 'Unable to load savings goals.')
        }
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [currency])

  const selectedGoals = goals.filter((goal) => goal.currency === currency)
  const savedTotal = selectedGoals.reduce((sum, goal) => sum + Number(goal.current_amount), 0)
  const targetTotal = selectedGoals.reduce((sum, goal) => sum + Number(goal.target_amount), 0)

  function openCreate() {
    setEditing(null)
    setDraft({ ...blankDraft, currency })
    setFormOpen(true)
    setError(null)
  }

  function openEdit(goal: FinanceSavingsGoal) {
    setEditing(goal)
    setDraft({
      name: goal.name,
      target_amount: goal.target_amount,
      current_amount: goal.current_amount,
      currency: goal.currency,
      target_date: goal.target_date,
    })
    setFormOpen(true)
    setError(null)
  }

  async function saveGoal(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    setSuccess(null)
    try {
      if (editing) {
        await updateSavingsGoal(editing.id, {
          name: draft.name,
          target_amount: Number(draft.target_amount).toFixed(2),
          target_date: draft.target_date || null,
        })
      } else {
        await createSavingsGoal({
          ...draft,
          target_amount: Number(draft.target_amount).toFixed(2),
          current_amount: Number(draft.current_amount || 0).toFixed(2),
        })
      }
      setFormOpen(false)
      setSuccess(editing ? 'Savings goal updated.' : 'Savings goal created.')
      setSurplusVersion((value) => value + 1)
      await refresh()
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Unable to save this goal.')
    } finally {
      setBusy(false)
    }
  }

  async function saveContribution(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!contributionGoal) return
    setBusy(true)
    setError(null)
    setSuccess(null)
    try {
      await addSavingsContribution(contributionGoal.id, {
        amount: Number(contributionAmount).toFixed(2),
        note: contributionNote.trim() || null,
      })
      setContributionGoal(null)
      setContributionAmount('')
      setContributionNote('')
      setSuccess('Contribution recorded in your savings ledger.')
      setSurplusVersion((value) => value + 1)
      await refresh()
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Unable to record this contribution.')
    } finally {
      setBusy(false)
    }
  }

  async function showHistory(goal: FinanceSavingsGoal) {
    setError(null)
    try {
      setHistory(await getSavingsContributions(goal.id))
      setHistoryGoal(goal.id)
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Unable to load contribution history.')
    }
  }

  async function removeGoal(goal: FinanceSavingsGoal) {
    if (!window.confirm(`Delete “${goal.name}” and its contribution history?`)) return
    setBusy(true)
    setError(null)
    try {
      await deleteSavingsGoal(goal.id)
      setSuccess('Savings goal and its internal contribution history were deleted.')
      if (historyGoal === goal.id) setHistoryGoal(null)
      setSurplusVersion((value) => value + 1)
      await refresh()
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Unable to delete this goal.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div>
      <PageHeader
        eyebrow="Make room for what matters"
        title="Savings Goals"
        description="Set targets and record contributions in your private savings ledger."
      >
        <button type="button" onClick={openCreate} className="inline-flex items-center gap-2 rounded-xl bg-[#16845b] px-3.5 py-2.5 text-xs font-semibold text-white hover:bg-[#116e4b]">
          <Plus size={14} aria-hidden="true" /> Create goal
        </button>
      </PageHeader>

      {currencies.length > 1 && (
        <label className="mb-4 inline-flex items-center gap-2 text-xs text-slate-500">
          Currency
          <select value={currency} onChange={(event) => setCurrency(event.target.value)} className="rounded-lg border border-[#e7e9e4] bg-white px-2.5 py-2">
            {currencies.map((item) => <option key={item}>{item}</option>)}
          </select>
        </label>
      )}
      {error && <p role="alert" className="mb-4 rounded-xl border border-[#f1d8d2] bg-[#fff7f5] px-4 py-3 text-xs text-[#a64e43]">{error}</p>}
      {success && <p role="status" className="mb-4 rounded-xl border border-[#dcebe1] bg-[#f2f8f4] px-4 py-3 text-xs text-[#28704e]">{success}</p>}

      {loading ? (
        <div className="rounded-2xl border border-[#e7e9e4] bg-white"><LoadingState label="Loading savings goals" rows={4} /></div>
      ) : (
        <>
          <section className="mb-5 grid grid-cols-1 gap-3 sm:grid-cols-3">
            <GoalSummary label="Saved toward goals" value={formatCurrency(savedTotal, currency)} icon={CircleCheck} />
            <GoalSummary label="Combined target" value={formatCurrency(targetTotal, currency)} icon={Target} />
            <GoalSummary label="Goals in progress" value={String(selectedGoals.length)} icon={ArrowUpRight} />
          </section>

          {currency && (
            <SurplusCard
              currency={currency}
              version={surplusVersion}
              onAccepted={(message) => {
                setSuccess(message)
                void refresh()
              }}
            />
          )}

          <section className="rounded-2xl border border-[#e7e9e4] bg-white p-5 sm:p-6">
            <header className="mb-4">
              <h2 className="text-sm font-semibold text-[#293a32]">Your milestones</h2>
              <p className="mt-1 text-xs text-slate-500">Contribution totals are stored as ledger entries. No bank transfers are initiated.</p>
            </header>
            {selectedGoals.length === 0 ? (
              <EmptyState title="No savings goals yet" description="Create a goal and record contributions to track its progress." actionLabel="Create a goal" onAction={openCreate} />
            ) : (
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
                {selectedGoals.map((goal, index) => {
                  const color = ['#16845b', '#d89a5c', '#7088a3'][index % 3]
                  const icon = (['shield', 'travel', 'home'] as const)[index % 3]
                  const displayGoal = {
                    name: goal.name,
                    target: Number(goal.target_amount),
                    saved: Number(goal.current_amount),
                    dueDate: goal.target_date
                      ? `By ${localDate(goal.target_date)}`
                      : goal.estimated_completion_date
                        ? `Est. ${localDate(goal.estimated_completion_date)}`
                        : 'No date',
                    color,
                    icon,
                  }
                  return (
                    <article key={goal.id} className="rounded-xl border border-[#edf0eb] p-4">
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0 flex-1">
                          <h3 className="truncate text-[13px] font-semibold text-[#2c3b34]">{goal.name}</h3>
                          <p className="mt-1 text-[10px] text-slate-400">{displayGoal.dueDate}</p>
                        </div>
                        <div className="flex gap-1">
                          <button type="button" aria-label={`Edit ${goal.name}`} onClick={() => openEdit(goal)} className="rounded-lg p-1.5 text-slate-500 hover:bg-[#f4f6f3]"><Pencil size={13} /></button>
                          <button type="button" aria-label={`Delete ${goal.name}`} onClick={() => void removeGoal(goal)} disabled={busy} className="rounded-lg p-1.5 text-[#b45a50] hover:bg-[#fff5f2] disabled:opacity-50"><Trash2 size={13} /></button>
                        </div>
                      </div>
                      <div className="mt-3 flex items-center justify-between gap-2 text-[11px]">
                        <p className="text-slate-500"><span className="font-semibold text-[#34453d]">{formatCurrency(Number(goal.current_amount), goal.currency)}</span> of {formatCurrency(Number(goal.target_amount), goal.currency)}</p>
                        <span className="font-semibold" style={{ color }}>{Number(goal.progress_percentage).toLocaleString('en-IN')}%</span>
                      </div>
                      <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-[#edf0eb]" role="progressbar" aria-label={`${goal.name} progress`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Number(goal.progress_percentage)}>
                        <div className="h-full rounded-full" style={{ width: `${Number(goal.progress_percentage)}%`, backgroundColor: color }} />
                      </div>
                      <p className="mt-2 text-[10px] text-slate-400">{formatCurrency(Math.max(Number(goal.target_amount) - Number(goal.current_amount), 0), goal.currency)} to go · {goal.contribution_count} contributions</p>
                      <div className="mt-3 flex flex-wrap gap-2">
                        <button type="button" onClick={() => setContributionGoal(goal)} className="rounded-lg bg-[#edf5f0] px-3 py-2 text-[10px] font-semibold text-[#16845b] hover:bg-[#e2f0e7]">Add contribution</button>
                        <button type="button" onClick={() => void showHistory(goal)} className="rounded-lg border border-[#e5e9e3] px-3 py-2 text-[10px] font-semibold text-slate-600 hover:bg-[#f7f8f5]">History</button>
                      </div>
                    </article>
                  )
                })}
              </div>
            )}
          </section>
          <p className="mt-4 rounded-xl border border-[#e9ede7] bg-[#f7f8f5] px-4 py-3 text-xs leading-5 text-slate-500">
            Contributions are tracked internally and do not move money or change account balances.
          </p>
        </>
      )}

      {formOpen && (
        <FormDialog title={editing ? 'Edit savings goal' : 'Create savings goal'} onClose={() => setFormOpen(false)}>
          <form onSubmit={(event) => void saveGoal(event)} className="space-y-4">
            <label className="block text-xs font-medium text-[#52645a]">Goal name<input required maxLength={120} value={draft.name} onChange={(event) => setDraft({ ...draft, name: event.target.value })} className="mt-1.5 w-full rounded-xl border border-[#e5e9e3] px-3 py-2.5 text-sm" /></label>
            <label className="block text-xs font-medium text-[#52645a]">Target amount<input required min="0.01" step="0.01" type="number" value={draft.target_amount} onChange={(event) => setDraft({ ...draft, target_amount: event.target.value })} className="mt-1.5 w-full rounded-xl border border-[#e5e9e3] px-3 py-2.5 text-sm" /></label>
            {!editing && (
              <>
                <label className="block text-xs font-medium text-[#52645a]">Current amount<input min="0" step="0.01" type="number" value={draft.current_amount} onChange={(event) => setDraft({ ...draft, current_amount: event.target.value })} className="mt-1.5 w-full rounded-xl border border-[#e5e9e3] px-3 py-2.5 text-sm" /><span className="mt-1 block text-[10px] text-slate-400">Recorded as an initial contribution in your internal ledger.</span></label>
                <label className="block text-xs font-medium text-[#52645a]">Currency<select value={draft.currency} onChange={(event) => setDraft({ ...draft, currency: event.target.value })} className="mt-1.5 w-full rounded-xl border border-[#e5e9e3] bg-white px-3 py-2.5 text-sm">{[...new Set(['INR', ...accounts.map((account) => account.currency)])].map((item) => <option key={item}>{item}</option>)}</select></label>
              </>
            )}
            <label className="block text-xs font-medium text-[#52645a]">Target date <span className="font-normal text-slate-400">(optional)</span><input type="date" value={draft.target_date ?? ''} onChange={(event) => setDraft({ ...draft, target_date: event.target.value || null })} className="mt-1.5 w-full rounded-xl border border-[#e5e9e3] px-3 py-2.5 text-sm" /></label>
            {error && <p role="alert" className="text-xs text-[#a64e43]">{error}</p>}
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setFormOpen(false)} className="rounded-xl border border-[#e5e9e3] px-4 py-2.5 text-xs font-semibold text-slate-600">Cancel</button>
              <button type="submit" disabled={busy} className="rounded-xl bg-[#16845b] px-4 py-2.5 text-xs font-semibold text-white disabled:opacity-50">{busy ? 'Saving…' : editing ? 'Save changes' : 'Create goal'}</button>
            </div>
          </form>
        </FormDialog>
      )}

      {contributionGoal && (
        <FormDialog title={`Add to ${contributionGoal.name}`} onClose={() => setContributionGoal(null)}>
          <form onSubmit={(event) => void saveContribution(event)} className="space-y-4">
            <label className="block text-xs font-medium text-[#52645a]">Contribution amount<input required min="0.01" step="0.01" type="number" value={contributionAmount} onChange={(event) => setContributionAmount(event.target.value)} className="mt-1.5 w-full rounded-xl border border-[#e5e9e3] px-3 py-2.5 text-sm" /></label>
            <label className="block text-xs font-medium text-[#52645a]">Note <span className="font-normal text-slate-400">(optional)</span><input maxLength={200} value={contributionNote} onChange={(event) => setContributionNote(event.target.value)} className="mt-1.5 w-full rounded-xl border border-[#e5e9e3] px-3 py-2.5 text-sm" /></label>
            <p className="rounded-lg bg-[#f7f8f5] p-3 text-[10px] leading-4 text-slate-500">This records a contribution only; no money will be moved.</p>
            {error && <p role="alert" className="text-xs text-[#a64e43]">{error}</p>}
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setContributionGoal(null)} className="rounded-xl border border-[#e5e9e3] px-4 py-2.5 text-xs font-semibold text-slate-600">Cancel</button>
              <button type="submit" disabled={busy} className="rounded-xl bg-[#16845b] px-4 py-2.5 text-xs font-semibold text-white disabled:opacity-50">{busy ? 'Recording…' : 'Record contribution'}</button>
            </div>
          </form>
        </FormDialog>
      )}

      {historyGoal && (
        <FormDialog title="Contribution history" onClose={() => setHistoryGoal(null)}>
          {history.length === 0 ? (
            <EmptyState title="No contributions yet" description="Add a contribution to start the goal ledger." />
          ) : (
            <ul className="divide-y divide-[#edf0eb]">
              {history.map((item) => (
                <li key={item.id} className="flex items-center justify-between gap-3 py-3 first:pt-0">
                  <div><p className="text-xs font-medium text-[#293a32]">{item.note ?? 'Contribution'}</p><p className="mt-1 text-[10px] text-slate-400">{new Date(item.contributed_at).toLocaleDateString('en-IN')}</p></div>
                  <p className="text-xs font-semibold text-[#16845b]">+{formatCurrency(Number(item.amount), currency)}</p>
                </li>
              ))}
            </ul>
          )}
        </FormDialog>
      )}
    </div>
  )
}

function GoalSummary({
  label,
  value,
  icon: Icon,
}: {
  label: string
  value: string
  icon: typeof CircleCheck
}) {
  return (
    <div className="flex items-start justify-between gap-3 rounded-2xl border border-[#e7e9e4] bg-white p-4">
      <div>
        <p className="text-[11px] font-medium text-slate-500">{label}</p>
        <p className="mt-2 text-lg font-semibold tracking-tight text-[#263830]">{value}</p>
      </div>
      <Icon size={17} className="mt-1 text-[#6c8c78]" aria-hidden="true" />
    </div>
  )
}
