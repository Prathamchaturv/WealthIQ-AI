import { cloneElement, useCallback, useEffect, useState } from 'react'
import type { FormEvent, ReactElement, ReactNode } from 'react'
import {
  CreditCard,
  Landmark,
  Pencil,
  Plus,
  ShieldCheck,
  Trash2,
  WalletCards,
} from 'lucide-react'
import { EmptyState } from '../components/EmptyState'
import { LoadingState } from '../components/LoadingState'
import {
  createAccount,
  deleteAccount,
  getAccount,
  getAccounts,
  getDemoDataStatus,
  loadDemoData,
  type DemoScenario,
  updateAccount,
  type AccountPayload,
  type AccountType,
  type FinanceAccount,
} from '../lib/finance'
import { formatCurrency } from '../lib/format'
import { PageHeader } from './PageHeader'

const accountTypes: { value: AccountType; label: string }[] = [
  { value: 'savings', label: 'Savings' },
  { value: 'current', label: 'Current' },
  { value: 'cash', label: 'Cash' },
  { value: 'credit_card', label: 'Credit Card' },
  { value: 'wallet', label: 'Wallet' },
  { value: 'other', label: 'Other' },
]

const blankDraft: AccountPayload = {
  display_name: '',
  institution_name: '',
  account_type: 'savings',
  opening_balance: '0',
  currency: 'INR',
}

