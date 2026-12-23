import {
  BarChart3,
  BellRing,
  CalendarDays,
  ChartNoAxesCombined,
  CircleDollarSign,
  ClipboardCheck,
  CreditCard,
  Gauge,
  Home,
  Lightbulb,
  Link2,
  Settings,
  Sparkles,
  Target,
  WalletCards,
  X,
} from 'lucide-react'
import type { LucideIcon } from 'lucide-react'
import type { PageId } from '../types'

type NavItem = {
  id: PageId
  label: string
  icon: LucideIcon
}

const navigation: NavItem[] = [
  { id: 'overview', label: 'Overview', icon: Home },
  { id: 'transactions', label: 'Transactions', icon: CreditCard },
  { id: 'review', label: 'Review Queue', icon: ClipboardCheck },
  { id: 'accuracy', label: 'AI Accuracy', icon: Gauge },
  { id: 'accounts', label: 'Accounts', icon: WalletCards },
  { id: 'connect', label: 'Connect Account', icon: Link2 },
  { id: 'budgets', label: 'Budgets', icon: BarChart3 },
  { id: 'bills', label: 'Bills & Subscriptions', icon: CalendarDays },
  { id: 'forecasts', label: 'Forecasts', icon: ChartNoAxesCombined },
  { id: 'twin', label: 'WealthIQ Twin', icon: Sparkles },
  { id: 'goals', label: 'Savings Goals', icon: Target },
  { id: 'insights', label: 'AI Insights', icon: Lightbulb },
]

type SidebarProps = {
  activePage: PageId
  onNavigate: (page: PageId) => void
  demoMode: boolean
  reviewCount?: number
  mobile?: boolean
  onClose?: () => void
}

export function Sidebar({
  activePage,
  onNavigate,
  demoMode,
  reviewCount = 0,
  mobile = false,
  onClose,
}: SidebarProps) {
  return (
    <aside
      className={`${
        mobile
          ? 'fixed inset-y-0 left-0 z-50 flex w-[280px] lg:hidden'
          : 'sticky top-0 hidden h-screen w-[248px] shrink-0 flex-col lg:flex'
      } border-r border-[#e7e9e4] bg-white`}
      aria-label="Main navigation"
    >
      <div className="flex h-[72px] items-center justify-between border-b border-[#edf0eb] px-5">
        <div className="flex items-center gap-2.5">
          <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#e8f3ec] text-[#16845b]">
            <ChartNoAxesCombined size={19} strokeWidth={2} aria-hidden="true" />
          </span>
          <span className="leading-tight">
            <span className="block text-[15px] font-bold tracking-[-0.03em] text-[#21372e]">
              wealth<span className="text-[#16845b]">IQ</span>
              <span className="ml-1 text-[10px] font-semibold tracking-normal text-[#718078]">
                AI
              </span>
            </span>
            <span className="mt-0.5 block text-[9px] font-semibold uppercase tracking-[0.17em] text-slate-400">
              Personal finance
            </span>
          </span>
        </div>
        {mobile && (
          <button
            type="button"
            onClick={onClose}
            aria-label="Close navigation"
            className="flex h-9 w-9 items-center justify-center rounded-lg text-slate-500 hover:bg-[#f3f5f2] lg:hidden"
          >
            <X size={18} aria-hidden="true" />
          </button>
        )}
      </div>

      <div className="flex-1 overflow-y-auto px-3 py-5">
        <p className="px-3 pb-2 text-[10px] font-semibold uppercase tracking-[0.13em] text-slate-400">
          Workspace
        </p>
        <nav className="space-y-1">
          {navigation.map((item) => (
            <NavButton
              key={item.id}
              item={item}
              badge={item.id === 'review' ? reviewCount : 0}
              active={activePage === item.id}
              onClick={() => {
                onNavigate(item.id)
                onClose?.()
              }}
            />
          ))}
        </nav>

        <div className="mb-2 mt-7 border-t border-[#edf0eb] pt-5">
          <p className="px-3 pb-2 text-[10px] font-semibold uppercase tracking-[0.13em] text-slate-400">
            Preferences
          </p>
          <NavButton
            item={{ id: 'settings', label: 'Settings', icon: Settings }}
            active={activePage === 'settings'}
            onClick={() => {
              onNavigate('settings')
              onClose?.()
            }}
          />
        </div>
      </div>

      <div className="border-t border-[#edf0eb] p-4">
        <div className="rounded-xl border border-[#e8eee8] bg-[#f7faf7] p-3.5">
          <div className="flex items-center gap-2">
            <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-white text-[#16845b] shadow-sm">
              <BellRing size={14} aria-hidden="true" />
            </span>
            <div>
              <p className="text-[11px] font-semibold text-[#33483d]">
                {demoMode ? 'Demo data loaded' : 'Personal workspace'}
              </p>
              <p className="mt-0.5 text-[10px] text-slate-500">
                {demoMode ? 'Synthetic sample ledger' : 'Manual, CSV + sandbox available'}
              </p>
            </div>
          </div>
          <div className="mt-3 flex items-center gap-1.5 border-t border-[#e7eee7] pt-2.5 text-[10px] text-slate-400">
            <CircleDollarSign size={12} aria-hidden="true" />
            No live bank connections
          </div>
        </div>
      </div>
    </aside>
  )
}

function NavButton({
  item,
  active,
  onClick,
  badge = 0,
}: {
  item: NavItem
  active: boolean
  badge?: number
  onClick: () => void
}) {
  const Icon = item.icon

  return (
    <button
      type="button"
      onClick={onClick}
      aria-current={active ? 'page' : undefined}
      className={`group flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-left text-[13px] font-medium transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#16845b] ${
        active
          ? 'bg-[#eaf4ed] text-[#16734f]'
          : 'text-slate-500 hover:bg-[#f6f7f4] hover:text-[#33443b]'
      }`}
    >
      <Icon
        size={17}
        strokeWidth={active ? 2 : 1.8}
        className={active ? 'text-[#16845b]' : 'text-slate-400 group-hover:text-slate-600'}
        aria-hidden="true"
      />
      {item.label}
      {badge > 0 && (
        <span
          className="ml-auto rounded-full bg-[#faf2e5] px-1.5 py-0.5 text-[10px] font-semibold tabular-nums text-[#a87330]"
          aria-label={`${badge} waiting for review`}
        >
          {badge > 99 ? '99+' : badge}
        </span>
      )}
      {active && <span className={`${badge > 0 ? 'ml-1.5' : 'ml-auto'} h-1.5 w-1.5 rounded-full bg-[#16845b]`} />}
    </button>
  )
}
