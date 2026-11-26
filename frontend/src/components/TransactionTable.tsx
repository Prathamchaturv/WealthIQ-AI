import { ArrowDownLeft, ArrowUpRight, ArrowUpRightFromSquare } from 'lucide-react'
import type { Transaction } from '../types'
import { formatCurrency } from '../lib/format'
import { EmptyState } from './EmptyState'

type TransactionTableProps = {
  transactions: Transaction[]
  onViewAll?: () => void
}

export function TransactionTable({
  transactions,
  onViewAll,
}: TransactionTableProps) {
  if (transactions.length === 0) {
    return (
      <EmptyState
        title="No transactions found"
        description="Try another search term to find a matching transaction."
      />
    )
  }

  return (
    <div>
      <div className="hidden overflow-x-auto sm:block">
        <table className="w-full border-collapse text-left">
          <thead>
            <tr className="border-b border-[#edf0eb] text-[11px] font-medium uppercase tracking-[0.08em] text-slate-400">
              <th className="px-2 py-3 font-medium">Transaction</th>
              <th className="px-2 py-3 font-medium">Category</th>
              <th className="px-2 py-3 font-medium">Date</th>
              <th className="px-2 py-3 text-right font-medium">Amount</th>
            </tr>
          </thead>
          <tbody>
            {transactions.map((transaction) => (
              <tr
                key={transaction.id}
                className="border-b border-[#f0f2ee] last:border-0"
              >
                <td className="px-2 py-3.5">
                  <div className="flex items-center gap-3">
                    <TransactionMark transaction={transaction} />
                    <div className="min-w-0">
                      <p className="truncate text-[13px] font-medium text-[#273831]">
                        {transaction.name}
                      </p>
                      <p className="mt-0.5 truncate text-[11px] text-slate-400">
                        {transaction.detail}
                      </p>
                    </div>
                  </div>
                </td>
                <td className="px-2 py-3.5 text-xs text-slate-500">
                  {transaction.category}
                </td>
                <td className="px-2 py-3.5 text-xs text-slate-500">
                  {transaction.date}
                </td>
                <td className="px-2 py-3.5 text-right">
                  <p
                    className={`text-[13px] font-semibold ${
                      transaction.direction === 'income'
                        ? 'text-[#16845b]'
                        : 'text-[#2b3933]'
                    }`}
                  >
                    {transaction.direction === 'income' ? '+' : '−'}
                    {formatCurrency(transaction.amount, transaction.currency)}
                  </p>
                  {transaction.status === 'Pending' && (
                    <span className="mt-1 inline-block rounded-full bg-[#faf2e5] px-2 py-0.5 text-[10px] font-medium text-[#a87330]">
                      Pending
                    </span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="divide-y divide-[#f0f2ee] sm:hidden">
        {transactions.map((transaction) => (
          <div
            key={transaction.id}
            className="flex items-center gap-3 py-3.5 first:pt-1 last:pb-1"
          >
            <TransactionMark transaction={transaction} />
            <div className="min-w-0 flex-1">
              <p className="truncate text-[13px] font-medium text-[#273831]">
                {transaction.name}
              </p>
              <p className="mt-0.5 truncate text-[11px] text-slate-400">
                {transaction.category} · {transaction.date}
              </p>
            </div>
            <p
              className={`shrink-0 text-[13px] font-semibold ${
                transaction.direction === 'income'
                  ? 'text-[#16845b]'
                  : 'text-[#2b3933]'
              }`}
            >
              {transaction.direction === 'income' ? '+' : '−'}
              {formatCurrency(transaction.amount, transaction.currency)}
            </p>
          </div>
        ))}
      </div>

      {onViewAll && (
        <div className="mt-4 border-t border-[#edf0eb] pt-3">
          <button
            type="button"
            onClick={onViewAll}
            className="inline-flex items-center gap-1.5 rounded-lg py-1 text-xs font-semibold text-[#16845b] hover:text-[#0f6847] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#16845b]"
          >
            View all transactions
            <ArrowUpRightFromSquare size={13} aria-hidden="true" />
          </button>
        </div>
      )}
    </div>
  )
}

function TransactionMark({ transaction }: { transaction: Transaction }) {
  const isIncome = transaction.direction === 'income'
  const Icon = isIncome ? ArrowDownLeft : ArrowUpRight

  return (
    <span
      className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-xl ${
        isIncome
          ? 'bg-[#e9f4ed] text-[#16845b]'
          : 'bg-[#f3f4f1] text-[#68756e]'
      }`}
    >
      <Icon size={16} strokeWidth={1.8} aria-hidden="true" />
    </span>
  )
}
