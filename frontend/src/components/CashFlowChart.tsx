import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { formatCompactCurrency, formatCurrency } from '../lib/format'

type CashFlowPoint = {
  month: string
  income: number
  expenses: number
}

export function CashFlowChart({
  data,
  currency,
}: {
  data: CashFlowPoint[]
  currency: string
}) {
  return (
    <div className="h-[245px] w-full sm:h-[270px]" aria-label="Monthly income and expenses chart">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart
          data={data}
          margin={{ top: 4, right: 2, left: -16, bottom: 0 }}
          barCategoryGap="34%"
        >
          <CartesianGrid
            vertical={false}
            stroke="#edf0eb"
            strokeDasharray="3 4"
          />
          <XAxis
            dataKey="month"
            axisLine={false}
            tickLine={false}
            tick={{ fill: '#8a958e', fontSize: 11 }}
            dy={10}
          />
          <YAxis
            axisLine={false}
            tickLine={false}
            tick={{ fill: '#8a958e', fontSize: 10 }}
            tickFormatter={(value: number) => formatCompactCurrency(value, currency)}
            width={56}
          />
          <Tooltip
            cursor={{ fill: '#f5f7f4' }}
            contentStyle={{
              border: '1px solid #e6e9e3',
              borderRadius: 12,
              boxShadow: '0 8px 24px rgba(34, 48, 41, .08)',
              fontSize: 12,
            }}
            formatter={(value, name) => [
              formatCurrency(Number(value), currency),
              name === 'income' ? 'Income' : 'Expenses',
            ]}
            labelStyle={{ color: '#66736b', marginBottom: 4 }}
          />
          <Legend
            verticalAlign="bottom"
            align="left"
            iconType="circle"
            iconSize={7}
            wrapperStyle={{
              fontSize: 11,
              color: '#68756e',
              paddingTop: 13,
            }}
            formatter={(value) => (value === 'income' ? 'Income' : 'Expenses')}
          />
          <Bar
            dataKey="income"
            name="income"
            fill="#16845b"
            radius={[4, 4, 0, 0]}
            maxBarSize={24}
          />
          <Bar
            dataKey="expenses"
            name="expenses"
            fill="#e28b7e"
            radius={[4, 4, 0, 0]}
            maxBarSize={24}
          />
        </BarChart>
      </ResponsiveContainer>
    </div>
  )
}
