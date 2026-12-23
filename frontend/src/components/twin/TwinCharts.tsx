import {
  Area,
  Bar,
  BarChart,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import type { AffordAnswer, TwinSimulation } from '../../lib/finance'
import { formatCompactCurrency, formatCurrency } from '../../lib/format'

// Chart roles. The two comparison colours were checked with the dataviz palette
// validator (green #16845b / violet #6a4ce2: CVD-separable, both >= 3:1 on white);
// the "with purchase" line is also dashed and named, so colour never works alone.
const INK = '#2c3b34'
const MUTED = '#68756e'
const GRID = '#edf0eb'
const MEDIAN = '#16845b'
const BAND = '#16845b'
const RISK = '#c76559'
const WITH_PURCHASE = '#6a4ce2'

const tooltipBox = {
  border: '1px solid #e6e9e3',
  borderRadius: 12,
  boxShadow: '0 8px 24px rgba(34, 48, 41, .08)',
  fontSize: 12,
  padding: '8px 10px',
  background: '#fff',
}

function shortDate(value: string): string {
  const [year, month, day] = value.split('-').map(Number)
  return new Date(year, month - 1, day).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })
}

function monthTick(value: string): string {
  const [year, month] = value.split('-').map(Number)
  return new Date(year, month - 1, 1).toLocaleDateString('en-IN', { month: 'short' })
}

type FanPoint = { date: string; median: number; range: [number, number] }

export function FanChart({ simulation }: { simulation: TwinSimulation }) {
  const { currency } = simulation
  const data: FanPoint[] = simulation.daily.map((point) => ({
    date: point.date,
    median: Number(point.median),
    range: [Number(point.low), Number(point.high)],
  }))
  const lowest = Math.min(...data.map((point) => point.range[0]))
  const last = data[data.length - 1]
  const monthStarts = data.filter((point) => point.date.endsWith('-01')).map((point) => point.date)

  return (
    <div className="h-[300px] w-full min-w-0 sm:h-[340px]">
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart data={data} margin={{ top: 12, right: 56, left: -8, bottom: 4 }}>
          <CartesianGrid vertical={false} stroke={GRID} />
          <XAxis
            dataKey="date"
            ticks={monthStarts}
            tickFormatter={monthTick}
            axisLine={{ stroke: '#d6dcd5' }}
            tickLine={false}
            tick={{ fill: MUTED, fontSize: 10 }}
          />
          <YAxis
            axisLine={false}
            tickLine={false}
            tick={{ fill: MUTED, fontSize: 10 }}
            tickFormatter={(value: number) => formatCompactCurrency(value, currency)}
            width={64}
            domain={[Math.min(0, lowest), 'auto']}
          />
          <Tooltip
            cursor={{ stroke: '#9aa59e', strokeWidth: 1 }}
            content={({ active, payload }) => {
              const point = active && payload?.[0] ? (payload[0].payload as FanPoint) : null
              if (!point) return null
              return (
                <div style={tooltipBox}>
                  <p style={{ color: MUTED, marginBottom: 4 }}>{shortDate(point.date)}</p>
                  <p style={{ color: INK }}>
                    <strong>{formatCurrency(point.median, currency)}</strong> median
                  </p>
                  <p style={{ color: MUTED }}>
                    {formatCurrency(point.range[0], currency)} – {formatCurrency(point.range[1], currency)} likely range
                  </p>
                </div>
              )
            }}
          />
          {lowest < 0 && (
            <ReferenceLine
              y={0}
              stroke={MUTED}
              strokeWidth={1.5}
              strokeDasharray="6 4"
              label={{ value: `Zero · ${formatCurrency(0, currency)}`, position: 'insideBottomLeft', fill: MUTED, fontSize: 10 }}
            />
          )}
          <Area
            dataKey="range"
            stroke="none"
            fill={BAND}
            fillOpacity={0.12}
            isAnimationActive={false}
            name="Likely range (10th–90th percentile)"
          />
          <Line
            dataKey="median"
            stroke={MEDIAN}
            strokeWidth={2}
            strokeLinecap="round"
            dot={false}
            activeDot={{ r: 4, stroke: '#fff', strokeWidth: 2 }}
            isAnimationActive={false}
            name="Median"
            label={({ index, x, y }: { index?: number; x?: number | string; y?: number | string }) =>
              index === data.length - 1 && last ? (
                <text x={Number(x) + 6} y={Number(y)} dy={4} fill={INK} fontSize={11} fontWeight={600}>
                  {formatCompactCurrency(last.median, currency)}
                </text>
              ) : null
            }
          />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  )
}

