import { useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import { FlaskConical, Shuffle } from 'lucide-react'
import { EmptyState } from '../components/EmptyState'
import { LoadingState } from '../components/LoadingState'
import { getAccuracy, type AccuracyReport, type AgreementRate, type BenchmarkSummary } from '../lib/finance'
import { categorizationLabel } from '../lib/categorization'
import { PageHeader } from './PageHeader'

function percent(value: number | null | undefined): string {
  return value === null || value === undefined ? '—' : `${(value * 100).toFixed(1)}%`
}

function share(part: number, whole: number): number | null {
  return whole > 0 ? part / whole : null
}

function intervalText(rate: AgreementRate): string {
  if (rate.interval_low === null || rate.interval_high === null) return ''
  return `95% range ${percent(rate.interval_low)}–${percent(rate.interval_high)}`
}

const segmentNames: Record<string, string> = {
  known_merchants: 'Known merchants',
  unseen_big_brands: 'Unseen big brands',
  unseen_local_shops: 'Unseen local shops',
  unseen_people: 'Unseen people',
  other: 'Income keywords, bank charges, refunds',
  all: 'All labelled rows',
}

export function AccuracyPage({ onStartSpotCheck }: { onStartSpotCheck: () => void }) {
  const [report, setReport] = useState<AccuracyReport | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    getAccuracy()
      .then((result) => {
        if (active) setReport(result)
      })
      .catch((requestError: unknown) => {
        if (active) setError(requestError instanceof Error ? requestError.message : 'Unable to load accuracy.')
      })
    return () => {
      active = false
    }
  }, [])

  if (error) {
    return <p role="alert" className="rounded-xl border border-[#f1d4cd] bg-[#fff7f4] px-4 py-3 text-xs text-[#a64c40]">{error}</p>
  }
  if (!report) {
    return (
      <section className="rounded-2xl border border-[#e7e9e4] bg-white p-3">
        <LoadingState label="Measuring categorization accuracy" rows={5} />
      </section>
    )
  }

  const { coverage, spot_check: spot } = report
  const decided = new Map(coverage.by_source.map((row) => [row.source, row.count]))

  return (
    <div>
      <PageHeader
        eyebrow="Categorization"
        title="AI Accuracy"
        description="How well automatic categorization works on your own transactions, measured only from the ones you have checked. Nothing here is estimated or made up; where there is too little data, it says so."
      />

      {report.checks_on_generated_data > 0 && (
        <p role="note" className="mb-4 rounded-xl border border-[#efe2c9] bg-[#fffdf7] px-4 py-3 text-xs leading-5 text-[#8a5f25]">
          {report.checks_on_generated_data === report.checks_total ? 'All' : `${report.checks_on_generated_data} of ${report.checks_total}`} of
          your checks were on demo or sandbox transactions. Those numbers describe the categorizer on generated
          narrations, not on your real statements.
        </p>
      )}

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Tile
          label="Accuracy on a random check"
          value={spot.checked > 0 ? percent(spot.rate) : 'Not measured'}
          note={
            spot.checked > 0
              ? `${spot.agreed} of ${spot.checked} right · ${intervalText(spot)}`
              : 'Check random transactions to measure it.'
          }
          warning={spot.checked > 0 && spot.low_sample ? 'Few checks: the range is wide.' : null}
          action={
            <button type="button" onClick={onStartSpotCheck} className="mt-3 flex items-center gap-1 text-[11px] font-semibold text-[#16734f] hover:underline">
              <Shuffle size={12} aria-hidden="true" /> {spot.checked > 0 ? 'Check more' : 'Start a spot check'}
            </button>
          }
        />
        <Tile
          label="Categorized automatically"
          value={percent(share(coverage.auto_categorized, coverage.predicted))}
          note={`${coverage.auto_categorized} of ${coverage.predicted} predicted transactions`}
        />
        <Tile
          label="Sent to review"
          value={percent(share(coverage.needs_review, coverage.predicted))}
          note={`${coverage.needs_review} waiting now`}
        />
        <Tile
          label="Review guesses you kept"
          value={report.review.checked > 0 ? percent(report.review.rate) : '—'}
          note={
            report.review.checked > 0
              ? `${report.review.agreed} of ${report.review.checked} · these were the uncertain ones`
              : 'No reviews yet.'
          }
        />
      </div>

      {coverage.total_transactions === 0 ? (
        <section className="mt-5 rounded-2xl border border-[#e7e9e4] bg-white p-5">
          <EmptyState icon={FlaskConical} title="No transactions yet" description="Add or import transactions, then check a few to measure accuracy." />
        </section>
      ) : (
        <div className="mt-5 grid gap-5 xl:grid-cols-2">
          <Panel
            title="By layer"
            description="Which layer decided each transaction, and how often you agreed when you checked one. Your manual choices are not predictions and are not counted."
          >
            <table className="w-full text-left text-[11px]">
              <thead>
                <tr className="border-b border-[#edf0eb] text-[10px] uppercase tracking-[0.08em] text-slate-400">
                  <th className="py-2 font-medium">Layer</th>
                  <th className="py-2 text-right font-medium">Decided</th>
                  <th className="py-2 text-right font-medium">Checked</th>
                  <th className="w-[38%] py-2 pl-4 font-medium">You agreed</th>
                </tr>
              </thead>
              <tbody>
                {coverage.by_source
                  .filter((row) => row.source !== 'manual')
                  .map((row) => {
                    const rate = report.by_source.find((item) => item.source === row.source)
                    return (
                      <tr key={row.source} className="border-b border-[#f3f5f2] last:border-0">
                        <td className="py-2 text-[#2c3b34]">{categorizationLabel(row.source)}</td>
                        <td className="py-2 text-right tabular-nums text-slate-500">{decided.get(row.source) ?? 0}</td>
                        <td className="py-2 text-right tabular-nums text-slate-500">{rate?.checked ?? 0}</td>
                        <td className="py-2 pl-4"><RateBar rate={rate} /></td>
                      </tr>
                    )
                  })}
              </tbody>
            </table>
          </Panel>

          <Panel
            title="By confidence"
            description="All your checks grouped by how sure the categorizer was. If its confidence means something, the higher bands should agree more often."
          >
            <table className="w-full text-left text-[11px]">
              <thead>
                <tr className="border-b border-[#edf0eb] text-[10px] uppercase tracking-[0.08em] text-slate-400">
                  <th className="py-2 font-medium">Confidence</th>
                  <th className="py-2 text-right font-medium">Checked</th>
                  <th className="w-[50%] py-2 pl-4 font-medium">You agreed</th>
                </tr>
              </thead>
              <tbody>
                {report.by_confidence.map((band) => (
                  <tr key={band.band} className="border-b border-[#f3f5f2] last:border-0">
                    <td className="py-2 tabular-nums text-[#2c3b34]">{band.band}</td>
                    <td className="py-2 text-right tabular-nums text-slate-500">{band.checked}</td>
                    <td className="py-2 pl-4"><RateBar rate={band} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
            {report.edits.checked > 0 && (
              <p className="mt-3 text-[10px] leading-4 text-slate-400">
                Includes {report.edits.checked} category change{report.edits.checked === 1 ? '' : 's'} you made on the
                Transactions page. People mostly change the wrong ones, so these lower the rates.
              </p>
            )}
          </Panel>

          <Panel title="Most common mix-ups" description="What the categorizer guessed, and what you chose instead.">
            {report.confusions.length === 0 ? (
              <p className="text-[11px] text-slate-400">No disagreements recorded yet.</p>
            ) : (
              <ul className="space-y-1.5 text-[11px]">
                {report.confusions.map((row) => (
                  <li key={`${row.predicted}-${row.chosen}`} className="flex items-center justify-between gap-3">
                    <span className="text-[#2c3b34]">
                      {row.predicted} <span className="text-slate-400">→</span> {row.chosen}
                    </span>
                    <span className="tabular-nums text-slate-500">{row.count}×</span>
                  </li>
                ))}
              </ul>
            )}
          </Panel>

          <Panel title="How to read these numbers" description="">
            <ul className="list-disc space-y-1.5 pl-4 text-[11px] leading-5 text-slate-500">
              <li>The <strong className="font-semibold text-[#2c3b34]">random check</strong> is the fair measure of accuracy, because the transactions are picked at random from the ones categorized automatically.</li>
              <li>Review-queue numbers cover only the uncertain transactions, so they are expected to be lower.</li>
              <li>The 95% range shows how much the figure could move with more checks. Under {30} checks it is wide.</li>
            </ul>
          </Panel>
        </div>
      )}

      <section className="mt-5 rounded-2xl border border-[#e7e9e4] bg-white p-5">
        <div className="flex flex-wrap items-center gap-2">
          <h3 className="text-sm font-semibold text-[#253830]">Offline benchmark</h3>
          <span className="rounded-full bg-[#faf2e5] px-2 py-0.5 text-[10px] font-semibold text-[#a87330]">Generated data — not real transactions</span>
        </div>
        <p className="mt-1 text-[11px] leading-5 text-slate-500">
          Measured on generated bank narrations whose merchants, shops and people were left out of training.
          It tests how the categorizer copes with names it has never seen. Real statements will score lower.
        </p>
        <BenchmarkTable summary={report.benchmarks.generated} />
        {report.benchmarks.real && (
          <>
            <div className="mt-6 flex flex-wrap items-center gap-2">
              <h3 className="text-sm font-semibold text-[#253830]">Labelled real sample</h3>
              <span className="rounded-full bg-[#eaf4ed] px-2 py-0.5 text-[10px] font-semibold text-[#16734f]">Real data, labelled offline</span>
            </div>
            <p className="mt-1 text-[11px] leading-5 text-slate-500">
              Real statement rows labelled by hand with the labelling script in the project. Kept separate from the generated results.
            </p>
            <BenchmarkTable summary={report.benchmarks.real} />
          </>
        )}
      </section>
    </div>
  )
}

function Tile({
  label,
  value,
  note,
  warning = null,
  action,
}: {
  label: string
  value: string
  note: string
  warning?: string | null
  action?: ReactNode
}) {
  return (
    <section className="rounded-2xl border border-[#e7e9e4] bg-white p-4">
      <p className="text-[11px] font-medium text-slate-500">{label}</p>
      <p className="mt-1.5 text-[24px] font-semibold tracking-[-0.03em] text-[#172a25] tabular-nums">{value}</p>
      <p className="mt-1 text-[10px] leading-4 text-slate-400">{note}</p>
      {warning && <p className="mt-1 text-[10px] font-medium text-[#a87330]">{warning}</p>}
      {action}
    </section>
  )
}

function Panel({ title, description, children }: { title: string; description: string; children: ReactNode }) {
  return (
    <section className="rounded-2xl border border-[#e7e9e4] bg-white p-5">
      <h3 className="text-sm font-semibold text-[#253830]">{title}</h3>
      {description && <p className="mb-3 mt-1 text-[11px] leading-5 text-slate-500">{description}</p>}
      {children}
    </section>
  )
}

// One series, one hue: the bar repeats the number beside it, so color never carries meaning alone.
function RateBar({ rate }: { rate?: AgreementRate }) {
  if (!rate || rate.checked === 0 || rate.rate === null) {
    return <span className="text-slate-400">not checked</span>
  }
  const title = `${rate.agreed} of ${rate.checked} agreed${rate.interval_low !== null ? ` · ${intervalText(rate)}` : ''}`
  return (
    <div className="flex items-center gap-2" title={title}>
      <div className="h-1.5 flex-1 rounded-full bg-[#eef2ee]">
        <div
          className={`h-1.5 rounded-full ${rate.low_sample ? 'bg-[#9cc9ad]' : 'bg-[#16845b]'}`}
          style={{ width: `${Math.max(2, rate.rate * 100)}%` }}
        />
      </div>
      <span className="w-12 text-right tabular-nums text-[#2c3b34]">{percent(rate.rate)}</span>
      {rate.low_sample && <span className="text-[9px] text-slate-400">few</span>}
    </div>
  )
}

function BenchmarkTable({ summary }: { summary: BenchmarkSummary | null }) {
  if (!summary) {
    return <p className="mt-3 text-[11px] text-slate-400">Not available. Run the benchmark script in the backend to create it.</p>
  }
  return (
    <div className="mt-3 overflow-x-auto">
      <table className="w-full min-w-[640px] text-left text-[11px]">
        <thead>
          <tr className="border-b border-[#edf0eb] text-[10px] uppercase tracking-[0.08em] text-slate-400">
            <th className="py-2 font-medium">Segment</th>
            <th className="py-2 text-right font-medium">Rows</th>
            <th className="py-2 text-right font-medium">Accuracy</th>
            <th className="py-2 text-right font-medium">Automatic</th>
            <th className="py-2 text-right font-medium">To review</th>
            <th className="py-2 text-right font-medium">Accuracy when automatic</th>
            <th className="py-2 text-right font-medium">Old method</th>
          </tr>
        </thead>
        <tbody>
          {Object.entries(summary.segments).map(([name, segment]) => (
            <tr key={name} className="border-b border-[#f3f5f2] last:border-0 tabular-nums">
              <td className="py-2 text-[#2c3b34]">{segmentNames[name] ?? name}</td>
              <td className="py-2 text-right text-slate-500">{segment.rows ?? '—'}</td>
              <td className="py-2 text-right text-slate-500">{percent(segment.accuracy)}</td>
              <td className="py-2 text-right text-slate-500">{percent(segment.auto_categorized_share)}</td>
              <td className="py-2 text-right text-slate-500">{percent(segment.review_share)}</td>
              <td className="py-2 text-right font-semibold text-[#2c3b34]">{percent(segment.accuracy_when_auto)}</td>
              <td className="py-2 text-right text-slate-500">{percent(segment.old_method_accuracy)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-2 text-[10px] text-slate-400">
        Review threshold {summary.threshold ?? '—'}
        {summary.generated_at ? ` · measured ${new Date(summary.generated_at).toLocaleDateString('en-IN')}` : ''}
        {summary.warning ? ` · ${summary.warning}` : ''}
      </p>
    </div>
  )
}
