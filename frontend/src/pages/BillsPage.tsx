import { useCallback, useEffect, useMemo, useState } from 'react'
import type { FormEvent } from 'react'
import { CalendarDays, Check, Pencil, Plus, ReceiptText, ScanSearch, Trash2 } from 'lucide-react'
import { EmptyState } from '../components/EmptyState'
import { FormDialog } from '../components/FormDialog'
import { LoadingState } from '../components/LoadingState'
import {
  createRecurringBill,
  deleteRecurringBill,
  getAccounts,
  getCategories,
  getRecurringBills,
  getRecurringCandidates,
  markRecurringBillPaid,
  updateRecurringBill,
  type FinanceAccount,
  type FinanceBill,
  type FinanceCategory,
  type RecurrenceFrequency,
  type RecurringBillPayload,
  type RecurringCandidate,
} from '../lib/finance'
import { formatCurrency } from '../lib/format'
import { PageHeader } from './PageHeader'

const blankDraft: RecurringBillPayload = {
  category_id: null,
  name: '',
  amount: '',
  currency: 'INR',
  frequency: 'monthly',
  due_date: '',
}
const frequencyNames: Record<RecurrenceFrequency, string> = {
  weekly: 'Weekly',
  monthly: 'Monthly',
  quarterly: 'Quarterly',
  yearly: 'Yearly',
}

function fetchBillPage(currency: string) {
  return Promise.all([
    getRecurringBills(currency || undefined),
    getRecurringCandidates(),
    getCategories('expense'),
    getAccounts(),
  ])
}

function monthlyAmount(amount: number, frequency: RecurrenceFrequency): number {
  return amount * ({ weekly: 52 / 12, monthly: 1, quarterly: 1 / 3, yearly: 1 / 12 }[frequency])
}

function localDate(value: string): string {
  const [year, month, day] = value.split('-').map(Number)
  return new Date(year, month - 1, day).toLocaleDateString('en-IN', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  })
}

