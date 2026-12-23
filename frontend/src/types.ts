export type PageId =
  | 'overview'
  | 'transactions'
  | 'review'
  | 'accuracy'
  | 'accounts'
  | 'connect'
  | 'budgets'
  | 'bills'
  | 'forecasts'
  | 'twin'
  | 'goals'
  | 'insights'
  | 'settings'

export type AuthUser = {
  id: string
  email: string
  full_name: string
  created_at: string
}

export type Transaction = {
  id: string
  name: string
  detail: string
  category: string
  date: string
  amount: number
  direction: 'income' | 'expense'
  status: 'Completed' | 'Pending'
  currency?: string
  categorizationSource?: string
  categorizationConfidence?: string | null
}

export type Budget = {
  category: string
  spent: number
  limit: number
  color: string
}

export type Bill = {
  name: string
  provider: string
  dueDate: string
  amount: number
  initials: string
  color: string
}

export type SavingsGoal = {
  name: string
  target: number
  saved: number
  dueDate: string
  color: string
  icon: 'home' | 'travel' | 'shield'
}

export type CashFlowMonth = {
  month: string
  income: number
  expenses: number
}

export type Account = {
  name: string
  institution: string
  type: string
  balance: number
  initials: string
  color: string
}
