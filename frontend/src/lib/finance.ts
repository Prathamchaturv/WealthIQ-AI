import { ApiError } from './auth'

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000')
  .replace(/\/+$/, '')

export type AccountType =
  | 'savings'
  | 'current'
  | 'cash'
  | 'credit_card'
  | 'wallet'
  | 'other'

export type Direction = 'income' | 'expense'
export type CategoryType = Direction | 'both'
export type RecurrenceFrequency = 'weekly' | 'monthly' | 'quarterly' | 'yearly'

export type FinanceAccount = {
  id: string
  display_name: string
  institution_name: string
  account_type: AccountType
  currency: string
  opening_balance: string
  current_balance: string
  is_active: boolean
  created_at: string
}

export type FinanceCategory = {
  id: string
  name: string
  category_type: CategoryType
  color: string | null
}

export type FinanceTransaction = {
  id: string
  account_id: string
  account_name: string
  category_id: string | null
  category_name: string | null
  amount: string
  currency: string
  direction: Direction
  description: string
  merchant: string | null
  notes: string | null
  source: string
  is_recurring: boolean
  categorization_source: 'rule' | 'model' | 'manual' | 'fallback' | 'legacy' | 'demo'
  categorization_confidence: string | null
  occurred_at: string
  created_at: string
}

export type TransactionPageResponse = {
  items: FinanceTransaction[]
  total: number
  page: number
  page_size: number
  pages: number
  income_total: string
  expense_total: string
  currency_totals: {
    currency: string
    income_total: string
    expense_total: string
  }[]
}

export type DashboardSummary = {
  currency: string
  currencies: string[]
  month_label: string
  period_label: string
  total_balance: string
  monthly_income: string
  monthly_expenses: string
  savings_rate: string
  cash_flow: { month: string; income: string; expenses: string }[]
  expense_categories: { name: string; amount: string; color: string }[]
  recent_transactions: FinanceTransaction[]
  budget_progress: {
    category: string
    spent: string
    limit: string
    color: string
    percentage_used: string
    warning_level: 'normal' | 'approaching' | 'exceeded'
  }[]
  upcoming_bills: {
    name: string
    amount: string
    currency: string
    frequency: RecurrenceFrequency
    due_date: string
  }[]
  savings_goals: {
    name: string
    target_amount: string
    current_amount: string
    currency: string
    target_date: string | null
    estimated_completion_date: string | null
  }[]
  monthly_recurring_total: string
  demo_mode: boolean
}

export type ForecastHorizon = '30d' | '3m' | '6m' | '12m'

export type CashFlowForecastPoint = {
  period_start: string
  period_label: string
  income: string
  expenses: string
  net_cash_flow: string
  ending_balance: string | null
}

export type CashFlowForecast = {
  currency: string
  available_currencies: string[]
  horizon: ForecastHorizon
  granularity: 'day' | 'month'
  method:
    | 'weekday_average'
    | 'daily_moving_average'
    | 'monthly_average'
    | 'monthly_daily_baseline'
  method_label: string
  explanation: string
  data_sufficiency: 'limited' | 'adequate'
  data_sufficiency_warning: string | null
  history_days: number
  transaction_count: number
  historical: CashFlowForecastPoint[]
  forecast: CashFlowForecastPoint[]
  current_balance: string
  expected_income: string
  expected_expenses: string
  expected_net_cash_flow: string
  projected_ending_balance: string
}

export type FinancialInsight = {
  id: string
  title: string
  description: string
  insight_type:
    | 'spending_trend'
    | 'budget_warning'
    | 'bill_risk'
    | 'cash_flow'
    | 'savings_opportunity'
    | 'goal_pacing'
    | 'subscription_review'
  severity: 'low' | 'medium' | 'high'
  supporting_data: Record<string, string | number>
  suggested_action: string
  created_at: string
  currency: string
}

export type FinanceNotification = {
  id: string
  title: string
  message: string
  notification_type: 'info' | 'warning' | 'success'
  is_read: boolean
  created_at: string
  related_page: 'transactions' | 'budgets' | 'bills' | 'forecasts' | 'goals' | 'insights' | null
}

export type NotificationList = {
  items: FinanceNotification[]
  unread_count: number
}

export type ProviderCatalogItem = {
  provider_id: string
  display_name: string
  mode: 'file_import' | 'sandbox'
  available: boolean
  bank_connection: boolean
  description: string
}

export type ProviderCatalog = {
  providers: ProviderCatalogItem[]
  real_provider_available: boolean
  real_provider_note: string
}