export function BillsPage() {
  const [bills, setBills] = useState<FinanceBill[]>([])
  const [candidates, setCandidates] = useState<RecurringCandidate[]>([])
  const [categories, setCategories] = useState<FinanceCategory[]>([])
  const [accounts, setAccounts] = useState<FinanceAccount[]>([])
  const [currency, setCurrency] = useState('')
  const [draft, setDraft] = useState<RecurringBillPayload>(blankDraft)
  const [editing, setEditing] = useState<FinanceBill | null>(null)
  const [formOpen, setFormOpen] = useState(false)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [success, setSuccess] = useState<string | null>(null)
  const [todayStart] = useState(() => {
    const value = new Date()
    value.setHours(0, 0, 0, 0)
    return value.getTime()
  })

  const currencies = useMemo(
    () => [...new Set(accounts.map((account) => account.currency))].sort(),
    [accounts],
  )

  const refresh = useCallback(async () => {
    try {
      const [nextBills, nextCandidates, nextCategories, nextAccounts] = await fetchBillPage(currency)
      setError(null)
      setBills(nextBills)
      setCandidates(nextCandidates.filter((candidate) => !currency || candidate.currency === currency))
      setCategories(nextCategories.filter((category) => category.category_type !== 'income'))
      setAccounts(nextAccounts)
      if (!currency) {
        setCurrency(
          nextAccounts.some((account) => account.currency === 'INR')
            ? 'INR'
            : nextAccounts[0]?.currency ?? 'INR',
        )
      }
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Unable to load recurring bills.')
    } finally {
      setLoading(false)
    }
  }, [currency])

  useEffect(() => {
    let active = true
    fetchBillPage(currency)
      .then(([nextBills, nextCandidates, nextCategories, nextAccounts]) => {
        if (!active) return
        setError(null)
        setBills(nextBills)
        setCandidates(nextCandidates.filter((candidate) => !currency || candidate.currency === currency))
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
          setError(requestError instanceof Error ? requestError.message : 'Unable to load recurring bills.')
        }
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [currency])

  const activeBills = bills.filter((bill) => bill.is_active && bill.currency === currency)
  const dueSoon = activeBills.filter((bill) => {
    const due = new Date(`${bill.due_date}T00:00:00`)
    const days = Math.ceil((due.getTime() - todayStart) / 86400000)
    return days >= 0 && days <= 7
  })
  const monthlyTotal = activeBills.reduce(
    (sum, bill) => sum + monthlyAmount(Number(bill.amount), bill.frequency),
    0,
  )
  const nextDue = [...activeBills].sort((a, b) => a.due_date.localeCompare(b.due_date))[0]

  function openCreate() {
    setEditing(null)
    setDraft({ ...blankDraft, currency, due_date: new Date().toISOString().slice(0, 10) })
    setFormOpen(true)
    setError(null)
  }

  function openCandidate(candidate: RecurringCandidate) {
    setEditing(null)
    setDraft({
      category_id: candidate.category_id,
      name: candidate.merchant,
      amount: candidate.amount,
      currency: candidate.currency,
      frequency: candidate.frequency,
      due_date: candidate.next_due_date,
    })
    setFormOpen(true)
    setError(null)
  }

  function openEdit(bill: FinanceBill) {
    setEditing(bill)
    setDraft({
      category_id: bill.category_id,
      name: bill.name,
      amount: bill.amount,
      currency: bill.currency,
      frequency: bill.frequency,
      due_date: bill.due_date,
    })
    setFormOpen(true)
    setError(null)
  }

  async function saveBill(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    setSuccess(null)
    try {
      const payload = { ...draft, amount: Number(draft.amount).toFixed(2) }
      if (editing) {
        const { category_id, name, amount, frequency, due_date } = payload
        await updateRecurringBill(editing.id, {
          category_id,
          name,
          amount,
          frequency,
          due_date,
        })
      } else {
        await createRecurringBill(payload)
      }
      setFormOpen(false)
      setSuccess(editing ? 'Recurring bill updated.' : 'Recurring bill confirmed and tracked.')
      await refresh()
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Unable to save this recurring bill.')
    } finally {
      setBusy(false)
    }
  }

  async function markPaid(bill: FinanceBill) {
    setBusy(true)
    setError(null)
    setSuccess(null)
    try {
      await markRecurringBillPaid(bill.id)
      setSuccess(`${bill.name} marked paid. Its next due date was advanced.`)
      await refresh()
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Unable to update payment status.')
    } finally {
      setBusy(false)
    }
  }

  async function removeBill(bill: FinanceBill) {
    if (!window.confirm(`Delete tracking for “${bill.name}”?`)) return
    setBusy(true)
    setError(null)
    try {
      await deleteRecurringBill(bill.id)
      setSuccess('Recurring bill deleted.')
      await refresh()
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Unable to delete this bill.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div>
      <PageHeader
        eyebrow="Plan ahead"
        title="Bills & Subscriptions"
        description="Track recurring payments and expected due dates. WealthIQ does not initiate payments."
      >
        <button type="button" onClick={openCreate} className="inline-flex items-center gap-2 rounded-xl bg-[#16845b] px-3.5 py-2.5 text-xs font-semibold text-white hover:bg-[#116e4b]">
          <Plus size={14} aria-hidden="true" /> Add bill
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
        <div className="rounded-2xl border border-[#e7e9e4] bg-white"><LoadingState label="Loading recurring bills" rows={4} /></div>
      ) : (
        <>
          <section className="mb-5 grid grid-cols-1 gap-3 sm:grid-cols-3">
            <BillSummary label="Due in the next 7 days" value={formatCurrency(dueSoon.reduce((sum, bill) => sum + Number(bill.amount), 0), currency)} icon={CalendarDays} />
            <BillSummary label="Active recurring bills" value={String(activeBills.length)} icon={ReceiptText} />
            <BillSummary label="Estimated monthly total" value={formatCurrency(monthlyTotal, currency)} icon={ScanSearch} />
          </section>

          <div className="grid grid-cols-1 gap-5 xl:grid-cols-3">
            <section className="rounded-2xl border border-[#e7e9e4] bg-white p-5 sm:p-6 xl:col-span-2">
              <header className="mb-4 flex items-center justify-between gap-3">
                <div>
                  <h2 className="text-sm font-semibold text-[#293a32]">Tracked payments</h2>
                  <p className="mt-1 text-xs text-slate-500">Marking paid only updates your reminder and next due date.</p>
                </div>
                {nextDue && <span className="text-[10px] text-slate-400">Next · {localDate(nextDue.due_date)}</span>}
              </header>
              {activeBills.length === 0 ? (
                <EmptyState title="No recurring bills yet" description="Add a bill or confirm a recurring pattern detected in your transactions." actionLabel="Add a bill" onAction={openCreate} />
              ) : (
                <div className="space-y-3">
                  {activeBills.map((bill) => (
                    <article key={bill.id} className="flex flex-wrap items-center gap-3 rounded-xl border border-[#edf0eb] p-3.5">
                      <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-[#eef4ef] text-sm font-semibold text-[#16845b]">{bill.name.slice(0, 1).toUpperCase()}</span>
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-[13px] font-semibold text-[#2c3b34]">{bill.name}</p>
                        <p className="mt-0.5 text-[11px] text-slate-500">{bill.category_name ?? 'Uncategorized'} · {frequencyNames[bill.frequency]} · Due {localDate(bill.due_date)}</p>
                        {bill.last_paid_at && <p className="mt-0.5 text-[10px] text-slate-400">Last marked paid {new Date(bill.last_paid_at).toLocaleDateString('en-IN')}</p>}
                      </div>
                      <p className="text-sm font-semibold text-[#293a32]">{formatCurrency(Number(bill.amount), bill.currency)}</p>
                      <div className="flex gap-1">
                        <button type="button" title="Mark paid" aria-label={`Mark ${bill.name} paid`} onClick={() => void markPaid(bill)} disabled={busy} className="rounded-lg p-2 text-[#16845b] hover:bg-[#edf5f0] disabled:opacity-50"><Check size={14} /></button>
                        <button type="button" title="Edit bill" aria-label={`Edit ${bill.name}`} onClick={() => openEdit(bill)} disabled={busy} className="rounded-lg p-2 text-slate-500 hover:bg-[#f4f6f3] disabled:opacity-50"><Pencil size={14} /></button>
                        <button type="button" title="Delete bill" aria-label={`Delete ${bill.name}`} onClick={() => void removeBill(bill)} disabled={busy} className="rounded-lg p-2 text-[#b45a50] hover:bg-[#fff5f2] disabled:opacity-50"><Trash2 size={14} /></button>
                      </div>
                    </article>
                  ))}
                </div>
              )}
            </section>

            <section className="rounded-2xl border border-[#e7e9e4] bg-white p-5 sm:p-6">
              <div className="mb-4 flex items-center gap-2">
                <ScanSearch size={16} className="text-[#16845b]" aria-hidden="true" />
                <h2 className="text-sm font-semibold text-[#293a32]">Possible recurring payments</h2>
              </div>
              <p className="mb-4 text-xs leading-5 text-slate-500">Patterns are suggestions from repeated merchant, amount, and timing. Review before tracking.</p>
              {candidates.filter((candidate) => candidate.currency === currency).length === 0 ? (
                <EmptyState title="No patterns detected" description="Repeated expenses will appear here when enough transaction history is available." />
              ) : (
                <div className="space-y-3">
                  {candidates.filter((candidate) => candidate.currency === currency).map((candidate) => (
                    <article key={`${candidate.merchant}-${candidate.currency}-${candidate.frequency}`} className="rounded-xl border border-[#edf0eb] p-3.5">
                      <p className="text-xs font-semibold text-[#2c3b34]">{candidate.merchant}</p>
                      <p className="mt-1 text-[11px] text-slate-500">
                        {formatCurrency(Number(candidate.amount), candidate.currency)} · {frequencyNames[candidate.frequency]} · {candidate.occurrence_count} transactions
                      </p>
                      <p className="mt-1 text-[10px] text-slate-400">
                        Heuristic match · {Math.round(Number(candidate.confidence) * 100)}% · next estimated {localDate(candidate.next_due_date)}
                      </p>
                      <button type="button" onClick={() => openCandidate(candidate)} className="mt-3 rounded-lg border border-[#dcebe1] px-3 py-2 text-[10px] font-semibold text-[#16845b] hover:bg-[#f2f8f4]">Review & track</button>
                    </article>
                  ))}
                </div>
              )}
            </section>
          </div>
        </>
      )}

      {formOpen && (
        <FormDialog title={editing ? 'Edit recurring bill' : 'Confirm recurring bill'} onClose={() => setFormOpen(false)}>
          <form onSubmit={(event) => void saveBill(event)} className="space-y-4">
            <label className="block text-xs font-medium text-[#52645a]">Name<input required maxLength={120} value={draft.name} onChange={(event) => setDraft({ ...draft, name: event.target.value })} className="mt-1.5 w-full rounded-xl border border-[#e5e9e3] px-3 py-2.5 text-sm" /></label>
            <div className="grid grid-cols-2 gap-3">
              <label className="block text-xs font-medium text-[#52645a]">Amount<input required min="0.01" step="0.01" type="number" value={draft.amount} onChange={(event) => setDraft({ ...draft, amount: event.target.value })} className="mt-1.5 w-full rounded-xl border border-[#e5e9e3] px-3 py-2.5 text-sm" /></label>
              <label className="block text-xs font-medium text-[#52645a]">Frequency<select value={draft.frequency} onChange={(event) => setDraft({ ...draft, frequency: event.target.value as RecurrenceFrequency })} className="mt-1.5 w-full rounded-xl border border-[#e5e9e3] bg-white px-3 py-2.5 text-sm">{Object.entries(frequencyNames).map(([value, name]) => <option key={value} value={value}>{name}</option>)}</select></label>
            </div>
            <label className="block text-xs font-medium text-[#52645a]">Next due date<input required type="date" value={draft.due_date} onChange={(event) => setDraft({ ...draft, due_date: event.target.value })} className="mt-1.5 w-full rounded-xl border border-[#e5e9e3] px-3 py-2.5 text-sm" /></label>
            <label className="block text-xs font-medium text-[#52645a]">Category<select value={draft.category_id ?? ''} onChange={(event) => setDraft({ ...draft, category_id: event.target.value || null })} className="mt-1.5 w-full rounded-xl border border-[#e5e9e3] bg-white px-3 py-2.5 text-sm"><option value="">Uncategorized</option>{categories.map((category) => <option key={category.id} value={category.id}>{category.name}</option>)}</select></label>
            {!editing && (
              <label className="block text-xs font-medium text-[#52645a]">Currency<select value={draft.currency} onChange={(event) => setDraft({ ...draft, currency: event.target.value })} className="mt-1.5 w-full rounded-xl border border-[#e5e9e3] bg-white px-3 py-2.5 text-sm">{[...new Set(['INR', ...accounts.map((account) => account.currency)])].map((item) => <option key={item}>{item}</option>)}</select></label>
            )}
            <p className="rounded-lg bg-[#f7f8f5] p-3 text-[10px] leading-4 text-slate-500">Tracking a bill does not pay it, connect to a bank, or create a transaction.</p>
            {error && <p role="alert" className="text-xs text-[#a64e43]">{error}</p>}
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setFormOpen(false)} className="rounded-xl border border-[#e5e9e3] px-4 py-2.5 text-xs font-semibold text-slate-600">Cancel</button>
              <button type="submit" disabled={busy} className="rounded-xl bg-[#16845b] px-4 py-2.5 text-xs font-semibold text-white disabled:opacity-50">{busy ? 'Saving…' : editing ? 'Save changes' : 'Confirm & track'}</button>
            </div>
          </form>
        </FormDialog>
      )}
    </div>
  )
}

function BillSummary({
  label,
  value,
  icon: Icon,
}: {
  label: string
  value: string
  icon: typeof CalendarDays
}) {
  return (
    <div className="flex items-start justify-between gap-3 rounded-2xl border border-[#e7e9e4] bg-white p-4">
      <div>
        <p className="text-[11px] font-medium text-slate-500">{label}</p>
        <p className="mt-2 text-lg font-semibold tracking-tight text-[#263830]">{value}</p>
      </div>
      <Icon size={17} className="mt-1 text-slate-400" aria-hidden="true" />
    </div>
  )
}
