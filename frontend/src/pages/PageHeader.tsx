import type { ReactNode } from 'react'

type PageHeaderProps = {
  eyebrow?: string
  title: string
  description: string
  children?: ReactNode
}

export function PageHeader({
  eyebrow,
  title,
  description,
  children,
}: PageHeaderProps) {
  return (
    <div className="mb-6 flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
      <div className="min-w-0">
        {eyebrow && (
          <p className="mb-1.5 text-[10px] font-semibold uppercase tracking-[0.14em] text-[#789081]">
            {eyebrow}
          </p>
        )}
        <h2 className="text-[22px] font-semibold tracking-[-0.035em] text-[#20332b] sm:text-[25px]">
          {title}
        </h2>
        <p className="mt-1.5 max-w-2xl text-[13px] leading-5 text-slate-500">
          {description}
        </p>
      </div>
      {children}
    </div>
  )
}
