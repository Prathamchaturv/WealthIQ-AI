import { CalendarDays } from 'lucide-react'
import type { Bill } from '../types'
import { formatCurrency } from '../lib/format'

export function UpcomingBillCard({ bill }: { bill: Bill }) {
  return (
    <article className="flex items-center gap-3 rounded-xl border border-[#edf0eb] p-3.5">
      <span
        className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl text-sm font-semibold text-white"
        style={{ backgroundColor: bill.color }}
        aria-hidden="true"
      >
        {bill.initials}
      </span>
      <div className="min-w-0 flex-1">
        <p className="truncate text-[13px] font-semibold text-[#2c3b34]">
          {bill.name}
        </p>
        <p className="mt-0.5 text-[11px] text-slate-500">{bill.provider}</p>
      </div>
      <div className="shrink-0 text-right">
        <p className="text-[13px] font-semibold text-[#2c3b34]">
          {formatCurrency(bill.amount)}
        </p>
        <p className="mt-1 inline-flex items-center gap-1 text-[10px] font-medium text-[#a66e30]">
          <CalendarDays size={11} aria-hidden="true" />
          Due {bill.dueDate}
        </p>
      </div>
    </article>
  )
}
