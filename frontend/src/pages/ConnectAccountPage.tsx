import { useCallback, useEffect, useState } from 'react'
import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  FileUp,
  Landmark,
  Link2,
  Plus,
  RefreshCw,
  ShieldCheck,
  Unplug,
  ExternalLink,
} from 'lucide-react'
import { LoadingState } from '../components/LoadingState'
import {
  connectDemoProvider,
  createSetuConsent,
  disconnectProviderConnection,
  getProviderCatalog,
  getProviderConnections,
  refreshProviderConnection,
} from '../lib/finance'
import type {
  ProviderCatalog,
  ProviderConnection,
} from '../lib/finance'
import type { PageId } from '../types'
import { PageHeader } from './PageHeader'

type ConnectAccountPageProps = {
  onNavigate: (page: PageId) => void
}

function formattedDate(value: string | null): string {
  if (!value) return 'Not synced yet'
  return new Date(value).toLocaleString('en-IN', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  })
}

export function ConnectAccountPage({ onNavigate }: ConnectAccountPageProps) {
  const [catalog, setCatalog] = useState<ProviderCatalog | null>(null)
  const [connections, setConnections] = useState<ProviderConnection[]>([])
  const [loading, setLoading] = useState(true)
  const [busyConnection, setBusyConnection] = useState<string | null>(null)
  const [busyAction, setBusyAction] = useState<'connect' | 'setu' | null>(null)
  const [vua, setVua] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const refresh = useCallback(async () => {
    setError(null)
    try {
      const [nextCatalog, nextConnections] = await Promise.all([
        getProviderCatalog(),
        getProviderConnections(),
      ])
      setCatalog(nextCatalog)
      setConnections(nextConnections)
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : 'Unable to load provider options.',
      )
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    let active = true
    Promise.all([getProviderCatalog(), getProviderConnections()])
      .then(([nextCatalog, nextConnections]) => {
        if (active) {
          setCatalog(nextCatalog)
          setConnections(nextConnections)
        }
      })
      .catch((requestError: unknown) => {
        if (active) {
          setError(
            requestError instanceof Error
              ? requestError.message
              : 'Unable to load provider options.',
          )
        }
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [])

  async function connectDemo() {
    setBusyAction('connect')
    setError(null)
    setNotice(null)
    try {
      const result = await connectDemoProvider()
      setNotice(
        `Sandbox connected. Imported ${result.imported_count} synthetic transactions; no bank was contacted.`,
      )
      await refresh()
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : 'Unable to connect the sandbox.',
      )
    } finally {
      setBusyAction(null)
    }
  }

  async function refreshConnection(connection: ProviderConnection) {
    setBusyConnection(connection.id)
    setError(null)
    setNotice(null)
    try {
      const result = await refreshProviderConnection(connection.id)
      if (connection.provider_id === 'setu_aa') {
        const next = result.connection
        setNotice(
          next.status === 'pending'
            ? `Consent is still ${next.external_status?.toLowerCase() ?? 'pending'}. Approve it on Setu's page, then check again.`
            : next.status === 'disconnected'
              ? `Consent ${next.external_status?.toLowerCase() ?? 'closed'}; nothing was imported.`
              : `Setu sandbox: ${result.imported_count} new transactions imported, ${result.duplicate_count} duplicates skipped. All of it is sandbox mock data.`,
        )
      } else {
        setNotice(
          result.imported_count > 0
            ? `Sandbox refresh added ${result.imported_count} synthetic transactions.`
            : `Sandbox refresh complete. ${result.duplicate_count} sample transactions were already in your ledger.`,
        )
      }
      await refresh()
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : 'Unable to refresh this provider.',
      )
    } finally {
      setBusyConnection(null)
    }
  }

  async function disconnect(connection: ProviderConnection) {
    if (
      !window.confirm(
        'Disconnect this sandbox? Its account will be marked inactive; imported history will remain in your records.',
      )
    ) {
      return
    }
    setBusyConnection(connection.id)
    setError(null)
    setNotice(null)
    try {
      await disconnectProviderConnection(connection.id)
      setNotice('Sandbox disconnected. Its imported transaction history was retained.')
      await refresh()
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : 'Unable to disconnect this provider.',
      )
    } finally {
      setBusyConnection(null)
    }
  }

  async function startSetuConsent() {
    setBusyAction('setu')
    setError(null)
    setNotice(null)
    try {
      const connection = await createSetuConsent({ vua: vua.trim() })
      if (connection.consent_url) window.open(connection.consent_url, '_blank', 'noopener,noreferrer')
      setNotice("Consent created. Approve it on Setu's sandbox page (opened in a new tab), then press Check status below.")
      await refresh()
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Unable to start a Setu consent.')
    } finally {
      setBusyAction(null)
    }
  }

  const setu = catalog?.providers.find((provider) => provider.provider_id === 'setu_aa')
  const hasOpenSetu = connections.some(
    (connection) => connection.provider_id === 'setu_aa' && connection.status !== 'disconnected',
  )

  const hasActiveSandbox = connections.some(
    (connection) =>
      connection.provider_id === 'demo_sandbox' &&
      connection.status === 'active',
  )

  return (
    <div>
      <PageHeader
        eyebrow="Bring your records together"
        title="Connect Account"
        description="Choose manual tracking, a reviewed CSV import, or a clearly labeled sandbox connection."
      />

      {error && (
        <p role="alert" className="mb-4 rounded-xl border border-[#f1d8d2] bg-[#fff7f5] px-4 py-3 text-xs leading-5 text-[#a64e43]">
          {error}
        </p>
      )}
      {notice && (
        <p role="status" className="mb-4 rounded-xl border border-[#dcebe0] bg-[#f2f8f2] px-4 py-3 text-xs leading-5 text-[#477258]">
          {notice}
        </p>
      )}

      {loading ? (
        <section className="rounded-2xl border border-[#e7e9e4] bg-white">
          <LoadingState label="Loading account connection options" rows={3} />
        </section>
      ) : (
        <>
          <section className="grid gap-4 lg:grid-cols-3">
            <article className="flex flex-col rounded-2xl border border-[#e7e9e4] bg-white p-5 shadow-[0_1px_2px_rgba(27,39,35,0.03)]">
              <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#edf4ee] text-[#43805c]">
                <Plus size={19} aria-hidden="true" />
              </span>
              <h2 className="mt-4 text-sm font-semibold text-[#293a32]">Add a manual account</h2>
              <p className="mt-2 flex-1 text-xs leading-5 text-slate-500">
                Record an account balance yourself. You control the institution name, account type and opening balance.
              </p>
              <button
                type="button"
                onClick={() => onNavigate('accounts')}
                className="mt-5 inline-flex w-fit items-center gap-2 rounded-xl border border-[#e5e9e3] bg-white px-3.5 py-2.5 text-xs font-semibold text-[#52645a] hover:bg-[#f6f8f5]"
              >
                Open accounts <ArrowRight size={14} aria-hidden="true" />
              </button>
            </article>

            <article className="flex flex-col rounded-2xl border border-[#e7e9e4] bg-white p-5 shadow-[0_1px_2px_rgba(27,39,35,0.03)]">
              <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#f1f3f5] text-[#5b6977]">
                <FileUp size={19} aria-hidden="true" />
              </span>
              <h2 className="mt-4 text-sm font-semibold text-[#293a32]">Import a CSV statement</h2>
              <p className="mt-2 flex-1 text-xs leading-5 text-slate-500">
                Upload, map columns, preview and validate rows before importing. The file is handled as a one-time import, not a live connection.
              </p>
              <button
                type="button"
                onClick={() => onNavigate('transactions')}
                className="mt-5 inline-flex w-fit items-center gap-2 rounded-xl border border-[#e5e9e3] bg-white px-3.5 py-2.5 text-xs font-semibold text-[#52645a] hover:bg-[#f6f8f5]"
              >
                Open transaction imports <ArrowRight size={14} aria-hidden="true" />
              </button>
            </article>

            <article className="flex flex-col rounded-2xl border border-[#dcebe0] bg-[#fbfdfb] p-5 shadow-[0_1px_2px_rgba(27,39,35,0.03)]">
              <div className="flex items-start justify-between gap-3">
                <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#e8f3ec] text-[#16845b]">
                  <Landmark size={19} aria-hidden="true" />
                </span>
                <span className="inline-flex items-center gap-1 rounded-full border border-[#dcebe0] bg-white px-2.5 py-1 text-[9px] font-semibold uppercase tracking-wide text-[#477258]">
                  <ShieldCheck size={11} aria-hidden="true" />
                  Sandbox
                </span>
              </div>
              <h2 className="mt-4 text-sm font-semibold text-[#293a32]">Connect demo bank</h2>
              <p className="mt-2 flex-1 text-xs leading-5 text-slate-500">
                Imports synthetic INR test accounts and transactions for demonstrations. This never accesses a real bank or uses bank credentials.
              </p>
              <button
                type="button"
                onClick={() => void connectDemo()}
                disabled={busyAction !== null || hasActiveSandbox}
                className="mt-5 inline-flex w-fit items-center gap-2 rounded-xl bg-[#16845b] px-3.5 py-2.5 text-xs font-semibold text-white transition hover:bg-[#116e4b] disabled:cursor-not-allowed disabled:opacity-55"
              >
                {hasActiveSandbox ? (
                  <>
                    <CheckCircle2 size={14} aria-hidden="true" />
                    Sandbox connected
                  </>
                ) : (
                  <>
                    <Link2 size={14} aria-hidden="true" />
                    {busyAction === 'connect' ? 'Connecting…' : 'Connect sandbox'}
                  </>
                )}
              </button>
            </article>
          </section>

          {setu && (
            <section aria-labelledby="setu-title" className="mt-4 rounded-2xl border border-[#e7e9e4] bg-white p-5 sm:p-6">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="flex min-w-0 items-start gap-3">
                  <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-[#eef1f7] text-[#4d5f86]">
                    <Landmark size={19} aria-hidden="true" />
                  </span>
                  <div className="min-w-0">
                    <h2 id="setu-title" className="text-sm font-semibold text-[#293a32]">{setu.display_name}</h2>
                    <p className="mt-1 max-w-2xl text-xs leading-5 text-slate-500">{setu.description}</p>
                  </div>
                </div>
                <span className="rounded-full border border-[#efe2c9] bg-[#fffdf7] px-2.5 py-1 text-[10px] font-semibold text-[#8a5f25]">
                  {setu.data_label ?? 'Sandbox mock data'}
                </span>
              </div>
              {!setu.available ? (
                <div className="mt-4 rounded-xl bg-[#f7f8f5] px-4 py-3 text-[11px] leading-5 text-slate-600">
                  Not set up on this server. It needs these settings in the backend .env file:{' '}
                  <span className="font-mono text-[10px]">{setu.missing_settings?.join(', ')}</span>. The values come from
                  Setu's Bridge dashboard; never commit them.
                </div>
              ) : (
                <form
                  className="mt-4 flex flex-col gap-2 sm:flex-row sm:items-end"
                  onSubmit={(event) => {
                    event.preventDefault()
                    void startSetuConsent()
                  }}
                >
                  <label className="block flex-1 text-xs font-medium text-[#52645a]">
                    Mobile number or AA handle
                    <input
                      required
                      value={vua}
                      onChange={(event) => setVua(event.target.value)}
                      pattern="[0-9]{10}(@[a-z0-9]{2,30})?"
                      placeholder="9999999999@onemoney"
                      className="mt-1.5 w-full rounded-xl border border-[#e5e9e3] px-3 py-2.5 text-sm"
                    />
                  </label>
                  <button
                    type="submit"
                    disabled={busyAction !== null || hasOpenSetu}
                    className="inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-xl bg-[#16845b] px-3.5 py-2.5 text-xs font-semibold text-white hover:bg-[#116e4b] disabled:opacity-55"
                  >
                    <Link2 size={14} aria-hidden="true" />
                    {hasOpenSetu ? 'Consent already open' : busyAction === 'setu' ? 'Creating consent…' : 'Start consent'}
                  </button>
                </form>
              )}
            </section>
          )}

          <section className="mt-7 rounded-2xl border border-[#e7e9e4] bg-white p-5 sm:p-6">
            <div className="flex flex-wrap items-end justify-between gap-3">
              <div>
                <h2 className="text-sm font-semibold text-[#2c3b34]">Provider connections</h2>
                <p className="mt-1 text-xs text-slate-500">
                  Sandbox connections are isolated to your signed-in account. Disconnecting deactivates the linked account but retains its transaction history.
                </p>
              </div>
              <span className="text-[10px] font-medium text-slate-400">
                {connections.length} {connections.length === 1 ? 'connection' : 'connections'}
              </span>
            </div>

            {connections.length === 0 ? (
              <div className="mt-4 rounded-xl border border-dashed border-[#dfe5dd] bg-[#fafbf9] px-4 py-7 text-center">
                <p className="text-xs font-medium text-[#52645a]">No provider connections yet</p>
                <p className="mt-1 text-[11px] text-slate-400">
                  Manual accounts and one-time CSV imports remain available.
                </p>
              </div>
            ) : (
              <ul className="mt-4 divide-y divide-[#edf0eb]">
                {connections.map((connection) => (
                  <li
                    key={connection.id}
                    className="flex flex-col gap-3 py-4 sm:flex-row sm:items-center sm:justify-between"
                  >
                    <div className="flex min-w-0 items-start gap-3">
                      <span className={`mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-xl ${
                        connection.status === 'active'
                          ? 'bg-[#eaf4ed] text-[#16845b]'
                          : 'bg-[#f1f3f1] text-slate-400'
                      }`}>
                        <Landmark size={16} aria-hidden="true" />
                      </span>
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <h3 className="truncate text-xs font-semibold text-[#35463d]">
                            {connection.display_name}
                          </h3>
                          <span className={`rounded-full px-2 py-0.5 text-[9px] font-semibold ${
                            connection.status === 'active'
                              ? 'bg-[#eaf4ed] text-[#477258]'
                              : 'bg-[#f1f3f1] text-slate-500'
                          }`}>
                            {connection.status}
                          </span>
                          <span className="rounded-full border border-[#e5e9e3] px-2 py-0.5 text-[9px] font-medium text-slate-500">
                            {connection.data_label ?? connection.connection_mode}
                          </span>
                          {connection.external_status && (
                            <span className="text-[9px] font-medium text-slate-400">Consent: {connection.external_status.toLowerCase()}</span>
                          )}
                        </div>
                        <p className="mt-1 text-[10px] leading-4 text-slate-400">
                          {connection.account_count} linked {connection.account_count === 1 ? 'account' : 'accounts'}
                          {' · '}Last synced {formattedDate(connection.last_synced_at)}
                        </p>
                      </div>
                    </div>
                    {connection.status === 'pending' && connection.provider_id === 'setu_aa' && (
                      <div className="flex shrink-0 flex-wrap items-center gap-2 pl-12 sm:pl-0">
                        {connection.consent_url && (
                          <a
                            href={connection.consent_url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex items-center gap-1.5 rounded-lg border border-[#e5e9e3] bg-white px-3 py-2 text-[10px] font-semibold text-[#52645a] hover:bg-[#f6f8f5]"
                          >
                            <ExternalLink size={12} aria-hidden="true" /> Approve on Setu
                          </a>
                        )}
                        <button
                          type="button"
                          onClick={() => void refreshConnection(connection)}
                          disabled={busyConnection !== null}
                          className="inline-flex items-center gap-1.5 rounded-lg border border-[#e5e9e3] bg-white px-3 py-2 text-[10px] font-semibold text-[#52645a] hover:bg-[#f6f8f5] disabled:opacity-50"
                        >
                          <RefreshCw size={12} aria-hidden="true" />
                          {busyConnection === connection.id ? 'Checking…' : 'Check status'}
                        </button>
                        <button
                          type="button"
                          onClick={() => void disconnect(connection)}
                          disabled={busyConnection !== null}
                          className="inline-flex items-center gap-1.5 rounded-lg border border-[#f0dfda] bg-white px-3 py-2 text-[10px] font-semibold text-[#a45146] hover:bg-[#fff7f5] disabled:opacity-50"
                        >
                          <Unplug size={12} aria-hidden="true" /> Cancel
                        </button>
                      </div>
                    )}
                    {connection.status === 'active' && (
                      <div className="flex shrink-0 items-center gap-2 pl-12 sm:pl-0">
                        <button
                          type="button"
                          onClick={() => void refreshConnection(connection)}
                          disabled={busyConnection !== null}
                          className="inline-flex items-center gap-1.5 rounded-lg border border-[#e5e9e3] bg-white px-3 py-2 text-[10px] font-semibold text-[#52645a] hover:bg-[#f6f8f5] disabled:opacity-50"
                        >
                          <RefreshCw size={12} aria-hidden="true" />
                          {busyConnection === connection.id ? 'Refreshing…' : 'Refresh'}
                        </button>
                        <button
                          type="button"
                          onClick={() => void disconnect(connection)}
                          disabled={busyConnection !== null}
                          className="inline-flex items-center gap-1.5 rounded-lg border border-[#f0dfda] bg-white px-3 py-2 text-[10px] font-semibold text-[#a45146] hover:bg-[#fff7f5] disabled:opacity-50"
                        >
                          <Unplug size={12} aria-hidden="true" />
                          Disconnect
                        </button>
                      </div>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </section>

          <aside className="mt-5 flex items-start gap-3 rounded-xl border border-[#e7e9e4] bg-[#f7f8f5] px-4 py-3.5">
            <AlertCircle size={15} className="mt-0.5 shrink-0 text-[#77877d]" aria-hidden="true" />
            <div>
              <h2 className="text-[11px] font-semibold text-[#43544b]">
                Live bank connections are not enabled
              </h2>
              <p className="mt-1 text-[11px] leading-5 text-slate-500">
                {catalog?.real_provider_note ??
                  'No real bank provider is configured. Use manual records, reviewed CSV files, or synthetic sandbox data.'}
              </p>
            </div>
          </aside>
        </>
      )}
    </div>
  )
}