export function AccountsPage() {
  const [accounts, setAccounts] = useState<FinanceAccount[]>([])
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [success, setSuccess] = useState<string | null>(null)
  const [editing, setEditing] = useState<FinanceAccount | null>(null)
  const [showForm, setShowForm] = useState(false)
  const [draft, setDraft] = useState<AccountPayload>(blankDraft)
  const [detail, setDetail] = useState<Awaited<ReturnType<typeof getAccount>> | null>(null)
  const [demoStatus, setDemoStatus] = useState<{
    eligible: boolean
    demo_data_loaded: boolean
  } | null>(null)

  const refresh = useCallback(async () => {
    setError(null)
    try {
      const [nextAccounts, nextDemoStatus] = await Promise.all([
        getAccounts(),
        getDemoDataStatus(),
      ])
      setAccounts(nextAccounts)
      setDemoStatus(nextDemoStatus)
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : 'Unable to load your accounts.',
      )
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    let active = true
    Promise.all([getAccounts(), getDemoDataStatus()])
      .then(([nextAccounts, nextDemoStatus]) => {
        if (active) {
          setAccounts(nextAccounts)
          setDemoStatus(nextDemoStatus)
        }
      })
      .catch((requestError: unknown) => {
        if (active) {
          setError(
            requestError instanceof Error
              ? requestError.message
              : 'Unable to load your accounts.',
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

  const summaryCurrency = accounts.some((account) => account.currency === 'INR')
    ? 'INR'
    : accounts[0]?.currency ?? 'INR'
  const totalBalance = accounts.reduce(
    (total, account) =>
      account.currency === summaryCurrency
        ? total +
          (account.account_type === 'credit_card'
            ? -Number(account.current_balance)
            : Number(account.current_balance))
        : total,
    0,
  )

  function openCreateForm() {
    setEditing(null)
    setDraft(blankDraft)
    setShowForm(true)
    setError(null)
  }

  function openEditForm(account: FinanceAccount) {
    setEditing(account)
    setDraft({
      display_name: account.display_name,
      institution_name: account.institution_name,
      account_type: account.account_type,
      opening_balance: account.opening_balance,
      currency: account.currency,
    })
    setShowForm(true)
    setError(null)
  }

  async function saveAccount(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      if (editing) {
        await updateAccount(editing.id, draft)
      } else {
        await createAccount(draft)
      }
      setShowForm(false)
      setEditing(null)
      await refresh()
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : 'Unable to save this account.',
      )
    } finally {
      setBusy(false)
    }
  }

  async function removeAccount(account: FinanceAccount) {
    if (!window.confirm(`Delete “${account.display_name}”? This cannot be undone.`)) {
      return
    }
    setBusy(true)
    setError(null)
    try {
      await deleteAccount(account.id)
      await refresh()
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : 'Unable to delete this account.',
      )
    } finally {
      setBusy(false)
    }
  }

  async function viewDetails(account: FinanceAccount) {
    setBusy(true)
    setError(null)
    try {
      setDetail(await getAccount(account.id))
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : 'Unable to load account details.',
      )
    } finally {
      setBusy(false)
    }
  }

  async function addDemoData(scenario: DemoScenario) {
    const question =
      scenario === 'freelancer'
        ? 'Load the freelancer demo story (generated data) into this empty account?'
        : 'Load a complete synthetic demo workspace into this empty account?'
    if (!window.confirm(question)) {
      return
    }
    setBusy(true)
    setError(null)
    setSuccess(null)
    try {
      const result = await loadDemoData(scenario)
      const count = (value: number, noun: string) => `${value} ${noun}${value === 1 ? '' : 's'}`
      setSuccess(
        `Loaded ${scenario === 'freelancer' ? 'the freelancer demo story' : 'the demo workspace'} (generated data): ${count(result.account_count, 'account')}, ${count(result.transaction_count, 'transaction')}, ${count(result.budget_count, 'budget')}, ${count(result.bill_count, 'bill')}, ${count(result.goal_count, 'savings goal')} and ${count(result.notification_count, 'notification')}.`,
      )
      await refresh()
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : 'Unable to load demo data.',
      )
    } finally {
      setBusy(false)
    }
  }

  return (
    <div>
      <PageHeader
        eyebrow="Your money, in one place"
        title="Accounts"
        description="Track manual and synthetic sandbox accounts. CSV statements are one-time imports; live bank connections are not enabled."
      />

      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-3">
          <AccountSummary
            label={`Net ${summaryCurrency} balance`}
            value={formatCurrency(totalBalance, summaryCurrency)}
            icon={WalletCards}
          />
          <AccountSummary
            label="Accounts"
            value={String(accounts.length)}
            icon={Landmark}
          />
          <AccountSummary
            label="Tracking modes"
            value="Manual + sandbox"
            icon={ShieldCheck}
            tone="muted"
          />
        </div>
        <button
          type="button"
          onClick={openCreateForm}
          className="inline-flex items-center gap-2 rounded-xl bg-[#16734f] px-4 py-2.5 text-xs font-semibold text-white hover:bg-[#105d3f] disabled:opacity-60"
        >
          <Plus size={15} aria-hidden="true" />
          Add account
        </button>
      </div>

      {error && (
        <p role="alert" className="mb-4 rounded-xl border border-[#f1d8d2] bg-[#fff7f5] px-4 py-3 text-xs text-[#a64e43]">
          {error}
        </p>
      )}
      {success && (
        <p role="status" className="mb-4 rounded-xl border border-[#dcebe1] bg-[#f2f8f4] px-4 py-3 text-xs text-[#28704e]">
          {success}
        </p>
      )}

      {demoStatus?.eligible && !demoStatus.demo_data_loaded && (
        <div className="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#e4e9e2] bg-[#f7f9f6] px-4 py-3">
          <p className="max-w-2xl text-xs leading-5 text-slate-600">
            Explore with generated demo data (not real transactions). The freelancer story has irregular client
            payments and a large insurance premium due in about three weeks; the salaried workspace is a steady
            monthly salary. This only changes your empty workspace.
          </p>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => void addDemoData('freelancer')}
              disabled={busy}
              className="rounded-lg bg-[#16734f] px-3 py-2 text-[11px] font-semibold text-white hover:bg-[#105d3f] disabled:opacity-60"
            >
              Load freelancer story
            </button>
            <button
              type="button"
              onClick={() => void addDemoData('default')}
              disabled={busy}
              className="rounded-lg border border-[#d9e3da] bg-white px-3 py-2 text-[11px] font-semibold text-[#477258] hover:bg-[#f1f6f1] disabled:opacity-60"
            >
              Load salaried workspace
            </button>
          </div>
        </div>
      )}

      {loading ? (
        <div className="rounded-2xl border border-[#e7e9e4] bg-white">
          <LoadingState label="Loading your accounts" rows={3} />
        </div>
      ) : accounts.length === 0 ? (
        <div className="rounded-2xl border border-[#e7e9e4] bg-white">
          <EmptyState
            title="No accounts yet"
            description="Add an account to begin tracking balances and transactions, or load a complete synthetic demo workspace."
            actionLabel="Add your first account"
            onAction={openCreateForm}
          />
        </div>
      ) : (
        <section className="grid min-w-0 grid-cols-1 gap-4 md:grid-cols-2">
          {accounts.map((account) => (
            <AccountCard
              key={account.id}
              account={account}
              busy={busy}
              onView={() => void viewDetails(account)}
              onEdit={() => openEditForm(account)}
              onDelete={() => void removeAccount(account)}
            />
          ))}
        </section>
      )}

      <p className="mt-5 rounded-xl border border-[#e9ede7] bg-[#f7f8f5] px-4 py-3 text-xs leading-5 text-slate-500">
        Manual records, reviewed CSV imports and synthetic sandbox connections are available. Live bank connections are not enabled.
      </p>

      {showForm && (
        <Dialog title={editing ? 'Edit account' : 'Add account'} onClose={() => setShowForm(false)}>
          <form onSubmit={(event) => void saveAccount(event)} className="space-y-3">
            <Field label="Account name">
              <input
                required
                maxLength={100}
                value={draft.display_name}
                onChange={(event) => setDraft({ ...draft, display_name: event.target.value })}
              />
            </Field>
            <Field label="Institution">
              <input
                required
                maxLength={120}
                value={draft.institution_name}
                onChange={(event) => setDraft({ ...draft, institution_name: event.target.value })}
              />
            </Field>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Field label="Account type">
                <select
                  value={draft.account_type}
                  onChange={(event) => setDraft({ ...draft, account_type: event.target.value as AccountType })}
                >
                  {accountTypes.map((type) => (
                    <option key={type.value} value={type.value}>{type.label}</option>
                  ))}
                </select>
              </Field>
              <Field label="Currency">
                <input
                  required
                  minLength={3}
                  maxLength={3}
                  pattern="[A-Za-z]{3}"
                  value={draft.currency}
                  onChange={(event) => setDraft({ ...draft, currency: event.target.value.toUpperCase() })}
                />
              </Field>
            </div>
            <Field label="Opening balance">
              <input
                type="number"
                required
                min="0"
                step="0.01"
                value={draft.opening_balance}
                onChange={(event) => setDraft({ ...draft, opening_balance: event.target.value })}
              />
            </Field>
            {editing && (
              <p className="rounded-lg bg-[#f5f7f4] px-3 py-2 text-[11px] leading-5 text-slate-500">
                Opening balance is the starting point; current balance is calculated from this account&apos;s transactions.
              </p>
            )}
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setShowForm(false)} className="rounded-lg px-3 py-2 text-xs font-medium text-slate-600 hover:bg-[#f4f6f3]">
                Cancel
              </button>
              <button type="submit" disabled={busy} className="rounded-lg bg-[#16734f] px-4 py-2 text-xs font-semibold text-white hover:bg-[#105d3f] disabled:opacity-60">
                {busy ? 'Saving…' : editing ? 'Save changes' : 'Create account'}
              </button>
            </div>
          </form>
        </Dialog>
      )}

      {detail && (
        <Dialog title={detail.display_name} onClose={() => setDetail(null)}>
          <div className="mb-4 rounded-xl bg-[#f5f7f4] p-4">
            <p className="text-[11px] text-slate-500">Current balance · {detail.currency}</p>
            <p className="mt-1 text-xl font-semibold text-[#25372f]">
              {formatCurrency(Number(detail.current_balance), detail.currency)}
            </p>
            <p className="mt-1 text-[11px] text-slate-500">
              Opening balance {formatCurrency(Number(detail.opening_balance), detail.currency)}
            </p>
          </div>
          <h3 className="mb-2 text-xs font-semibold text-[#263830]">Recent transactions</h3>
          {detail.transactions.length === 0 ? (
            <p className="py-6 text-center text-xs text-slate-500">No transactions recorded for this account.</p>
          ) : (
            <ul className="max-h-72 divide-y divide-[#edf0eb] overflow-y-auto">
              {detail.transactions.map((transaction) => (
                <li key={transaction.id} className="flex items-center justify-between gap-3 py-3">
                  <div className="min-w-0">
                    <p className="truncate text-xs font-medium text-[#2c3b34]">{transaction.description}</p>
                    <p className="mt-1 text-[10px] text-slate-400">
                      {new Date(transaction.occurred_at).toLocaleDateString('en-IN')}
                    </p>
                  </div>
                  <span className={`shrink-0 text-xs font-semibold ${transaction.direction === 'income' ? 'text-[#16845b]' : 'text-[#c76559]'}`}>
                    {transaction.direction === 'income' ? '+' : '−'}
                    {formatCurrency(Number(transaction.amount), transaction.currency)}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </Dialog>
      )}
    </div>
  )
}

function AccountCard({
  account,
  busy,
  onView,
  onEdit,
  onDelete,
}: {
  account: FinanceAccount
  busy: boolean
  onView: () => void
  onEdit: () => void
  onDelete: () => void
}) {
  const Icon = account.account_type === 'credit_card' ? CreditCard : Landmark
  const label = accountTypes.find((type) => type.value === account.account_type)?.label ?? 'Other'
  return (
    <article className="min-w-0 rounded-2xl border border-[#e7e9e4] bg-white p-5 shadow-[0_1px_2px_rgba(27,39,35,0.03)] sm:p-6">
      <div className="flex items-start justify-between gap-3">
        <div className="flex min-w-0 items-center gap-3">
          <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-[#edf4ee] text-[#43805c]">
            <Icon size={19} aria-hidden="true" />
          </span>
          <div className="min-w-0">
            <h2 className="truncate text-sm font-semibold text-[#293a32]">{account.display_name}</h2>
            <p className="mt-1 truncate text-xs text-slate-500">{account.institution_name} · {label}</p>
          </div>
        </div>
        {!account.is_active && (
          <span className="rounded-full bg-[#f1f4f0] px-2.5 py-1 text-[10px] font-medium text-slate-500">Inactive</span>
        )}
      </div>
      <div className="mt-6 flex items-end justify-between gap-4 border-t border-[#edf0eb] pt-4">
        <div>
          <p className="text-[10px] font-medium uppercase tracking-wide text-slate-400">Current balance</p>
          <p className="mt-1 text-xl font-semibold tracking-tight text-[#23372e]">
            {formatCurrency(Number(account.current_balance), account.currency)}
          </p>
          {account.account_type === 'credit_card' && (
            <p className="mt-1 text-[10px] text-slate-400">Outstanding balance</p>
          )}
        </div>
        <div className="flex items-center gap-1">
          <ActionButton label="View account details" onClick={onView} disabled={busy}>
            <Landmark size={14} aria-hidden="true" />
          </ActionButton>
          <ActionButton label={`Edit ${account.display_name}`} onClick={onEdit} disabled={busy}>
            <Pencil size={14} aria-hidden="true" />
          </ActionButton>
          <ActionButton label={`Delete ${account.display_name}`} onClick={onDelete} disabled={busy} danger>
            <Trash2 size={14} aria-hidden="true" />
          </ActionButton>
        </div>
      </div>
    </article>
  )
}

function ActionButton({
  label,
  onClick,
  disabled,
  danger = false,
  children,
}: {
  label: string
  onClick: () => void
  disabled: boolean
  danger?: boolean
  children: ReactNode
}) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      onClick={onClick}
      disabled={disabled}
      className={`flex h-8 w-8 items-center justify-center rounded-lg border border-[#e7e9e4] bg-white disabled:opacity-50 ${danger ? 'text-[#b45a50] hover:bg-[#fff5f2]' : 'text-slate-500 hover:bg-[#f5f7f4]'}`}
    >
      {children}
    </button>
  )
}

function Dialog({
  title,
  onClose,
  children,
}: {
  title: string
  onClose: () => void
  children: ReactNode
}) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-[#17241e]/35 p-4" role="presentation" onMouseDown={(event) => {
      if (event.target === event.currentTarget) onClose()
    }}>
      <section role="dialog" aria-modal="true" aria-label={title} className="max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-2xl border border-[#e7e9e4] bg-white p-5 shadow-[0_16px_48px_rgba(27,39,35,0.2)] sm:p-6">
        <header className="mb-5 flex items-center justify-between gap-3">
          <h2 className="text-base font-semibold text-[#20332d]">{title}</h2>
          <button type="button" onClick={onClose} className="rounded-lg px-2 py-1 text-xs text-slate-500 hover:bg-[#f4f6f3]">Close</button>
        </header>
        {children}
      </section>
    </div>
  )
}

function Field({
  label,
  children,
}: {
  label: string
  children: ReactElement<{ className?: string }>
}) {
  return (
    <label className="block text-[11px] font-medium text-slate-600">
      {label}
      {cloneElement(children, {
        className: 'mt-1.5 w-full rounded-lg border border-[#e1e6e0] bg-white px-3 py-2 text-xs text-[#2d3e35] outline-none focus:border-[#9dbfac] focus:ring-2 focus:ring-[#e5f0e9]',
      })}
    </label>
  )
}

function AccountSummary({
  label,
  value,
  icon: Icon,
  tone = 'default',
}: {
  label: string
  value: string
  icon: typeof WalletCards
  tone?: 'default' | 'muted'
}) {
  return (
    <div className="flex items-start justify-between gap-3 rounded-2xl border border-[#e7e9e4] bg-white p-4">
      <div>
        <p className="text-[11px] font-medium text-slate-500">{label}</p>
        <p className={`mt-2 text-lg font-semibold tracking-tight ${tone === 'muted' ? 'text-slate-500' : 'text-[#25372f]'}`}>
          {value}
        </p>
      </div>
      <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-[#f0f4f0] text-[#688273]">
        <Icon size={16} aria-hidden="true" />
      </span>
    </div>
  )
}