export type ProviderConnection = {
  id: string
  provider_id: string
  display_name: string
  connection_mode: 'sandbox' | 'live'
  status: 'pending' | 'active' | 'disconnected'
  created_at: string
  last_synced_at: string | null
  disconnected_at: string | null
  account_count: number
}

export type ProviderSyncResult = {
  connection: ProviderConnection
  imported_count: number
  duplicate_count: number
}

export type FinanceBudget = {
  id: string
  category_id: string
  category_name: string
  amount: string
  currency: string
  spent: string
  remaining: string
  percentage_used: string
  warning_level: 'normal' | 'approaching' | 'exceeded'
  period_start: string
  period_end: string
}

export type BudgetPayload = {
  category_id: string
  amount: string
  currency: string
}

export type FinanceBill = {
  id: string
  category_id: string | null
  category_name: string | null
  name: string
  amount: string
  currency: string
  frequency: RecurrenceFrequency
  due_date: string
  last_paid_at: string | null
  is_active: boolean
}

export type RecurringCandidate = {
  merchant: string
  amount: string
  currency: string
  frequency: RecurrenceFrequency
  next_due_date: string
  occurrence_count: number
  confidence: string
  category_id: string | null
  category_name: string | null
}

export type RecurringBillPayload = {
  category_id: string | null
  name: string
  amount: string
  currency: string
  frequency: RecurrenceFrequency
  due_date: string
}

export type FinanceSavingsGoal = {
  id: string
  name: string
  target_amount: string
  current_amount: string
  currency: string
  target_date: string | null
  estimated_completion_date: string | null
  progress_percentage: string
  contribution_count: number
  created_at: string
}

export type SavingsGoalPayload = {
  name: string
  target_amount: string
  current_amount: string
  currency: string
  target_date: string | null
}

export type SavingsContribution = {
  id: string
  amount: string
  note: string | null
  contributed_at: string
}

export type CSVInspectResponse = {
  columns: string[]
  sample_rows: { row_number: number; values: Record<string, string> }[]
  row_count: number
  delimiter: string
}

export type CSVRowIssue = {
  row_number: number
  reason: string
  values: Record<string, string>
}

export type CSVValidationResponse = {
  row_count: number
  valid_count: number
  duplicate_count: number
  invalid_count: number
  valid_preview: {
    row_number: number
    occurred_at: string
    description: string
    merchant: string | null
    amount: string
    direction: Direction
    category: string | null
    notes: string | null
  }[]
  duplicate_rows: CSVRowIssue[]
  invalid_rows: CSVRowIssue[]
}

export type CSVMapping = {
  date_column: string
  description_column: string
  amount_column?: string
  account_id: string
  type_column?: string
  debit_column?: string
  credit_column?: string
  merchant_column?: string
  category_column?: string
  notes_column?: string
  recurring_column?: string
  date_order: 'auto' | 'day_first' | 'month_first' | 'iso'
}

type RequestOptions = Omit<RequestInit, 'body'> & {
  body?: BodyInit | object | null
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers = new Headers(options.headers)
  let body: BodyInit | undefined
  if (options.body instanceof FormData) {
    body = options.body
  } else if (
    options.body !== undefined &&
    options.body !== null &&
    typeof options.body === 'object' &&
    !(options.body instanceof Blob)
  ) {
    headers.set('Content-Type', 'application/json')
    body = JSON.stringify(options.body)
  } else {
    body = options.body ?? undefined
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers,
    body,
    credentials: 'include',
  })
  if (response.status === 204) {
    if (!response.ok) throw new ApiError('The request could not be completed.', response.status)
    return undefined as T
  }

  let data: unknown
  try {
    data = await response.json()
  } catch {
    throw new ApiError('The server returned an unreadable response.', response.status)
  }
  if (!response.ok) {
    const detail =
      typeof data === 'object' &&
      data !== null &&
      'detail' in data &&
      typeof data.detail === 'string'
        ? data.detail
        : 'The request could not be completed. Please try again.'
    throw new ApiError(detail, response.status)
  }
  return data as T
}

export type AccountPayload = {
  display_name: string
  institution_name: string
  account_type: AccountType
  opening_balance: string
  currency: string
}

export type TransactionPayload = {
  account_id: string
  category_id: string | null
  amount: string
  direction: Direction
  description: string
  merchant: string | null
  notes: string | null
  occurred_at: string
  is_recurring: boolean
}

export type TransactionFilters = {
  search?: string
  account_id?: string
  category_id?: string
  currency?: string
  direction?: Direction | ''
  date_from?: string
  date_to?: string
  sort_by?: 'date' | 'amount'
  sort_order?: 'asc' | 'desc'
  page?: number
  page_size?: number
}

export async function getAccounts(): Promise<FinanceAccount[]> {
  return request('/api/accounts')
}

