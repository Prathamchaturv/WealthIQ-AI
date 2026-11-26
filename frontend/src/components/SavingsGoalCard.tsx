import { House, Plane, ShieldCheck } from 'lucide-react'
import type { SavingsGoal } from '../types'
import { formatCurrency, getProgressPercent } from '../lib/format'

const goalIcons = {
  home: House,
  travel: Plane,
  shield: ShieldCheck,
}

export function SavingsGoalCard({ goal }: { goal: SavingsGoal }) {
  const progress = getProgressPercent(goal.saved, goal.target)
  const Icon = goalIcons[goal.icon]

  return (
    <article className="rounded-xl border border-[#edf0eb] p-4">
      <div className="flex items-start justify-between gap-2">
        <span
          className="flex h-9 w-9 items-center justify-center rounded-xl"
          style={{ backgroundColor: `${goal.color}16`, color: goal.color }}
        >
          <Icon size={17} strokeWidth={1.8} aria-hidden="true" />
        </span>
        <span className="rounded-full bg-[#f3f5f1] px-2 py-1 text-[10px] font-medium text-slate-500">
          By {goal.dueDate}
        </span>
      </div>
      <h3 className="mt-3 truncate text-[13px] font-semibold text-[#2c3b34]">
        {goal.name}
      </h3>
      <div className="mt-2.5 flex items-center justify-between gap-2 text-[11px]">
        <p className="text-slate-500">
          <span className="font-semibold text-[#34453d]">
            {formatCurrency(goal.saved)}
          </span>{' '}
          of {formatCurrency(goal.target)}
        </p>
        <span className="shrink-0 font-semibold" style={{ color: goal.color }}>
          {progress}%
        </span>
      </div>
      <div
        className="mt-2 h-1.5 overflow-hidden rounded-full bg-[#edf0eb]"
        role="progressbar"
        aria-label={`${goal.name} savings goal`}
        aria-valuemin={0}
        aria-valuemax={goal.target}
        aria-valuenow={goal.saved}
      >
        <div
          className="h-full rounded-full"
          style={{ width: `${progress}%`, backgroundColor: goal.color }}
        />
      </div>
      <p className="mt-2.5 text-[10px] font-medium text-slate-400">
        {formatCurrency(goal.target - goal.saved)} to go
      </p>
    </article>
  )
}
