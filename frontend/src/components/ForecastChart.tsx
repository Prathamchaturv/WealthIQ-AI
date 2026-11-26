import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceArea,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import type { CashFlowForecastPoint } from '../lib/finance'
import { formatCompactCurrency, formatCurrency } from '../lib/format'

type ChartPoint = {
  period_label: string
  actual_net: number | null
  forecast_net: number | null
}

export function ForecastChart({
  historical,
  forecast,
  currency,
}: {
  historical: CashFlowForecastPoint[]
  forecast: CashFlowForecastPoint[]
  currency: string
}) {
  const data: ChartPoint[] = [
    ...historical.map((point) => ({
      period_label: point.period_label,
      actual_net: Number(point.net_cash_flow),
      forecast_net: null,
    })),
    ...forecast.map((point) => ({
      period_label: point.period_label,
      actual_net: null,
      forecast_net: Number(point.net_cash_flow),
    })),
  ]

  return (
    <div
      className="h-[280px] w-full min-w-0 sm:h-[330px]"
      aria-label="Historical and forecast net cash flow chart"
    >
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ top: 8, right: 8, left: -12, bottom: 4 }}>
          <CartesianGrid
            vertical={false}
            stroke="#edf0eb"
            strokeDasharray="3 4"
          />
          {forecast.length > 0 && (
            <ReferenceArea
              x1={forecast[0].period_label}
              x2={forecast[forecast.length - 1].period_label}
              fill="#f3f7f4"
              fillOpacity={0.75}
              ifOverflow="extendDomain"
            />
          )}
          <XAxis
            dataKey="period_label"
            axisLine={false}
            tickLine={false}
            tick={{ fill: '#8a958e', fontSize: 10 }}
            interval="preserveStartEnd"
            minTickGap={18}
          />
          <YAxis
            axisLine={false}
            tickLine={false}
            tick={{ fill: '#8a958e', fontSize: 10 }}
            tickFormatter={(value: number) => formatCompactCurrency(value, currency)}
            width={58}
          />
          <Tooltip
            contentStyle={{
              border: '1px solid #e6e9e3',
              borderRadius: 12,
              boxShadow: '0 8px 24px rgba(34, 48, 41, .08)',
              fontSize: 12,
            }}
            formatter={(value, name) => [
              formatCurrency(Number(value), currency),
              name === 'actual_net' ? 'Historical net' : 'Forecast net',
            ]}
            labelStyle={{ color: '#66736b', marginBottom: 4 }}
          />
          <Legend
            verticalAlign="bottom"
            align="left"
            iconType="plainline"
            wrapperStyle={{
              fontSize: 11,
              color: '#68756e',
              paddingTop: 16,
            }}
            formatter={(value) =>
              value === 'actual_net' ? 'Historical' : 'Forecast'
            }
          />
          <Line
            type="monotone"
            dataKey="actual_net"
            name="actual_net"
            stroke="#16845b"
            strokeWidth={2.2}
            dot={false}
            activeDot={{ r: 4 }}
            connectNulls={false}
          />
          <Line
            type="monotone"
            dataKey="forecast_net"
            name="forecast_net"
            stroke="#7186a4"
            strokeWidth={2.2}
            strokeDasharray="6 5"
            dot={false}
            activeDot={{ r: 4 }}
            connectNulls={false}
          />
        </LineChart>
      </ResponsiveContainer>
    </div>
  )
}
