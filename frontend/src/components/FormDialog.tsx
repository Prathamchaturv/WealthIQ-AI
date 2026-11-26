import type { ReactNode } from 'react'

export function FormDialog({
  title,
  onClose,
  children,
}: {
  title: string
  onClose: () => void
  children: ReactNode
}) {
  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-[#17241e]/35 p-4"
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose()
      }}
    >
      <section
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className="max-h-[92vh] w-full max-w-lg overflow-y-auto rounded-2xl border border-[#e7e9e4] bg-white p-5 shadow-[0_16px_48px_rgba(27,39,35,0.2)] sm:p-6"
      >
        <header className="mb-5 flex items-center justify-between gap-3">
          <h2 className="text-base font-semibold text-[#20332d]">{title}</h2>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg px-2 py-1 text-xs text-slate-500 hover:bg-[#f4f6f3]"
          >
            Close
          </button>
        </header>
        {children}
      </section>
    </div>
  )
}
