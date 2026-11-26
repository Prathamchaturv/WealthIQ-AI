import { LockKeyhole, Settings2 } from 'lucide-react'
import { EmptyState } from '../components/EmptyState'
import { PageHeader } from './PageHeader'

export function SettingsPage() {
  return (
    <div>
      <PageHeader
        eyebrow="Your preferences"
        title="Settings"
        description="Account and application preferences will live here as the product grows."
      />

      <section className="overflow-hidden rounded-2xl border border-[#e7e9e4] bg-white shadow-[0_1px_2px_rgba(27,39,35,0.03)]">
        <EmptyState
          icon={Settings2}
          title="Preferences are not available yet"
          description="Your sign-in profile is stored securely. Personal preferences and additional account controls will be added in a later phase."
        />
      </section>

      <div className="mt-5 flex items-start gap-3 rounded-xl border border-[#e7e9e4] bg-[#f7f8f5] p-4">
        <LockKeyhole
          size={16}
          className="mt-0.5 shrink-0 text-[#71847a]"
          aria-hidden="true"
        />
        <div>
          <h2 className="text-xs font-semibold text-[#43544b]">
            Your information stays yours
          </h2>
          <p className="mt-1 text-[11px] leading-5 text-slate-500">
            Financial records are stored in your WealthIQ account. No external
            financial accounts are connected, and preference controls are not
            implemented yet.
          </p>
        </div>
      </div>
    </div>
  )
}
