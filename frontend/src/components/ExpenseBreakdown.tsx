import {
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
} from 'recharts'
import { formatCurrency } from '../lib/format'

type ExpenseCategory = {
  name: string
  amount: number
  color: string
}

export function ExpenseBreakdown({
  categories,
  currency,
}: {
  categories: ExpenseCategory[]
  currency: string
}) {
  const totalExpenses = categories.reduce(
    (total, category) => total + category.amount,
    0,
  )

  return (
    <div>
      <div className="relative mx-auto h-[168px] w-full max-w-[230px]">
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Pie
              data={categories}
              dataKey="amount"
              nameKey="name"
              innerRadius={56}
              outerRadius={76}
              paddingAngle={3}
              stroke="none"
            >
              {categories.map((category) => (
                <Cell key={category.name} fill={category.color} />
              ))}
            </Pie>
            <Tooltip
              formatter={(value) => formatCurrency(Number(value), currency)}
              contentStyle={{
                border: '1px solid #e6e9e3',
                borderRadius: 12,
                boxShadow: '0 8px 24px rgba(34, 48, 41, .08)',
                fontSize: 12,
              }}
            />
          </PieChart>
        </ResponsiveContainer>
        <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
          <span className="text-[10px] font-medium uppercase tracking-wide text-slate-400">
            Total
          </span>
          <span className="mt-0.5 text-lg font-semibold tracking-tight text-[#263830]">
            {formatCurrency(totalExpenses, currency)}
          </span>
        </div>
      </div>

      <ul className="mt-3 space-y-3">
        {categories.map((category) => (
          <li
            key={category.name}
            className="flex items-center justify-between gap-2 text-xs"
          >
            <span className="flex min-w-0 items-center gap-2 text-slate-500">
              <span
                className="h-2 w-2 shrink-0 rounded-full"
                style={{ backgroundColor: category.color }}
              />
              <span className="truncate">{category.name}</span>
            </span>
            <span className="shrink-0 font-medium text-[#3d4c44]">
              {formatCurrency(category.amount, currency)}
            </span>
          </li>
        ))}
      </ul>
    </div>
  )
}
