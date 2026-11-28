import type { LucideIcon } from 'lucide-react'
import { ArrowDownRight, ArrowUpRight } from 'lucide-react'

type StatCardProps = {
  label: string
  value: string
  comparison: string
  trend: 'positive' | 'negative' | 'neutral'
  valueTone?: 'default' | 'positive' | 'negative'
  direction?: 'up' | 'down'
  icon: LucideIcon
  iconTone: 'green' | 'coral' | 'navy' | 'amber'
}

const iconToneClasses = {
  green: 'bg-[#e7f2eb] text-[#16845b]',
  coral: 'bg-[#faece9] text-[#ce6659]',
  navy: 'bg-[#edf0f4] text-[#546579]',
  amber: 'bg-[#f7f0e4] text-[#b77b35]',
}

export function StatCard({
  label,
  value,
  comparison,
  trend,
  valueTone = 'default',
  direction = 'up',
  icon: Icon,
  iconTone,
}: StatCardProps) {
  const isPositive = trend !== 'neutral'
  const TrendIcon = direction === 'down' ? ArrowDownRight : ArrowUpRight
  const trendColor =
    trend === 'neutral'
      ? 'text-slate-500'
      : trend === 'negative'
        ? 'text-[#ce6659]'
        : 'text-[#16845b]'
  const valueColor =
    valueTone === 'positive'
      ? 'text-[#16845b]'
      : valueTone === 'negative'
        ? 'text-[#c76659]'
        : 'text-[#172a25]'

  return (
    <article className="rounded-2xl border border-[#e7e9e4] bg-white p-5 shadow-[0_1px_2px_rgba(27,39,35,0.03)]">
      <div className="flex items-start justify-between gap-3">
        <p className="text-[13px] font-medium text-slate-500">{label}</p>
        <span
          className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-xl ${iconToneClasses[iconTone]}`}
        >
          <Icon size={18} strokeWidth={1.8} aria-hidden="true" />
        </span>
      </div>
      <p className={`mt-4 break-words text-[25px] font-semibold tracking-[-0.04em] sm:text-[27px] ${valueColor}`}>
        {value}
      </p>
      <div className="mt-2 flex min-h-5 items-center gap-1.5 text-xs">
        {isPositive && (
          <TrendIcon
            size={14}
            className={trendColor}
            strokeWidth={2}
            aria-hidden="true"
          />
        )}
        <span className={`font-semibold ${trendColor}`}>{comparison}</span>
      </div>
    </article>
  )
}
