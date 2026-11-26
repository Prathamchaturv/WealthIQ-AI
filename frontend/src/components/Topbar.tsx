import { useCallback, useEffect, useState } from 'react'
import {
  Bell,
  Check,
  ChevronDown,
  LogOut,
  Menu,
  RefreshCw,
  Search,
  Settings,
  WalletCards,
  X,
} from 'lucide-react'
import type { FormEvent } from 'react'
import {
  getNotifications,
  markAllNotificationsRead,
  markNotificationRead,
} from '../lib/finance'
import type { FinanceNotification } from '../lib/finance'
import type { AuthUser, PageId } from '../types'

type TopbarProps = {
  title: string
  activePage: PageId
  user: AuthUser
  query: string
  onQueryChange: (value: string) => void
  onNavigate: (page: PageId) => void
  onMenuClick: () => void
  onSignOut: () => void
  signingOut: boolean
  signOutError: string | null
  demoMode: boolean
}

export function Topbar({
  title,
  activePage,
  user,
  query,
  onQueryChange,
  onNavigate,
  onMenuClick,
  onSignOut,
  signingOut,
  signOutError,
  demoMode,
}: TopbarProps) {
  const [notificationOpen, setNotificationOpen] = useState(false)
  const [notifications, setNotifications] = useState<FinanceNotification[]>([])
  const [unreadCount, setUnreadCount] = useState(0)
  const [notificationsLoading, setNotificationsLoading] = useState(false)
  const [notificationError, setNotificationError] = useState<string | null>(null)
  const [profileOpen, setProfileOpen] = useState(false)
  const [searchOpen, setSearchOpen] = useState(false)
  const firstName = user.full_name.split(/\s+/)[0] || user.full_name
  const initials = user.full_name
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? '')
    .join('')

  const loadNotifications = useCallback(async () => {
    setNotificationsLoading(true)
    setNotificationError(null)
    try {
      const result = await getNotifications()
      setNotifications(result.items)
      setUnreadCount(result.unread_count)
    } catch (error) {
      setNotificationError(
        error instanceof Error ? error.message : 'Unable to load notifications.',
      )
    } finally {
      setNotificationsLoading(false)
    }
  }, [])

  useEffect(() => {
    let active = true
    getNotifications()
      .then((result) => {
        if (active) {
          setNotifications(result.items)
          setUnreadCount(result.unread_count)
        }
      })
      .catch((error: unknown) => {
        if (active) {
          setNotificationError(
            error instanceof Error ? error.message : 'Unable to load notifications.',
          )
        }
      })
    return () => {
      active = false
    }
  }, [])

  async function markRead(notification: FinanceNotification) {
    if (notification.is_read) return
    try {
      await markNotificationRead(notification.id)
      setNotifications((items) =>
        items.map((item) =>
          item.id === notification.id ? { ...item, is_read: true } : item,
        ),
      )
      setUnreadCount((count) => Math.max(0, count - 1))
    } catch (error) {
      setNotificationError(
        error instanceof Error ? error.message : 'Unable to update notification.',
      )
    }
  }

  async function markAllRead() {
    try {
      await markAllNotificationsRead()
      setNotifications((items) => items.map((item) => ({ ...item, is_read: true })))
      setUnreadCount(0)
    } catch (error) {
      setNotificationError(
        error instanceof Error ? error.message : 'Unable to update notifications.',
      )
    }
  }

  async function openNotification(notification: FinanceNotification) {
    if (!notification.is_read) await markRead(notification)
    setNotificationOpen(false)
    onNavigate(notification.related_page ?? 'insights')
  }

  function submitSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setSearchOpen(false)
    onNavigate('transactions')
  }

  return (
    <header className="sticky top-0 z-30 flex min-h-[72px] items-center justify-between gap-2 border-b border-[#e7e9e4] bg-[#fffefa]/95 px-3 backdrop-blur-sm sm:px-6 lg:px-9">
        <div className="flex min-w-0 items-center gap-2 sm:gap-3">
        <button
          type="button"
          onClick={onMenuClick}
          aria-label="Open navigation"
          className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg text-slate-500 hover:bg-[#f1f3ef] lg:hidden"
        >
          <Menu size={19} aria-hidden="true" />
        </button>
        <div className="min-w-0">
          <div className="mb-0.5 hidden items-center gap-1.5 text-[10px] font-medium text-slate-400 sm:flex">
            <span>Workspace</span>
            <span aria-hidden="true">/</span>
            <span className="truncate text-slate-500">{title}</span>
          </div>
          <h1 className="truncate text-[15px] font-semibold tracking-[-0.015em] text-[#24352e]">
            {activePage === 'overview' ? 'Overview' : title}
          </h1>
        </div>
      </div>

      <div className="flex shrink-0 items-center gap-1 sm:gap-3">
        <button
          type="button"
          onClick={() => {
            setSearchOpen((open) => !open)
            setProfileOpen(false)
            setNotificationOpen(false)
          }}
          aria-label={searchOpen ? 'Close transaction search' : 'Open transaction search'}
          aria-expanded={searchOpen}
          className="flex h-9 w-9 items-center justify-center rounded-xl border border-[#e7e9e4] bg-white text-slate-500 hover:bg-[#f7f8f6] md:hidden"
        >
          {searchOpen ? (
            <X size={16} aria-hidden="true" />
          ) : (
            <Search size={16} aria-hidden="true" />
          )}
        </button>
        <form
          onSubmit={submitSearch}
          role="search"
          className="hidden items-center rounded-xl border border-[#e7e9e4] bg-white px-3 focus-within:border-[#9dbfac] focus-within:ring-2 focus-within:ring-[#e5f0e9] md:flex"
        >
          <Search size={15} className="shrink-0 text-slate-400" aria-hidden="true" />
          <input
            type="search"
            value={query}
            onChange={(event) => onQueryChange(event.target.value)}
            placeholder="Search transactions"
            aria-label="Search transactions"
            className="h-9 w-40 bg-transparent pl-2 text-xs text-[#33443b] outline-none placeholder:text-slate-400 lg:w-48"
          />
          <kbd className="hidden rounded border border-[#e8ebe6] px-1.5 py-0.5 text-[9px] text-slate-400 lg:inline">
            ↵
          </kbd>
        </form>

        {demoMode && (
          <span
            title="This workspace contains only optional sample financial data"
            aria-label="Demo mode using sample financial data"
            className="inline-flex items-center gap-1 rounded-full border border-[#dcebe0] bg-[#f0f7f1] px-1.5 py-1.5 text-[9px] font-semibold text-[#377454] sm:gap-1.5 sm:px-2.5 sm:text-[10px]"
          >
            <span className="h-1.5 w-1.5 rounded-full bg-[#49a675]" />
            <span className="sm:hidden">Demo</span>
            <span className="hidden sm:inline">Demo mode</span>
          </span>
        )}

        <div className="relative">
          <button
            type="button"
            onClick={() => {
              if (!notificationOpen) void loadNotifications()
              setNotificationOpen((open) => !open)
              setProfileOpen(false)
            }}
            aria-label="Notifications"
            aria-expanded={notificationOpen}
            title={unreadCount ? `${unreadCount} unread notifications` : 'Notifications'}
            className="relative flex h-9 w-9 items-center justify-center rounded-xl border border-[#e7e9e4] bg-white text-slate-500 transition hover:bg-[#f7f8f6] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#16845b]"
          >
            <Bell size={16} aria-hidden="true" />
            {unreadCount > 0 && (
              <span className="absolute -right-1 -top-1 flex min-h-4 min-w-4 items-center justify-center rounded-full bg-[#d87568] px-1 text-[9px] font-bold leading-none text-white">
                {unreadCount > 99 ? '99+' : unreadCount}
              </span>
            )}
          </button>
          {notificationOpen && (
            <div className="absolute right-0 top-12 z-50 w-[min(360px,calc(100vw-2rem))] overflow-hidden rounded-2xl border border-[#e7e9e4] bg-white shadow-[0_12px_36px_rgba(27,39,35,0.12)]">
              <div className="flex items-center justify-between border-b border-[#edf0eb] px-4 py-3">
                <div>
                  <h2 className="text-sm font-semibold text-[#24352e]">Notifications</h2>
                  <p className="mt-0.5 text-[10px] text-slate-400">
                    {unreadCount} unread
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  {unreadCount > 0 && (
                    <button
                      type="button"
                      onClick={() => void markAllRead()}
                      className="text-[10px] font-semibold text-[#16845b] hover:text-[#116e4b]"
                    >
                      Mark all read
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => void loadNotifications()}
                    aria-label="Refresh notifications"
                    className="flex h-7 w-7 items-center justify-center rounded-lg text-slate-400 hover:bg-[#f5f7f4]"
                  >
                    <RefreshCw size={13} aria-hidden="true" />
                  </button>
                </div>
              </div>
              {notificationError ? (
                <p role="alert" className="px-4 py-4 text-xs leading-5 text-[#a54c40]">
                  {notificationError}
                </p>
              ) : notificationsLoading ? (
                <p className="px-4 py-5 text-xs text-slate-500">Loading notifications…</p>
              ) : notifications.length === 0 ? (
                <p className="px-4 py-5 text-xs leading-5 text-slate-500">
                  You’re all caught up. Bill reminders and financial alerts will appear here.
                </p>
              ) : (
                <ul className="max-h-[min(60vh,420px)] divide-y divide-[#edf0eb] overflow-y-auto">
                  {notifications.map((notification) => (
                    <li key={notification.id}>
                      <button
                        type="button"
                        onClick={() => void openNotification(notification)}
                        className={`flex w-full items-start gap-3 px-4 py-3 text-left transition hover:bg-[#f8faf7] ${
                          notification.is_read ? 'bg-white' : 'bg-[#f5faf6]'
                        }`}
                      >
                        <span className={`mt-1 h-2 w-2 shrink-0 rounded-full ${
                          notification.notification_type === 'warning'
                            ? 'bg-[#d87568]'
                            : notification.notification_type === 'success'
                              ? 'bg-[#16845b]'
                              : 'bg-[#789081]'
                        }`} />
                        <span className="min-w-0 flex-1">
                          <span className={`block text-xs leading-4 text-[#35463d] ${
                            notification.is_read ? 'font-medium' : 'font-semibold'
                          }`}>
                            {notification.title}
                          </span>
                          <span className="mt-1 line-clamp-2 block text-[11px] leading-4 text-slate-500">
                            {notification.message}
                          </span>
                          <span className="mt-1.5 block text-[9px] text-slate-400">
                            {new Date(notification.created_at).toLocaleString('en-IN', {
                              day: 'numeric',
                              month: 'short',
                              hour: 'numeric',
                              minute: '2-digit',
                            })}
                          </span>
                          <span className="mt-1 block text-[9px] font-semibold text-[#16845b]">
                            Open {notification.related_page ?? 'insights'}
                          </span>
                        </span>
                        {!notification.is_read && (
                          <Check size={14} className="mt-0.5 shrink-0 text-[#16845b]" aria-hidden="true" />
                        )}
                      </button>
                    </li>
                  ))}
                </ul>
              )}
              <div className="border-t border-[#edf0eb] px-4 py-2.5">
                <button
                  type="button"
                  onClick={() => {
                    setNotificationOpen(false)
                    onNavigate('insights')
                  }}
                  className="text-[11px] font-semibold text-[#16845b] hover:text-[#116e4b]"
                >
                  View financial insights
                </button>
              </div>
            </div>
          )}
        </div>

        <div className="relative">
          <button
            type="button"
            onClick={() => {
              setProfileOpen((open) => !open)
              setNotificationOpen(false)
            }}
            aria-label="Open profile menu"
            aria-expanded={profileOpen}
            className="flex h-9 items-center gap-2 rounded-xl border border-[#e7e9e4] bg-white py-1 pl-1 pr-2 text-left transition hover:bg-[#f7f8f6] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#16845b]"
          >
            <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-[#dcebe1] text-[11px] font-semibold text-[#397456]">
              {initials}
            </span>
            <span className="hidden text-xs font-medium text-[#44544c] sm:inline">
              {firstName}
            </span>
            <ChevronDown
              size={13}
              className="hidden text-slate-400 sm:block"
              aria-hidden="true"
            />
          </button>
          {profileOpen && (
            <div className="absolute right-0 top-12 z-50 w-48 rounded-2xl border border-[#e7e9e4] bg-white p-2 shadow-[0_12px_36px_rgba(27,39,35,0.12)]">
              <div className="border-b border-[#edf0eb] px-3 py-2.5">
                <p className="text-xs font-semibold text-[#2c3b34]">
                  {user.full_name}
                </p>
                <p className="mt-0.5 text-[10px] text-slate-400">
                  {user.email}
                </p>
              </div>
              <button
                type="button"
                onClick={() => {
                  setProfileOpen(false)
                  onNavigate('settings')
                }}
                className="mt-1 flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-xs font-medium text-slate-600 hover:bg-[#f5f7f4]"
              >
                <Settings size={14} aria-hidden="true" />
                Settings
              </button>
              {signOutError && (
                <p role="alert" className="px-3 py-2 text-[10px] leading-4 text-[#b55347]">
                  {signOutError}
                </p>
              )}
              <button
                type="button"
                onClick={onSignOut}
                disabled={signingOut}
                className="mt-1 flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-xs font-medium text-[#a45146] hover:bg-[#fff5f2] disabled:cursor-wait disabled:opacity-60"
              >
                <LogOut size={14} aria-hidden="true" />
                {signingOut ? 'Signing out…' : 'Sign out'}
              </button>
              <div className="mt-1 flex items-center gap-2 border-t border-[#edf0eb] px-3 py-2.5 text-[10px] text-slate-400">
                <WalletCards size={13} aria-hidden="true" />
                Personal workspace
              </div>
            </div>
          )}
        </div>
      </div>
      {searchOpen && (
        <form
          onSubmit={submitSearch}
          role="search"
          className="absolute left-3 right-3 top-[calc(100%+8px)] z-50 flex items-center rounded-xl border border-[#e7e9e4] bg-white px-3 shadow-[0_8px_24px_rgba(27,39,35,0.12)] focus-within:border-[#9dbfac] focus-within:ring-2 focus-within:ring-[#e5f0e9] md:hidden"
        >
          <Search size={15} className="shrink-0 text-slate-400" aria-hidden="true" />
          <input
            type="search"
            value={query}
            onChange={(event) => onQueryChange(event.target.value)}
            placeholder="Search transactions"
            aria-label="Search transactions"
            autoFocus
            className="h-11 w-full bg-transparent pl-2 text-xs text-[#33443b] outline-none placeholder:text-slate-400"
          />
        </form>
      )}
    </header>
  )
}
