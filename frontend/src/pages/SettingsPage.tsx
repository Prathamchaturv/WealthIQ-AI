import { useEffect, useState } from 'react'
import { BellRing, Download, LockKeyhole, Send } from 'lucide-react'
import {
  checkAlertsNow,
  getAlertPreferences,
  getPushConfig,
  sendTestPush,
  updateAlertPreferences,
  type AlertPreferences,
  type PushConfig,
} from '../lib/finance'
import { canInstall, disablePush, enablePush, installApp, isInstalled, onInstallAvailable, pushSupported } from '../lib/pwa'
import { PageHeader } from './PageHeader'

const ALERT_OPTIONS: { key: keyof Omit<AlertPreferences, 'push_enabled'>; label: string; description: string }[] = [
  { key: 'bill_reminders', label: 'Upcoming and overdue bills', description: 'Three days before a tracked bill is due, and when it is overdue.' },
  { key: 'shortfall_warnings', label: 'Predicted shortfall', description: 'When the Twin gives a 10% or higher chance of going below zero within 60 days.' },
  { key: 'budget_overruns', label: 'Budget overruns', description: 'When a category reaches 80% and 100% of its monthly limit.' },
  { key: 'goal_milestones', label: 'Goal milestones', description: 'At 25%, 50%, 75% and 100% of a goal, and when a goal falls behind pace.' },
  { key: 'other_insights', label: 'Other insights', description: 'Spending changes, money leaks, price increases and savings opportunities.' },
]

function Toggle({ checked, onChange, label, disabled }: { checked: boolean; onChange: (value: boolean) => void; label: string; disabled?: boolean }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={`relative h-6 w-11 shrink-0 rounded-full transition-colors disabled:opacity-50 ${checked ? 'bg-[#16845b]' : 'bg-[#cfd6d1]'}`}
    >
      <span className={`absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition-all ${checked ? 'left-[22px]' : 'left-0.5'}`} />
    </button>
  )
}