export async function getAccount(id: string): Promise<FinanceAccount & {
  transactions: FinanceTransaction[]
}> {
  return request(`/api/accounts/${encodeURIComponent(id)}`)
}

export async function createAccount(payload: AccountPayload): Promise<FinanceAccount> {
  return request('/api/accounts', { method: 'POST', body: payload })
}

export async function updateAccount(
  id: string,
  payload: Partial<AccountPayload>,
): Promise<FinanceAccount> {
  return request(`/api/accounts/${encodeURIComponent(id)}`, {
    method: 'PATCH',
    body: payload,
  })
}

export async function deleteAccount(id: string): Promise<void> {
  return request(`/api/accounts/${encodeURIComponent(id)}`, { method: 'DELETE' })
}

export async function getCategories(
  categoryType?: Direction,
): Promise<FinanceCategory[]> {
  const query = categoryType ? `?category_type=${categoryType}` : ''
  return request(`/api/categories${query}`)
}

export async function createCategory(payload: {
  name: string
  category_type: Direction
}): Promise<FinanceCategory> {
  return request('/api/categories', { method: 'POST', body: payload })
}

export async function predictCategory(payload: {
  merchant: string | null
  description: string
  direction: Direction
}): Promise<{
  category_name: string
  category_type: CategoryType
  confidence: string
  source: 'rule' | 'model' | 'fallback'
}> {
  return request('/api/categorization/predict', { method: 'POST', body: payload })
}

export async function getTransactions(
  filters: TransactionFilters,
): Promise<TransactionPageResponse> {
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(filters)) {
    if (value !== undefined && value !== '') params.set(key, String(value))
  }
  return request(`/api/transactions?${params.toString()}`)
}

export async function createTransaction(
  payload: TransactionPayload,
): Promise<FinanceTransaction> {
  return request('/api/transactions', { method: 'POST', body: payload })
}

export async function updateTransaction(
  id: string,
  payload: Partial<TransactionPayload>,
): Promise<FinanceTransaction> {
  return request(`/api/transactions/${encodeURIComponent(id)}`, {
    method: 'PATCH',
    body: payload,
  })
}

export async function deleteTransaction(id: string): Promise<void> {
  return request(`/api/transactions/${encodeURIComponent(id)}`, {
    method: 'DELETE',
  })
}

function createCSVForm(file: File, mapping?: CSVMapping): FormData {
  const form = new FormData()
  form.set('file', file)
  if (mapping) {
    for (const [key, value] of Object.entries(mapping)) {
      if (value) form.set(key, value)
    }
  }
  return form
}

export async function inspectCSV(file: File): Promise<CSVInspectResponse> {
  return request('/api/transactions/import/inspect', {
    method: 'POST',
    body: createCSVForm(file),
  })
}

export async function validateCSV(
  file: File,
  mapping: CSVMapping,
): Promise<CSVValidationResponse> {
  return request('/api/transactions/import/validate', {
    method: 'POST',
    body: createCSVForm(file, mapping),
  })
}

export async function commitCSV(
  file: File,
  mapping: CSVMapping,
): Promise<{ imported_count: number; duplicate_count: number; invalid_count: number }> {
  return request('/api/transactions/import/commit', {
    method: 'POST',
    body: createCSVForm(file, mapping),
  })
}

export async function getDashboardSummary(
  currency?: string,
  dateFrom?: string,
  dateTo?: string,
): Promise<DashboardSummary> {
  const params = new URLSearchParams()
  if (currency) params.set('currency', currency)
  if (dateFrom) params.set('date_from', dateFrom)
  if (dateTo) params.set('date_to', dateTo)
  const query = params.size ? `?${params.toString()}` : ''
  return request(`/api/dashboard/summary${query}`)
}

export async function getCashFlowForecast(
  horizon: ForecastHorizon,
  currency?: string,
): Promise<CashFlowForecast> {
  const params = new URLSearchParams({ horizon })
  if (currency) params.set('currency', currency)
  return request(`/api/forecasts/cash-flow?${params.toString()}`)
}

export async function getFinancialInsights(): Promise<FinancialInsight[]> {
  return request('/api/insights')
}

export async function getNotifications(limit = 30): Promise<NotificationList> {
  return request(`/api/notifications?limit=${limit}`)
}

export async function markNotificationRead(id: string): Promise<FinanceNotification> {
  return request(`/api/notifications/${encodeURIComponent(id)}/read`, {
    method: 'PATCH',
    body: {},
  })
}

export async function markAllNotificationsRead(): Promise<{ unread_count: number }> {
  return request('/api/notifications/read-all', { method: 'POST', body: {} })
}

