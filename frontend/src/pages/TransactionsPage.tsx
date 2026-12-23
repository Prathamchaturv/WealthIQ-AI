import { cloneElement, useCallback, useEffect, useMemo, useState } from 'react'
import type { FormEvent, ReactElement, ReactNode } from 'react'
import {
  ArrowDown,
  ArrowUp,
  ChevronLeft,
  ChevronRight,
  FileUp,
  Pencil,
  Plus,
  Trash2,
  X,
} from 'lucide-react'
import { ChartCard } from '../components/ChartCard'
import { EmptyState } from '../components/EmptyState'
import { LoadingState } from '../components/LoadingState'
import {
  commitCSV,
  createCategory,
  createTransaction,
  deleteTransaction,
  getAccounts,
  getCategories,
  getTransactions,
  inspectCSV,
  updateTransaction,
  validateCSV,
  type CSVInspectResponse,
  type CSVMapping,
  type CSVValidationResponse,
  type Direction,
  type FinanceAccount,
  type FinanceCategory,
  type FinanceTransaction,
  type TransactionFilters,
  type TransactionPayload,
  type TransactionPageResponse,
} from '../lib/finance'
import { categorizationLabel, confidencePercent } from '../lib/categorization'
import { formatCurrency } from '../lib/format'
import { PageHeader } from './PageHeader'

type TransactionsPageProps = {
  query: string
  onQueryChange: (value: string) => void
}

const pageSize = 20
function localDateTimeValue(value = new Date()): string {
  const date = new Date(value.getTime() - value.getTimezoneOffset() * 60000)
  return date.toISOString().slice(0, 16)
}

function optionalMappingColumn(columns: string[], pattern: RegExp): string {
  return columns.find((column) => pattern.test(column)) ?? ''
}