export function SettingsPage() {
  const [preferences, setPreferences] = useState<AlertPreferences | null>(null)
  const [push, setPush] = useState<PushConfig | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [status, setStatus] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [installable, setInstallable] = useState(canInstall())

  useEffect(() => {
    let active = true
    Promise.all([getAlertPreferences(), getPushConfig()])
      .then(([nextPreferences, nextPush]) => {
        if (!active) return
        setPreferences(nextPreferences)
        setPush(nextPush)
      })
      .catch((requestError: unknown) => {
        if (active) setError(requestError instanceof Error ? requestError.message : 'Unable to load alert settings.')
      })
    const stop = onInstallAvailable(() => setInstallable(true))
    return () => {
      active = false
      stop()
    }
  }, [])

  async function run(action: () => Promise<string | null>) {
    setBusy(true)
    setError(null)
    setStatus(null)
    try {
      setStatus(await action())
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Something went wrong.')
    } finally {
      setBusy(false)
    }
  }

  const togglePreference = (key: keyof AlertPreferences, value: boolean) =>
    run(async () => {
      setPreferences(await updateAlertPreferences({ [key]: value }))
      return null
    })

  const togglePush = (value: boolean) =>
    run(async () => {
      if (value) {
        await enablePush()
      } else {
        await disablePush()
        await updateAlertPreferences({ push_enabled: false })
      }
      const [nextPreferences, nextPush] = await Promise.all([getAlertPreferences(), getPushConfig()])
      setPreferences(nextPreferences)
      setPush(nextPush)
      return value ? 'Browser push is on for this device.' : 'Browser push is off.'
    })

  return (
    <div>
      <PageHeader
        eyebrow="Your preferences"
        title="Settings"
        description="Choose which alerts you get and how. Alerts are never repeated for the same event."
      />

      {error && <p role="alert" className="mb-4 rounded-xl border border-[#f1d8d2] bg-[#fff7f5] px-4 py-3 text-xs text-[#a64e43]">{error}</p>}
      {status && <p role="status" className="mb-4 rounded-xl border border-[#dcebe1] bg-[#f2f8f4] px-4 py-3 text-xs text-[#28704e]">{status}</p>}

      <section aria-labelledby="alert-types-title" className="rounded-2xl border border-[#e7e9e4] bg-white p-5 sm:p-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 id="alert-types-title" className="text-sm font-semibold text-[#293a32]">Alerts</h2>
            <p className="mt-1 text-xs text-slate-500">Alerts are checked every hour and appear under the bell icon.</p>
          </div>
          <button
            type="button"
            disabled={busy}
            onClick={() =>
              void run(async () => {
                const result = await checkAlertsNow()
                return result.created
                  ? `${result.created} new alert${result.created === 1 ? '' : 's'}${result.pushed ? `, ${result.pushed} sent as push` : ''}.`
                  : 'No new alerts right now.'
              })
            }
            className="inline-flex items-center gap-2 whitespace-nowrap rounded-xl border border-[#cfe2d5] bg-white px-3.5 py-2 text-xs font-semibold text-[#16845b] hover:bg-[#f2f8f4] disabled:opacity-50"
          >
            <BellRing size={14} aria-hidden="true" /> Check now
          </button>
        </div>
        {!preferences ? (
          <div className="mt-4 space-y-2" aria-label="Loading alert settings">
            {[0, 1, 2].map((row) => <div key={row} className="h-12 animate-pulse rounded-lg bg-[#f1f3ef]" />)}
          </div>
        ) : (
          <ul className="mt-4 divide-y divide-[#eef1ec]">
            {ALERT_OPTIONS.map((option) => (
              <li key={option.key} className="flex items-center justify-between gap-4 py-3">
                <div>
                  <p className="text-sm font-medium text-[#293a32]">{option.label}</p>
                  <p className="mt-0.5 text-[11px] leading-4 text-slate-500">{option.description}</p>
                </div>
                <Toggle
                  label={option.label}
                  checked={preferences[option.key]}
                  disabled={busy}
                  onChange={(value) => void togglePreference(option.key, value)}
                />
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="push-title" className="mt-5 rounded-2xl border border-[#e7e9e4] bg-white p-5 sm:p-6">
        <h2 id="push-title" className="text-sm font-semibold text-[#293a32]">Browser push and app install</h2>
        <div className="mt-4 flex items-center justify-between gap-4">
          <div>
            <p className="text-sm font-medium text-[#293a32]">Push notifications on this device</p>
            <p className="mt-0.5 text-[11px] leading-4 text-slate-500">
              {!pushSupported()
                ? 'This browser does not support push notifications.'
                : push && !push.available
                  ? push.message
                  : 'Alerts you have switched on above are also sent to this browser, even when WealthIQ is closed.'}
            </p>
          </div>
          <Toggle
            label="Push notifications"
            checked={Boolean(preferences?.push_enabled && push && push.subscriptions > 0)}
            disabled={busy || !pushSupported() || !push?.available || !preferences}
            onChange={(value) => void togglePush(value)}
          />
        </div>
        <div className="mt-4 flex flex-wrap gap-2">
          <button
            type="button"
            disabled={busy || !preferences?.push_enabled || !push?.subscriptions}
            onClick={() =>
              void run(async () => {
                const result = await sendTestPush()
                return result.pushed ? 'Test notification sent.' : 'The push service did not accept the test. Try turning push off and on.'
              })
            }
            className="inline-flex items-center gap-2 rounded-xl border border-[#e5e9e3] px-3.5 py-2 text-xs font-semibold text-slate-600 disabled:opacity-50"
          >
            <Send size={13} aria-hidden="true" /> Send a test
          </button>
          {isInstalled() ? (
            <span className="rounded-xl bg-[#f2f8f4] px-3.5 py-2 text-xs font-medium text-[#28704e]">Installed as an app</span>
          ) : installable ? (
            <button
              type="button"
              onClick={() => void installApp().then((accepted) => setInstallable(!accepted && canInstall()))}
              className="inline-flex items-center gap-2 rounded-xl bg-[#16845b] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[#116e4b]"
            >
              <Download size={13} aria-hidden="true" /> Install WealthIQ
            </button>
          ) : (
            <p className="self-center text-[11px] text-slate-500">
              To install, use your browser menu: “Install app” or “Add to Home screen”.
            </p>
          )}
        </div>
      </section>

      <div className="mt-5 flex items-start gap-3 rounded-xl border border-[#e7e9e4] bg-[#f7f8f5] p-4">
        <LockKeyhole size={16} className="mt-0.5 shrink-0 text-[#71847a]" aria-hidden="true" />
        <div>
          <h2 className="text-xs font-semibold text-[#43544b]">Your information stays yours</h2>
          <p className="mt-1 text-[11px] leading-5 text-slate-500">
            Financial records are stored in your WealthIQ account. Push messages go through your browser's push
            service, encrypted for this device. No real bank account is connected; the Setu option uses sandbox mock data.
          </p>
        </div>
      </div>
    </div>
  )
}