export function ShortfallChart({ simulation }: { simulation: TwinSimulation }) {
  const data = simulation.monthly.map((month) => ({
    label: month.label,
    month: month.month,
    percent: Math.round(month.shortfall_probability * 1000) / 10,
  }))
  const peak = data.reduce((best, item) => (item.percent > best.percent ? item : best), data[0])

  return (
    <div className="h-[220px] w-full min-w-0">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 18, right: 8, left: -18, bottom: 4 }}>
          <CartesianGrid vertical={false} stroke={GRID} />
          <XAxis
            dataKey="month"
            tickFormatter={monthTick}
            axisLine={{ stroke: '#d6dcd5' }}
            tickLine={false}
            tick={{ fill: MUTED, fontSize: 10 }}
            interval={0}
          />
          <YAxis
            axisLine={false}
            tickLine={false}
            tick={{ fill: MUTED, fontSize: 10 }}
            tickFormatter={(value: number) => `${value}%`}
            domain={[0, (max: number) => Math.max(20, Math.ceil(max / 10) * 10)]}
            width={44}
          />
          <Tooltip
            cursor={{ fill: '#f4f6f3' }}
            content={({ active, payload }) => {
              const item = active && payload?.[0] ? (payload[0].payload as (typeof data)[number]) : null
              if (!item) return null
              return (
                <div style={tooltipBox}>
                  <p style={{ color: MUTED, marginBottom: 4 }}>{item.label}</p>
                  <p style={{ color: INK }}>
                    <strong>{item.percent}%</strong> chance of going below zero
                  </p>
                </div>
              )
            }}
          />
          <ReferenceLine
            y={10}
            stroke={MUTED}
            strokeWidth={1.5}
            strokeDasharray="6 4"
            label={{ value: 'Meaningful risk · 10%', position: 'insideTopRight', fill: MUTED, fontSize: 10 }}
          />
          <Bar
            dataKey="percent"
            fill={RISK}
            maxBarSize={22}
            radius={[4, 4, 0, 0]}
            isAnimationActive={false}
            label={({ index, x, y, width }: { index?: number; x?: number | string; y?: number | string; width?: number | string }) =>
              peak && index === data.indexOf(peak) && peak.percent > 0 ? (
                <text x={Number(x) + Number(width) / 2} y={Number(y) - 5} textAnchor="middle" fill={INK} fontSize={10} fontWeight={600}>
                  {peak.percent}%
                </text>
              ) : null
            }
          />
        </BarChart>
      </ResponsiveContainer>
    </div>
  )
}

export function BeforeAfterChart({ answer }: { answer: AffordAnswer }) {
  const { currency } = answer
  const data = answer.before_after.map((point) => ({
    date: point.date,
    without: Number(point.without),
    with_purchase: Number(point.with_purchase),
  }))
  const lowest = Math.min(...data.map((point) => point.with_purchase))

  return (
    <div className="h-[240px] w-full min-w-0">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ top: 12, right: 12, left: -8, bottom: 4 }}>
          <CartesianGrid vertical={false} stroke={GRID} />
          <XAxis
            dataKey="date"
            tickFormatter={shortDate}
            axisLine={{ stroke: '#d6dcd5' }}
            tickLine={false}
            tick={{ fill: MUTED, fontSize: 10 }}
            interval="preserveStartEnd"
            minTickGap={24}
          />
          <YAxis
            axisLine={false}
            tickLine={false}
            tick={{ fill: MUTED, fontSize: 10 }}
            tickFormatter={(value: number) => formatCompactCurrency(value, currency)}
            width={64}
            domain={[Math.min(0, lowest), 'auto']}
          />
          <Tooltip
            cursor={{ stroke: '#9aa59e', strokeWidth: 1 }}
            content={({ active, payload }) => {
              const point = active && payload?.[0] ? (payload[0].payload as (typeof data)[number]) : null
              if (!point) return null
              return (
                <div style={tooltipBox}>
                  <p style={{ color: MUTED, marginBottom: 4 }}>{shortDate(point.date)} · median balance</p>
                  <p style={{ color: INK }}><strong>{formatCurrency(point.without, currency)}</strong> without it</p>
                  <p style={{ color: INK }}><strong>{formatCurrency(point.with_purchase, currency)}</strong> with it</p>
                </div>
              )
            }}
          />
          {lowest < 0 && (
            <ReferenceLine y={0} stroke={MUTED} strokeWidth={1.5} strokeDasharray="6 4" label={{ value: 'Zero', position: 'insideBottomLeft', fill: MUTED, fontSize: 10 }} />
          )}
          <Legend
            verticalAlign="top"
            align="left"
            iconType="plainline"
            wrapperStyle={{ fontSize: 11, color: MUTED, paddingBottom: 8 }}
          />
          <Line dataKey="without" name="Without the purchase" stroke={MEDIAN} strokeWidth={2} dot={false} activeDot={{ r: 4, stroke: '#fff', strokeWidth: 2 }} isAnimationActive={false} />
          <Line dataKey="with_purchase" name={`With ${answer.item_name}`} stroke={WITH_PURCHASE} strokeWidth={2} strokeDasharray="6 4" dot={false} activeDot={{ r: 4, stroke: '#fff', strokeWidth: 2 }} isAnimationActive={false} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  )
}
