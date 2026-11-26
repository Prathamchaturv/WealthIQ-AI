type LoadingStateProps = {
  label?: string
  rows?: number
}

export function LoadingState({
  label = 'Loading your information',
  rows = 4,
}: LoadingStateProps) {
  return (
    <div role="status" aria-label={label} className="animate-pulse space-y-4 p-5">
      <span className="sr-only">{label}</span>
      <div className="h-4 w-36 rounded bg-slate-200" />
      {Array.from({ length: rows }, (_, index) => (
        <div
          key={index}
          className="flex items-center gap-3 border-b border-slate-100 pb-3 last:border-0"
        >
          <div className="h-9 w-9 rounded-xl bg-slate-100" />
          <div className="flex-1 space-y-2">
            <div className="h-3 w-2/5 rounded bg-slate-100" />
            <div className="h-2.5 w-1/4 rounded bg-slate-100" />
          </div>
          <div className="h-3 w-16 rounded bg-slate-100" />
        </div>
      ))}
    </div>
  )
}