export function TransactionsPage({
  query,
  onQueryChange,
}: TransactionsPageProps) {
  const [accounts, setAccounts] = useState<FinanceAccount[]>([])
  const [categories, setCategories] = useState<FinanceCategory[]>([])
  const [result, setResult] = useState<TransactionPageResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [success, setSuccess] = useState<string | null>(null)
  const [direction, setDirection] = useState<Direction | ''>('')
  const [reviewFilter, setReviewFilter] = useState<'' | 'review' | 'confident'>('')
  const [accountFilter, setAccountFilter] = useState('')
  const [currencyFilter, setCurrencyFilter] = useState('INR')
  const [categoryFilter, setCategoryFilter] = useState('')
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')
  const [sortBy, setSortBy] = useState<'date' | 'amount'>('date')
  const [sortOrder, setSortOrder] = useState<'asc' | 'desc'>('desc')
  const [page, setPage] = useState(1)
  const [formOpen, setFormOpen] = useState(false)
  const [editing, setEditing] = useState<FinanceTransaction | null>(null)
  const [detail, setDetail] = useState<FinanceTransaction | null>(null)
  const [creatingCategory, setCreatingCategory] = useState(false)
  const [draft, setDraft] = useState<TransactionPayload>({
    account_id: '',
    category_id: null,
    amount: '',
    direction: 'expense',
    description: '',
    merchant: '',
    notes: '',
    occurred_at: localDateTimeValue(),
    is_recurring: false,
  })
  const [newCategoryName, setNewCategoryName] = useState('')

  const [importOpen, setImportOpen] = useState(false)
  const [file, setFile] = useState<File | null>(null)
  const [inspection, setInspection] = useState<CSVInspectResponse | null>(null)
  const [mapping, setMapping] = useState<CSVMapping>({
    date_column: '',
    description_column: '',
    amount_column: '',
    account_id: '',
    date_order: 'auto',
  })
  const [validation, setValidation] = useState<CSVValidationResponse | null>(null)
  const [inspecting, setInspecting] = useState(false)

  const filters = useMemo<TransactionFilters>(
    () => ({
      search: query.trim() || undefined,
      account_id: accountFilter || undefined,
      currency: currencyFilter || undefined,
      category_id: categoryFilter || undefined,
      direction: direction || undefined,
      needs_review: reviewFilter === '' ? undefined : reviewFilter === 'review',
      date_from: dateFrom || undefined,
      date_to: dateTo || undefined,
      sort_by: sortBy,
      sort_order: sortOrder,
      page,
      page_size: pageSize,
    }),
    [accountFilter, categoryFilter, currencyFilter, dateFrom, dateTo, direction, page, query, reviewFilter, sortBy, sortOrder],
  )

  const refresh = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      setResult(await getTransactions(filters))
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : 'Unable to load transactions.',
      )
    } finally {
      setLoading(false)
    }
  }, [filters])

  useEffect(() => {
    let active = true
    Promise.all([getAccounts(), getCategories()])
      .then(([nextAccounts, nextCategories]) => {
        if (active) {
          setAccounts(nextAccounts)
          setCategories(nextCategories)
          setCurrencyFilter((current) =>
            current === 'INR' && !nextAccounts.some((account) => account.currency === 'INR')
              ? nextAccounts[0]?.currency ?? ''
              : current,
          )
          setDraft((current) => ({
            ...current,
            account_id: current.account_id || nextAccounts.find((account) => account.is_active)?.id || '',
          }))
        }
      })
      .catch((requestError: unknown) => {
        if (active) {
          setError(
            requestError instanceof Error
              ? requestError.message
              : 'Unable to load your accounts and categories.',
          )
        }
      })
    return () => {
      active = false
    }
  }, [])

  useEffect(() => {
    let active = true
    getTransactions(filters)
      .then((nextResult) => {
        if (active) {
          setResult(nextResult)
          setError(null)
        }
      })
      .catch((requestError: unknown) => {
        if (active) {
          setError(
            requestError instanceof Error
              ? requestError.message
              : 'Unable to load transactions.',
          )
        }
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [filters])

  function startCreate() {
    setEditing(null)
    setDraft({
      account_id: accounts.find((account) => account.is_active)?.id ?? '',
      category_id: null,
      amount: '',
      direction: 'expense',
      description: '',
      merchant: '',
      notes: '',
      occurred_at: localDateTimeValue(),
      is_recurring: false,
    })
    setNewCategoryName('')
    setCreatingCategory(false)
    setFormOpen(true)
    setError(null)
  }

  function startEdit(transaction: FinanceTransaction) {
    setEditing(transaction)
    setDraft({
      account_id: transaction.account_id,
      category_id: transaction.category_id,
      amount: transaction.amount,
      direction: transaction.direction,
      description: transaction.description,
      merchant: transaction.merchant ?? '',
      notes: transaction.notes ?? '',
      occurred_at: localDateTimeValue(new Date(transaction.occurred_at)),
      is_recurring: transaction.is_recurring,
    })
    setNewCategoryName('')
    setCreatingCategory(false)
    setFormOpen(true)
    setError(null)
  }

  async function saveTransaction(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      let categoryId = draft.category_id
      if (creatingCategory && newCategoryName.trim()) {
        const category = await createCategory({
          name: newCategoryName.trim(),
          category_type: draft.direction,
        })
        categoryId = category.id
        setCategories((current) => [...current, category])
      }
      const payload = {
        ...draft,
        category_id: categoryId,
        amount: Number(draft.amount).toFixed(2),
        merchant: draft.merchant?.trim() || null,
        notes: draft.notes?.trim() || null,
        occurred_at: new Date(draft.occurred_at).toISOString(),
      }
      if (editing) {
        await updateTransaction(editing.id, payload)
      } else {
        await createTransaction(payload)
      }
      setFormOpen(false)
      setEditing(null)
      setSuccess(editing ? 'Transaction updated.' : 'Transaction added.')
      if (page !== 1) setPage(1)
      else await refresh()
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : 'Unable to save this transaction.',
      )
    } finally {
      setBusy(false)
    }
  }

  async function removeTransaction(transaction: FinanceTransaction) {
    if (!window.confirm(`Delete “${transaction.description}”? This cannot be undone.`)) {
      return
    }
    setBusy(true)
    setError(null)
    try {
      await deleteTransaction(transaction.id)
      setSuccess('Transaction deleted.')
      await refresh()
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : 'Unable to delete this transaction.',
      )
    } finally {
      setBusy(false)
    }
  }

  async function selectFile(selected: File | undefined) {
    setFile(selected ?? null)
    setInspection(null)
    setValidation(null)
    setError(null)
    if (!selected) return
    setInspecting(true)
    try {
      const inspected = await inspectCSV(selected)
      setInspection(inspected)
      setMapping({
        date_column: optionalMappingColumn(inspected.columns, /date|time/i),
        description_column: optionalMappingColumn(inspected.columns, /description|details|narration|particular/i),
        amount_column: optionalMappingColumn(inspected.columns, /^amount$|transaction.?amount|^value$/i),
        account_id: accounts.find((account) => account.is_active)?.id ?? '',
        type_column: optionalMappingColumn(inspected.columns, /type|direction|dr.?cr/i),
        debit_column: optionalMappingColumn(inspected.columns, /debit/i),
        credit_column: optionalMappingColumn(inspected.columns, /credit/i),
        merchant_column: optionalMappingColumn(inspected.columns, /merchant|payee|vendor/i),
        category_column: optionalMappingColumn(inspected.columns, /category/i),
        notes_column: optionalMappingColumn(inspected.columns, /note|memo/i),
        recurring_column: optionalMappingColumn(inspected.columns, /recurring/i),
        date_order: 'auto',
      })
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : 'Unable to read this CSV file.',
      )
    } finally {
      setInspecting(false)
    }
  }

  function updateMapping(field: keyof CSVMapping, value: string) {
    setMapping((current) => {
      const next = { ...current, [field]: value }
      if (field === 'amount_column' && value) {
        next.debit_column = ''
        next.credit_column = ''
      } else if ((field === 'debit_column' || field === 'credit_column') && value) {
        next.amount_column = ''
      }
      return next
    })
    setValidation(null)
  }

  async function validateImport() {
    if (!file) return
    setBusy(true)
    setError(null)
    setValidation(null)
    try {
      setValidation(await validateCSV(file, mapping))
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : 'Unable to validate this CSV file.',
      )
    } finally {
      setBusy(false)
    }
  }

  async function confirmImport() {
    if (!file || !validation) return
    setBusy(true)
    setError(null)
    try {
      const imported = await commitCSV(file, mapping)
      setSuccess(
        `Imported ${imported.imported_count} transaction${imported.imported_count === 1 ? '' : 's'}; skipped ${imported.duplicate_count} duplicate${imported.duplicate_count === 1 ? '' : 's'} and ${imported.invalid_count} invalid row${imported.invalid_count === 1 ? '' : 's'}.`,
      )
      setImportOpen(false)
      setFile(null)
      setInspection(null)
      setValidation(null)
      if (page !== 1) setPage(1)
      else await refresh()
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : 'Unable to import these transactions.',
      )
    } finally {
      setBusy(false)
    }
  }

  function changePage(nextPage: number) {
    setPage(Math.max(1, nextPage))
  }

  const transactions = result?.items ?? []
  const total = result?.total ?? 0
  const pageCount = result?.pages ?? 0
  const directionCategories = categories.filter(
    (category) =>
      category.category_type === draft.direction ||
      category.category_type === 'both',
  )

  return (
    <div>
      <PageHeader
        eyebrow="Your activity"
        title="Transactions"
        description="Review, search and manage transactions recorded in your WealthIQ account."
      />

      <div className="mb-5 grid grid-cols-1 gap-3 sm:grid-cols-3">
        <SummaryTile label="Transactions" value={String(total)} />
        <SummaryTile label={`Money in · ${currencyFilter || 'currency'}`} value={formatCurrency(Number(result?.income_total ?? 0), currencyFilter || 'INR')} tone="green" />
        <SummaryTile label={`Money out · ${currencyFilter || 'currency'}`} value={formatCurrency(Number(result?.expense_total ?? 0), currencyFilter || 'INR')} tone="coral" />
      </div>

      {error && (
        <p role="alert" className="mb-4 rounded-xl border border-[#f1d8d2] bg-[#fff7f5] px-4 py-3 text-xs text-[#a64e43]">
          {error}
        </p>
      )}
      {success && (
        <div role="status" className="mb-4 flex items-center justify-between gap-3 rounded-xl border border-[#dcebe0] bg-[#f1f7f2] px-4 py-3 text-xs text-[#397456]">
          {success}
          <button type="button" aria-label="Dismiss message" onClick={() => setSuccess(null)}><X size={14} /></button>
        </div>
      )}

      <ChartCard
        title="All transactions"
        description="Records entered manually or imported from a CSV file"
        action={
          <div className="flex flex-wrap justify-end gap-2">
            <button
              type="button"
              onClick={() => {
                setError(null)
                setSuccess(null)
                setImportOpen(true)
              }}
              className="inline-flex items-center gap-1.5 rounded-lg border border-[#e1e6e0] bg-white px-3 py-2 text-[11px] font-semibold text-[#4c6256] hover:bg-[#f5f7f4]"
            >
              <FileUp size={14} aria-hidden="true" />
              Import CSV
            </button>
            <button
              type="button"
              onClick={startCreate}
              disabled={!accounts.some((account) => account.is_active)}
              className="inline-flex items-center gap-1.5 rounded-lg bg-[#16734f] px-3 py-2 text-[11px] font-semibold text-white hover:bg-[#105d3f] disabled:cursor-not-allowed disabled:opacity-50"
            >
              <Plus size={14} aria-hidden="true" />
              Add transaction
            </button>
          </div>
        }
        bodyClassName="pt-3"
      >
        <div className="mb-4 grid grid-cols-1 gap-2 border-b border-[#edf0eb] pb-4 sm:grid-cols-2 lg:grid-cols-4">
          <label className="sm:col-span-2">
            <span className="sr-only">Search transactions</span>
            <input
              type="search"
              value={query}
              onChange={(event) => {
                onQueryChange(event.target.value)
                setPage(1)
              }}
              placeholder="Search merchant, description or notes"
              className="w-full rounded-lg border border-[#e7e9e4] bg-white px-3 py-2 text-xs outline-none focus:border-[#9dbfac] focus:ring-2 focus:ring-[#e5f0e9]"
            />
          </label>
          <FilterSelect label="Account" value={accountFilter} onChange={(value) => {
            setAccountFilter(value)
            const selectedAccount = accounts.find((account) => account.id === value)
            if (selectedAccount) setCurrencyFilter(selectedAccount.currency)
            setPage(1)
          }}>
            <option value="">All accounts</option>
            {accounts.map((account) => <option key={account.id} value={account.id}>{account.display_name}</option>)}
          </FilterSelect>
          <FilterSelect label="Currency" value={currencyFilter} onChange={(value) => { setCurrencyFilter(value); setPage(1) }}>
            {!accounts.some((account) => account.currency === 'INR') && accounts.length === 0 && <option value="INR">INR</option>}
            {[...new Set(accounts.map((account) => account.currency))].map((currency) => <option key={currency} value={currency}>{currency}</option>)}
          </FilterSelect>
          <FilterSelect label="Category" value={categoryFilter} onChange={(value) => { setCategoryFilter(value); setPage(1) }}>
            <option value="">All categories</option>
            {categories.map((category) => <option key={category.id} value={category.id}>{category.name}</option>)}
          </FilterSelect>
          <FilterSelect label="Type" value={direction} onChange={(value) => { setDirection(value as Direction | ''); setPage(1) }}>
            <option value="">All types</option>
            <option value="income">Money in</option>
            <option value="expense">Money out</option>
          </FilterSelect>
          <FilterSelect label="Review" value={reviewFilter} onChange={(value) => { setReviewFilter(value as '' | 'review' | 'confident'); setPage(1) }}>
            <option value="">All</option>
            <option value="review">Needs review</option>
            <option value="confident">Reviewed or confident</option>
          </FilterSelect>
          <label className="flex items-center gap-2 rounded-lg border border-[#e7e9e4] bg-white px-2.5 py-1.5">
            <span className="shrink-0 text-[10px] text-slate-400">From</span>
            <input type="date" value={dateFrom} onChange={(event) => { setDateFrom(event.target.value); setPage(1) }} className="min-w-0 w-full bg-transparent text-[11px] outline-none" />
          </label>
          <label className="flex items-center gap-2 rounded-lg border border-[#e7e9e4] bg-white px-2.5 py-1.5">
            <span className="shrink-0 text-[10px] text-slate-400">To</span>
            <input type="date" value={dateTo} onChange={(event) => { setDateTo(event.target.value); setPage(1) }} className="min-w-0 w-full bg-transparent text-[11px] outline-none" />
          </label>
          <div className="flex gap-2">
            <FilterSelect label="Sort by" value={sortBy} onChange={(value) => setSortBy(value as 'date' | 'amount')}>
              <option value="date">Date</option>
              <option value="amount">Amount</option>
            </FilterSelect>
            <button
              type="button"
              onClick={() => setSortOrder((current) => current === 'desc' ? 'asc' : 'desc')}
              aria-label={`Sort ${sortOrder === 'desc' ? 'ascending' : 'descending'}`}
              className="flex h-9 w-10 shrink-0 items-center justify-center self-end rounded-lg border border-[#e7e9e4] bg-white text-slate-500 hover:bg-[#f5f7f4]"
            >
              {sortOrder === 'desc' ? <ArrowDown size={14} /> : <ArrowUp size={14} />}
            </button>
          </div>
        </div>

        {loading ? (
          <LoadingState label="Loading transactions" rows={4} />
        ) : transactions.length === 0 ? (
          <EmptyState
            title={total === 0 ? 'No transactions yet' : 'No matching transactions'}
            description={total === 0 ? 'Add a transaction or import a CSV statement to start tracking activity.' : 'Try adjusting your search or filters.'}
            actionLabel={total > 0 ? 'Clear filters' : undefined}
            onAction={total > 0 ? () => {
              onQueryChange('')
              setDirection('')
              setReviewFilter('')
              setAccountFilter('')
              setCategoryFilter('')
              setDateFrom('')
              setDateTo('')
              setPage(1)
            } : undefined}
          />
        ) : (
          <TransactionRows
            transactions={transactions}
            busy={busy}
            onView={setDetail}
            onEdit={startEdit}
            onDelete={(transaction) => void removeTransaction(transaction)}
          />
        )}

        {!loading && total > 0 && (
          <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-[#edf0eb] pt-3">
            <p className="text-[11px] text-slate-500">
              Showing {(page - 1) * pageSize + 1}–{Math.min(page * pageSize, total)} of {total}
            </p>
            <div className="flex items-center gap-2">
              <button type="button" onClick={() => changePage(page - 1)} disabled={page <= 1} className="flex h-8 items-center gap-1 rounded-lg border border-[#e7e9e4] px-2.5 text-[11px] text-slate-600 disabled:opacity-40">
                <ChevronLeft size={14} /> Previous
              </button>
              <span className="text-[11px] text-slate-500">Page {page} of {pageCount}</span>
              <button type="button" onClick={() => changePage(page + 1)} disabled={page >= pageCount} className="flex h-8 items-center gap-1 rounded-lg border border-[#e7e9e4] px-2.5 text-[11px] text-slate-600 disabled:opacity-40">
                Next <ChevronRight size={14} />
              </button>
            </div>
          </div>
        )}
      </ChartCard>

      {formOpen && (
        <Dialog title={editing ? 'Edit transaction' : 'Add transaction'} onClose={() => setFormOpen(false)}>
          <form onSubmit={(event) => void saveTransaction(event)} className="space-y-3">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Field label="Type">
                <select value={draft.direction} onChange={(event) => setDraft({ ...draft, direction: event.target.value as Direction, category_id: null })}>
                  <option value="expense">Expense</option>
                  <option value="income">Income</option>
                </select>
              </Field>
              <Field label="Account">
                <select required value={draft.account_id} onChange={(event) => setDraft({ ...draft, account_id: event.target.value })}>
                  <option value="">Choose account</option>
                  {accounts.filter((account) => account.is_active).map((account) => <option key={account.id} value={account.id}>{account.display_name}</option>)}
                </select>
              </Field>
            </div>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Field label="Amount">
                <input required type="number" min="0.01" step="0.01" value={draft.amount} onChange={(event) => setDraft({ ...draft, amount: event.target.value })} />
              </Field>
              <Field label="Date and time">
                <input required type="datetime-local" value={draft.occurred_at} onChange={(event) => setDraft({ ...draft, occurred_at: event.target.value })} />
              </Field>
            </div>
            <Field label="Description">
              <input required maxLength={160} value={draft.description} onChange={(event) => setDraft({ ...draft, description: event.target.value })} />
            </Field>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Field label="Merchant">
                <input maxLength={120} value={draft.merchant ?? ''} onChange={(event) => setDraft({ ...draft, merchant: event.target.value })} />
              </Field>
              <Field label="Category">
                <select value={draft.category_id ?? ''} onChange={(event) => {
                  if (event.target.value === '__new_category__') {
                    setDraft({ ...draft, category_id: null })
                    setNewCategoryName('')
                    setCreatingCategory(true)
                  } else {
                    setDraft({ ...draft, category_id: event.target.value || null })
                    setNewCategoryName('')
                    setCreatingCategory(false)
                  }
                }}>
                  <option value="">Uncategorized</option>
                  {directionCategories.map((category) => <option key={category.id} value={category.id}>{category.name}</option>)}
                  <option value="__new_category__">+ Create category…</option>
                </select>
              </Field>
            </div>
            {creatingCategory && (
              <Field label="New category name">
                <input required maxLength={80} value={newCategoryName} onChange={(event) => setNewCategoryName(event.target.value)} />
              </Field>
            )}
            <Field label="Notes">
              <textarea rows={3} maxLength={1000} value={draft.notes ?? ''} onChange={(event) => setDraft({ ...draft, notes: event.target.value })} />
            </Field>
            <label className="flex items-center gap-2 text-xs text-slate-600">
              <input type="checkbox" checked={draft.is_recurring} onChange={(event) => setDraft({ ...draft, is_recurring: event.target.checked })} className="accent-[#16734f]" />
              This is a recurring transaction
            </label>
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setFormOpen(false)} className="rounded-lg px-3 py-2 text-xs font-medium text-slate-600 hover:bg-[#f4f6f3]">Cancel</button>
              <button type="submit" disabled={busy || !accounts.some((account) => account.is_active)} className="rounded-lg bg-[#16734f] px-4 py-2 text-xs font-semibold text-white hover:bg-[#105d3f] disabled:opacity-60">
                {busy ? 'Saving…' : editing ? 'Save changes' : 'Add transaction'}
              </button>
            </div>
          </form>
        </Dialog>
      )}

      {importOpen && (
        <Dialog title="Import transactions from CSV" onClose={() => {
          if (!busy) {
            setImportOpen(false)
            setFile(null)
            setInspection(null)
            setValidation(null)
          }
        }} wide>
          <div className="space-y-4">
            <label className="block rounded-xl border border-dashed border-[#d7dfd7] bg-[#fafbf9] p-4 text-center">
              <FileUp size={20} className="mx-auto text-[#668273]" aria-hidden="true" />
              <span className="mt-2 block text-xs font-semibold text-[#304339]">Choose a bank statement CSV</span>
              <span className="mt-1 block text-[10px] text-slate-400">Up to 5 MB and 5,000 rows. File contents stay in this request.</span>
              <input type="file" accept=".csv,text/csv" className="mt-3 block w-full text-[11px] text-slate-500 file:mr-3 file:rounded-lg file:border-0 file:bg-[#eaf4ed] file:px-3 file:py-2 file:text-[11px] file:font-semibold file:text-[#16734f]" onChange={(event) => void selectFile(event.target.files?.[0])} />
            </label>

            {inspecting && <LoadingState label="Reading CSV headers and preview" rows={2} />}
            {inspection && (
              <>
                <div className="rounded-lg bg-[#f5f7f4] px-3 py-2 text-[11px] text-slate-600">
                  Found {inspection.columns.length} columns and {inspection.row_count} data rows · delimiter: {inspection.delimiter === '\t' ? 'tab' : inspection.delimiter}
                </div>
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <CSVColumnSelect label="Date column *" value={mapping.date_column} columns={inspection.columns} onChange={(value) => updateMapping('date_column', value)} required />
                  <CSVColumnSelect label="Description column *" value={mapping.description_column} columns={inspection.columns} onChange={(value) => updateMapping('description_column', value)} required />
                  <CSVColumnSelect label="Amount column (or debit/credit)" value={mapping.amount_column ?? ''} columns={inspection.columns} onChange={(value) => updateMapping('amount_column', value)} optional />
                  <CSVColumnSelect label="Debit column (optional)" value={mapping.debit_column ?? ''} columns={inspection.columns} onChange={(value) => updateMapping('debit_column', value)} optional />
                  <CSVColumnSelect label="Credit column (optional)" value={mapping.credit_column ?? ''} columns={inspection.columns} onChange={(value) => updateMapping('credit_column', value)} optional />
                  <CSVColumnSelect label="Transaction type (optional)" value={mapping.type_column ?? ''} columns={inspection.columns} onChange={(value) => updateMapping('type_column', value)} optional />
                  <CSVColumnSelect label="Merchant (optional)" value={mapping.merchant_column ?? ''} columns={inspection.columns} onChange={(value) => updateMapping('merchant_column', value)} optional />
                  <CSVColumnSelect label="Category (optional)" value={mapping.category_column ?? ''} columns={inspection.columns} onChange={(value) => updateMapping('category_column', value)} optional />
                  <CSVColumnSelect label="Notes (optional)" value={mapping.notes_column ?? ''} columns={inspection.columns} onChange={(value) => updateMapping('notes_column', value)} optional />
                  <CSVColumnSelect label="Recurring flag (optional)" value={mapping.recurring_column ?? ''} columns={inspection.columns} onChange={(value) => updateMapping('recurring_column', value)} optional />
                  <Field label="Import into account">
                    <select required value={mapping.account_id} onChange={(event) => updateMapping('account_id', event.target.value)}>
                      <option value="">Choose account</option>
                      {accounts.filter((account) => account.is_active).map((account) => <option key={account.id} value={account.id}>{account.display_name}</option>)}
                    </select>
                  </Field>
                  <Field label="Date format">
                    <select value={mapping.date_order} onChange={(event) => updateMapping('date_order', event.target.value)}>
                      <option value="auto">Detect automatically</option>
                      <option value="day_first">Day first (DD/MM/YYYY)</option>
                      <option value="month_first">Month first (MM/DD/YYYY)</option>
                      <option value="iso">ISO (YYYY-MM-DD)</option>
                    </select>
                  </Field>
                </div>
                <div className="overflow-x-auto rounded-lg border border-[#edf0eb]">
                  <table className="w-full min-w-[420px] text-left text-[10px]">
                    <thead className="bg-[#f7f8f6] text-slate-500">
                      <tr><th className="px-3 py-2">Row</th>{inspection.columns.slice(0, 4).map((column) => <th key={column} className="px-3 py-2">{column}</th>)}</tr>
                    </thead>
                    <tbody className="divide-y divide-[#edf0eb]">
                      {inspection.sample_rows.map((row) => (
                        <tr key={row.row_number}><td className="px-3 py-2 text-slate-400">{row.row_number}</td>{inspection.columns.slice(0, 4).map((column) => <td key={column} className="max-w-40 truncate px-3 py-2 text-slate-600">{row.values[column]}</td>)}</tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <div className="flex flex-wrap justify-end gap-2">
                  <button type="button" onClick={() => void validateImport()} disabled={busy || !file || !mapping.account_id || !mapping.date_column || !mapping.description_column || (!mapping.amount_column && !mapping.debit_column && !mapping.credit_column)} className="rounded-lg border border-[#d9e3da] bg-white px-4 py-2 text-xs font-semibold text-[#477258] hover:bg-[#f1f6f1] disabled:opacity-50">
                    {busy && !validation ? 'Validating…' : 'Validate rows'}
                  </button>
                </div>
              </>
            )}

            {validation && (
              <section className="space-y-3 border-t border-[#edf0eb] pt-4">
                <div className="grid grid-cols-3 gap-2">
                  <ImportCount label="Ready" count={validation.valid_count} tone="green" />
                  <ImportCount label="Duplicates" count={validation.duplicate_count} />
                  <ImportCount label="Invalid" count={validation.invalid_count} tone="coral" />
                </div>
                {validation.valid_preview.length > 0 && (
                  <div className="max-h-44 overflow-y-auto rounded-lg border border-[#edf0eb]">
                    {validation.valid_preview.map((row) => (
                      <div key={row.row_number} className="flex items-center justify-between gap-3 border-b border-[#f0f2ee] px-3 py-2 text-[10px] last:border-0">
                        <span className="min-w-0 truncate text-slate-600">Row {row.row_number} · {row.description} · {row.direction}</span>
                        <span className="shrink-0 font-semibold text-[#2c3b34]">{formatCurrency(Number(row.amount))}</span>
                      </div>
                    ))}
                    {validation.valid_count > validation.valid_preview.length && (
                      <p className="px-3 py-2 text-[10px] text-slate-400">Showing first 100 valid rows.</p>
                    )}
                  </div>
                )}
                {validation.invalid_rows.length > 0 && (
                  <IssueList title="Invalid rows" rows={validation.invalid_rows} />
                )}
                {validation.duplicate_rows.length > 0 && (
                  <IssueList title="Duplicates skipped" rows={validation.duplicate_rows} />
                )}
                <div className="flex justify-end">
                  <button type="button" onClick={() => void confirmImport()} disabled={busy || validation.valid_count === 0} className="rounded-lg bg-[#16734f] px-4 py-2 text-xs font-semibold text-white hover:bg-[#105d3f] disabled:opacity-50">
                    {busy ? 'Importing…' : `Import ${validation.valid_count} valid`}
                  </button>
                </div>
              </section>
            )}
          </div>
        </Dialog>
      )}

      {detail && (
        <Dialog title={detail.description} onClose={() => setDetail(null)}>
          <div className="space-y-3 text-xs">
            <DetailLine label="Amount" value={`${detail.direction === 'income' ? '+' : '−'}${formatCurrency(Number(detail.amount), detail.currency)}`} />
            <DetailLine label="Type" value={detail.direction === 'income' ? 'Income' : 'Expense'} />
            <DetailLine label="Account" value={detail.account_name} />
            <DetailLine label="Category" value={detail.category_name ?? 'Uncategorized'} />
            <DetailLine
              label="Categorization"
              value={`${categorizationLabel(detail.categorization_source)}${
                detail.categorization_source !== 'manual' && confidencePercent(detail.categorization_confidence) !== null
                  ? ` · ${confidencePercent(detail.categorization_confidence)}% confidence`
                  : ''
              }${detail.needs_review ? ' · Needs review' : ''}`}
            />
            {detail.categorization_reason && <DetailLine label="Why" value={detail.categorization_reason} />}
            <DetailLine label="Merchant" value={detail.merchant ?? 'Not specified'} />
            <DetailLine label="Date" value={new Date(detail.occurred_at).toLocaleString('en-IN')} />
            <DetailLine label="Source" value={detail.source === 'csv' ? 'CSV import' : detail.source === 'demo' || detail.source === 'demo_seed' ? 'Demo data' : detail.source === 'setu_sandbox' ? 'Sandbox mock data (Setu AA)' : 'Manual'} />
            <DetailLine label="Recurring" value={detail.is_recurring ? 'Yes' : 'No'} />
            {detail.notes && <DetailLine label="Notes" value={detail.notes} />}
          </div>
        </Dialog>
      )}
    </div>
  )
}

function TransactionRows({
  transactions,
  busy,
  onView,
  onEdit,
  onDelete,
}: {
  transactions: FinanceTransaction[]
  busy: boolean
  onView: (transaction: FinanceTransaction) => void
  onEdit: (transaction: FinanceTransaction) => void
  onDelete: (transaction: FinanceTransaction) => void
}) {
  return (
    <>
      <div className="hidden overflow-x-auto sm:block">
        <table className="w-full min-w-[760px] border-collapse text-left">
          <thead>
            <tr className="border-b border-[#edf0eb] text-[10px] font-medium uppercase tracking-[0.08em] text-slate-400">
              <th className="px-2 py-3">Transaction</th>
              <th className="px-2 py-3">Account · Category</th>
              <th className="px-2 py-3">Date</th>
              <th className="px-2 py-3 text-right">Amount</th>
              <th className="px-2 py-3 text-right">Actions</th>
            </tr>
          </thead>
          <tbody>
            {transactions.map((transaction) => (
              <tr key={transaction.id} className="border-b border-[#f0f2ee] last:border-0">
                <td className="max-w-64 px-2 py-3">
                  <button type="button" onClick={() => onView(transaction)} className="block max-w-full truncate text-left text-xs font-medium text-[#273831] hover:text-[#16845b]">{transaction.description}</button>
                  <p className="mt-1 truncate text-[10px] text-slate-400">{transaction.merchant ?? (transaction.source === 'csv' ? 'CSV import' : 'Manual entry')}</p>
                </td>
                <td className="px-2 py-3 text-[11px] text-slate-500">
                  <p>{transaction.account_name}</p>
                  <p className="mt-1">{transaction.category_name ?? 'Uncategorized'}</p>
                  <CategorizationNote transaction={transaction} />
                </td>
                <td className="px-2 py-3 text-[11px] text-slate-500">{new Date(transaction.occurred_at).toLocaleDateString('en-IN')}</td>
                <td className={`px-2 py-3 text-right text-xs font-semibold ${transaction.direction === 'income' ? 'text-[#16845b]' : 'text-[#c76559]'}`}>
                  {transaction.direction === 'income' ? '+' : '−'}{formatCurrency(Number(transaction.amount), transaction.currency)}
                </td>
                <td className="px-2 py-3">
                  <div className="flex justify-end gap-1">
                    <button type="button" title="Edit transaction" aria-label={`Edit ${transaction.description}`} onClick={() => onEdit(transaction)} disabled={busy} className="flex h-7 w-7 items-center justify-center rounded-lg text-slate-500 hover:bg-[#f4f6f3] disabled:opacity-40"><Pencil size={13} /></button>
                    <button type="button" title="Delete transaction" aria-label={`Delete ${transaction.description}`} onClick={() => onDelete(transaction)} disabled={busy} className="flex h-7 w-7 items-center justify-center rounded-lg text-[#b45a50] hover:bg-[#fff5f2] disabled:opacity-40"><Trash2 size={13} /></button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <ul className="divide-y divide-[#f0f2ee] sm:hidden">
        {transactions.map((transaction) => (
          <li key={transaction.id} className="py-3">
            <div className="flex items-start justify-between gap-3">
              <button type="button" onClick={() => onView(transaction)} className="min-w-0 text-left">
                <span className="block truncate text-xs font-semibold text-[#273831]">{transaction.description}</span>
                <span className="mt-1 block truncate text-[10px] text-slate-400">{transaction.account_name} · {transaction.category_name ?? 'Uncategorized'}</span>
                <CategorizationNote transaction={transaction} compact />
                <span className="mt-1 block text-[10px] text-slate-400">{new Date(transaction.occurred_at).toLocaleDateString('en-IN')}</span>
              </button>
              <div className="shrink-0 text-right">
                <p className={`text-xs font-semibold ${transaction.direction === 'income' ? 'text-[#16845b]' : 'text-[#c76559]'}`}>
                  {transaction.direction === 'income' ? '+' : '−'}{formatCurrency(Number(transaction.amount), transaction.currency)}
                </p>
                <div className="mt-2 flex justify-end gap-1">
                  <button type="button" aria-label={`Edit ${transaction.description}`} onClick={() => onEdit(transaction)} disabled={busy} className="flex h-7 w-7 items-center justify-center rounded-lg text-slate-500 hover:bg-[#f4f6f3]"><Pencil size={13} /></button>
                  <button type="button" aria-label={`Delete ${transaction.description}`} onClick={() => onDelete(transaction)} disabled={busy} className="flex h-7 w-7 items-center justify-center rounded-lg text-[#b45a50] hover:bg-[#fff5f2]"><Trash2 size={13} /></button>
                </div>
              </div>
            </div>
          </li>
        ))}
      </ul>
    </>
  )
}

function CategorizationNote({
  transaction,
  compact = false,
}: {
  transaction: FinanceTransaction
  compact?: boolean
}) {
  const percent = confidencePercent(transaction.categorization_confidence)
  return (
    <span className="mt-1 block text-[10px] text-slate-400" title={transaction.categorization_reason ?? undefined}>
      {transaction.needs_review && (
        <span className="mr-1.5 inline-block rounded-full bg-[#faf2e5] px-2 py-0.5 font-medium text-[#a87330]">
          Needs review
        </span>
      )}
      {categorizationLabel(transaction.categorization_source)}
      {transaction.categorization_source !== 'manual' && percent !== null && ` · ${percent}%`}
      {!compact && transaction.categorization_reason && transaction.categorization_source !== 'manual' && (
        <span className="mt-0.5 block max-w-64 truncate">{transaction.categorization_reason}</span>
      )}
    </span>
  )
}

function Dialog({
  title,
  onClose,
  children,
  wide = false,
}: {
  title: string
  onClose: () => void
  children: ReactNode
  wide?: boolean
}) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-[#17241e]/35 p-4" role="presentation" onMouseDown={(event) => {
      if (event.target === event.currentTarget) onClose()
    }}>
      <section role="dialog" aria-modal="true" aria-label={title} className={`max-h-[92vh] w-full overflow-y-auto rounded-2xl border border-[#e7e9e4] bg-white p-5 shadow-[0_16px_48px_rgba(27,39,35,0.2)] sm:p-6 ${wide ? 'max-w-3xl' : 'max-w-lg'}`}>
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

function FilterSelect({
  label,
  value,
  onChange,
  children,
}: {
  label: string
  value: string
  onChange: (value: string) => void
  children: ReactNode
}) {
  return (
    <label className="block min-w-0 flex-1 text-[10px] text-slate-400">
      <span className="sr-only">{label}</span>
      <select value={value} onChange={(event) => onChange(event.target.value)} aria-label={label} className="h-9 w-full rounded-lg border border-[#e7e9e4] bg-white px-2.5 text-[11px] text-slate-600 outline-none focus:border-[#9dbfac]">
        {children}
      </select>
    </label>
  )
}

function CSVColumnSelect({
  label,
  value,
  columns,
  onChange,
  optional = false,
  required = false,
}: {
  label: string
  value: string
  columns: string[]
  onChange: (value: string) => void
  optional?: boolean
  required?: boolean
}) {
  return (
    <Field label={label}>
      <select value={value} required={required} onChange={(event) => onChange(event.target.value)}>
        {optional && <option value="">Not mapped</option>}
        {!optional && <option value="">Choose column</option>}
        {columns.map((column) => <option key={column} value={column}>{column}</option>)}
      </select>
    </Field>
  )
}

function SummaryTile({
  label,
  value,
  tone = 'default',
}: {
  label: string
  value: string
  tone?: 'default' | 'green' | 'coral'
}) {
  const valueColor = tone === 'green' ? 'text-[#16845b]' : tone === 'coral' ? 'text-[#c76559]' : 'text-[#25372f]'
  return (
    <div className="rounded-2xl border border-[#e7e9e4] bg-white p-4">
      <p className="text-[11px] font-medium text-slate-500">{label}</p>
      <p className={`mt-2 text-lg font-semibold tracking-tight ${valueColor}`}>{value}</p>
    </div>
  )
}

function ImportCount({
  label,
  count,
  tone = 'default',
}: {
  label: string
  count: number
  tone?: 'default' | 'green' | 'coral'
}) {
  const toneClass = tone === 'green' ? 'text-[#16845b]' : tone === 'coral' ? 'text-[#c76559]' : 'text-slate-600'
  return (
    <div className="rounded-lg border border-[#edf0eb] bg-[#fafbf9] px-3 py-2">
      <p className="text-[10px] text-slate-400">{label}</p>
      <p className={`mt-0.5 text-sm font-semibold ${toneClass}`}>{count}</p>
    </div>
  )
}

function IssueList({ title, rows }: { title: string; rows: CSVValidationResponse['invalid_rows'] }) {
  return (
    <details className="rounded-lg border border-[#edf0eb]">
      <summary className="cursor-pointer px-3 py-2 text-[11px] font-semibold text-slate-600">{title} ({rows.length})</summary>
      <ul className="max-h-36 divide-y divide-[#edf0eb] overflow-y-auto px-3">
        {rows.map((row) => <li key={row.row_number} className="py-2 text-[10px] text-slate-500">Row {row.row_number}: {row.reason}</li>)}
      </ul>
    </details>
  )
}

function DetailLine({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex justify-between gap-4 border-b border-[#f0f2ee] pb-2 last:border-0">
      <span className="shrink-0 text-slate-400">{label}</span>
      <span className="min-w-0 break-words text-right font-medium text-[#34443b]">{value}</span>
    </div>
  )
}
