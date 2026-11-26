import type { LucideIcon } from 'lucide-react'
import { SearchX } from 'lucide-react'

type EmptyStateProps = {
  title: string
  description: string
  icon?: LucideIcon
  actionLabel?: string
  onAction?: () => void
}

export function EmptyState({
  title,
  description,
  icon: Icon = SearchX,
  actionLabel,
  onAction,
}: EmptyStateProps) {
  return (
    <div className="flex min-h-52 flex-col items-center justify-center px-5 py-10 text-center">
      <span className="flex h-11 w-11 items-center justify-center rounded-2xl bg-[#eef2ee] text-[#60766b]">
        <Icon size={20} strokeWidth={1.7} aria-hidden="true" />
      </span>
      <h3 className="mt-4 text-sm font-semibold text-[#24352f]">{title}</h3>
      <p className="mt-1.5 max-w-sm text-xs leading-5 text-slate-500">
        {description}
      </p>
      {actionLabel && onAction && (
        <button
          type="button"
          onClick={onAction}
          className="mt-4 rounded-lg px-3 py-2 text-xs font-semibold text-[#16845b] transition hover:bg-[#edf5f0] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#16845b]"
        >
          {actionLabel}
        </button>
      )}
    </div>
  )
}