export async function getProviderCatalog(): Promise<ProviderCatalog> {
  return request('/api/providers')
}

export async function getProviderConnections(): Promise<ProviderConnection[]> {
  return request('/api/providers/connections')
}

export async function connectDemoProvider(): Promise<ProviderSyncResult> {
  return request('/api/providers/demo-sandbox/connect', {
    method: 'POST',
    body: {},
  })
}

export async function refreshProviderConnection(
  id: string,
): Promise<ProviderSyncResult> {
  return request(`/api/providers/connections/${encodeURIComponent(id)}/refresh`, {
    method: 'POST',
    body: {},
  })
}

export async function disconnectProviderConnection(
  id: string,
): Promise<ProviderConnection> {
  return request(`/api/providers/connections/${encodeURIComponent(id)}/disconnect`, {
    method: 'POST',
    body: {},
  })
}

export async function getBudgets(currency?: string): Promise<FinanceBudget[]> {
  const query = currency ? `?currency=${encodeURIComponent(currency)}` : ''
  return request(`/api/budgets${query}`)
}

export async function createBudget(payload: BudgetPayload): Promise<FinanceBudget> {
  return request('/api/budgets', { method: 'POST', body: payload })
}

export async function updateBudget(
  id: string,
  payload: Partial<Pick<BudgetPayload, 'category_id' | 'amount'>>,
): Promise<FinanceBudget> {
  return request(`/api/budgets/${encodeURIComponent(id)}`, {
    method: 'PATCH',
    body: payload,
  })
}

export async function deleteBudget(id: string): Promise<void> {
  return request(`/api/budgets/${encodeURIComponent(id)}`, { method: 'DELETE' })
}

export async function getRecurringBills(currency?: string): Promise<FinanceBill[]> {
  const query = currency ? `?currency=${encodeURIComponent(currency)}` : ''
  return request(`/api/recurring-bills${query}`)
}

export async function getRecurringCandidates(): Promise<RecurringCandidate[]> {
  return request('/api/recurring-bills/detected')
}

export async function createRecurringBill(
  payload: RecurringBillPayload,
): Promise<FinanceBill> {
  return request('/api/recurring-bills', { method: 'POST', body: payload })
}

export async function updateRecurringBill(
  id: string,
  payload: Partial<RecurringBillPayload> & { is_active?: boolean },
): Promise<FinanceBill> {
  return request(`/api/recurring-bills/${encodeURIComponent(id)}`, {
    method: 'PATCH',
    body: payload,
  })
}

export async function markRecurringBillPaid(id: string): Promise<FinanceBill> {
  return request(`/api/recurring-bills/${encodeURIComponent(id)}/paid`, {
    method: 'POST',
    body: {},
  })
}

export async function deleteRecurringBill(id: string): Promise<void> {
  return request(`/api/recurring-bills/${encodeURIComponent(id)}`, {
    method: 'DELETE',
  })
}

export async function getSavingsGoals(currency?: string): Promise<FinanceSavingsGoal[]> {
  const query = currency ? `?currency=${encodeURIComponent(currency)}` : ''
  return request(`/api/savings-goals${query}`)
}

export async function createSavingsGoal(
  payload: SavingsGoalPayload,
): Promise<FinanceSavingsGoal> {
  return request('/api/savings-goals', { method: 'POST', body: payload })
}

export async function updateSavingsGoal(
  id: string,
  payload: Partial<Pick<SavingsGoalPayload, 'name' | 'target_amount' | 'target_date'>>,
): Promise<FinanceSavingsGoal> {
  return request(`/api/savings-goals/${encodeURIComponent(id)}`, {
    method: 'PATCH',
    body: payload,
  })
}

export async function addSavingsContribution(
  id: string,
  payload: { amount: string; note: string | null },
): Promise<FinanceSavingsGoal> {
  return request(`/api/savings-goals/${encodeURIComponent(id)}/contributions`, {
    method: 'POST',
    body: payload,
  })
}

export async function getSavingsContributions(id: string): Promise<SavingsContribution[]> {
  return request(`/api/savings-goals/${encodeURIComponent(id)}/contributions`)
}

export async function deleteSavingsGoal(id: string): Promise<void> {
  return request(`/api/savings-goals/${encodeURIComponent(id)}`, {
    method: 'DELETE',
  })
}

export async function getDemoDataStatus(): Promise<{
  eligible: boolean
  demo_data_loaded: boolean
}> {
  return request('/api/demo-data/status')
}

export async function loadDemoData(): Promise<{
  account_count: number
  transaction_count: number
  budget_count: number
  bill_count: number
  goal_count: number
  notification_count: number
}> {
  return request('/api/demo-data', { method: 'POST', body: {} })
}
