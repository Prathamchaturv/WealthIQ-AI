import type { ReactNode } from 'react'

type ChartCardProps = {
  title: string
  description?: string
  action?: ReactNode
  children: ReactNode
  className?: string
  bodyClassName?: string
}

export function ChartCard({
  title,
  description,
  action,
  children,
  className = '',
  bodyClassName = '',
}: ChartCardProps) {
  return (
    <section
      className={`min-w-0 rounded-2xl border border-[#e7e9e4] bg-white shadow-[0_1px_2px_rgba(27,39,35,0.03)] ${className}`}
    >
      <header className="flex items-start justify-between gap-3 px-5 pt-5 sm:px-6 sm:pt-6">
        <div>
          <h2 className="text-[15px] font-semibold tracking-[-0.015em] text-[#20332d]">
            {title}
          </h2>
          {description && (
            <p className="mt-1 text-xs leading-5 text-slate-500">
              {description}
            </p>
          )}
        </div>
        {action}
      </header>
      <div className={`px-4 pb-5 pt-4 sm:px-6 sm:pb-6 ${bodyClassName}`}>
        {children}
      </div>
    </section>
  )
}
