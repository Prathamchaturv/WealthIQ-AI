import { lazy, Suspense, useCallback, useEffect, useState } from 'react'
import { AuthPage } from './pages/AuthPage'
import { LoadingState } from './components/LoadingState'
import { Sidebar } from './components/Sidebar'
import { Topbar } from './components/Topbar'
import { OverviewPage } from './pages/OverviewPage'
import { ApiError, getCurrentUser, logout } from './lib/auth'
import { getReviewQueue } from './lib/finance'
import type { ReviewMode } from './pages/ReviewPage'
import { isPageId, pageFromUrl } from './lib/pwa'
import type { AuthUser, PageId } from './types'

const TransactionsPage = lazy(() =>
  import('./pages/TransactionsPage').then((module) => ({
    default: module.TransactionsPage,
  })),
)
const ReviewPage = lazy(() =>
  import('./pages/ReviewPage').then((module) => ({
    default: module.ReviewPage,
  })),
)
const AccuracyPage = lazy(() =>
  import('./pages/AccuracyPage').then((module) => ({
    default: module.AccuracyPage,
  })),
)
const AccountsPage = lazy(() =>
  import('./pages/AccountsPage').then((module) => ({
    default: module.AccountsPage,
  })),
)
const ConnectAccountPage = lazy(() =>
  import('./pages/ConnectAccountPage').then((module) => ({
    default: module.ConnectAccountPage,
  })),
)
const BudgetsPage = lazy(() =>
  import('./pages/BudgetsPage').then((module) => ({
    default: module.BudgetsPage,
  })),
)
const BillsPage = lazy(() =>
  import('./pages/BillsPage').then((module) => ({
    default: module.BillsPage,
  })),
)
const ForecastsPage = lazy(() =>
  import('./pages/ForecastsPage').then((module) => ({
    default: module.ForecastsPage,
  })),
)
const TwinPage = lazy(() =>
  import('./pages/TwinPage').then((module) => ({
    default: module.TwinPage,
  })),
)
const SavingsGoalsPage = lazy(() =>
  import('./pages/SavingsGoalsPage').then((module) => ({
    default: module.SavingsGoalsPage,
  })),
)
const InsightsPage = lazy(() =>
  import('./pages/InsightsPage').then((module) => ({
    default: module.InsightsPage,
  })),
)
const SettingsPage = lazy(() =>
  import('./pages/SettingsPage').then((module) => ({
    default: module.SettingsPage,
  })),
)

const pageTitles: Record<PageId, string> = {
  overview: 'Overview',
  transactions: 'Transactions',
  review: 'Review Queue',
  accuracy: 'AI Accuracy',
  accounts: 'Accounts',
  connect: 'Connect Account',
  budgets: 'Budgets',
  bills: 'Bills & Subscriptions',
  forecasts: 'Forecasts',
  twin: 'WealthIQ Twin',
  goals: 'Savings Goals',
  insights: 'AI Insights',
  settings: 'Settings',
}

function App() {
  const [user, setUser] = useState<AuthUser | null>(null)
  const [sessionLoading, setSessionLoading] = useState(true)
  const [sessionError, setSessionError] = useState<string | null>(null)
  const [signOutError, setSignOutError] = useState<string | null>(null)
  const [signingOut, setSigningOut] = useState(false)
  const [demoMode, setDemoMode] = useState(false)
  const [activePage, setActivePage] = useState<PageId>(() => pageFromUrl() ?? 'overview')
  const [query, setQuery] = useState('')
  const [mobileNavOpen, setMobileNavOpen] = useState(false)
  const [reviewCount, setReviewCount] = useState(0)
  const [reviewMode, setReviewMode] = useState<ReviewMode>('queue')

  // A clicked push notification asks an open window to show its page.
  useEffect(() => {
    if (!('serviceWorker' in navigator)) return
    const handler = (event: MessageEvent) => {
      if (event.data?.type === 'navigate' && isPageId(event.data.page)) setActivePage(event.data.page)
    }
    navigator.serviceWorker.addEventListener('message', handler)
    return () => navigator.serviceWorker.removeEventListener('message', handler)
  }, [])

  // The sidebar badge: refreshed on sign-in and on every page change.
  useEffect(() => {
    if (!user) return
    let active = true
    getReviewQueue(1)
      .then((queue) => {
        if (active) setReviewCount(queue.total)
      })
      .catch(() => undefined)
    return () => {
      active = false
    }
  }, [user, activePage])

  const restoreSession = useCallback(async () => {
    setSessionLoading(true)
    setSessionError(null)
    try {
      setUser(await getCurrentUser())
    } catch {
      setSessionError(
        'Could not connect to the WealthIQ API. Start the backend and check your API URL.',
      )
    } finally {
      setSessionLoading(false)
    }
  }, [])

  useEffect(() => {
    let active = true
    getCurrentUser()
      .then((restoredUser) => {
        if (active) setUser(restoredUser)
      })
      .catch(() => {
        if (active) {
          setSessionError(
            'Could not connect to the WealthIQ API. Start the backend and check your API URL.',
          )
        }
      })
      .finally(() => {
        if (active) setSessionLoading(false)
      })
    return () => {
      active = false
    }
  }, [])

  async function signOut() {
    setSigningOut(true)
    setSignOutError(null)
    try {
      await logout()
      setUser(null)
      setDemoMode(false)
      setActivePage('overview')
    } catch (error) {
      setSignOutError(
        error instanceof ApiError
          ? error.message
          : 'Unable to sign out. Please try again.',
      )
    } finally {
      setSigningOut(false)
    }
  }

  if (sessionLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#f8f7f4]">
        <div className="w-full max-w-md rounded-2xl border border-[#e7e9e4] bg-white">
          <LoadingState label="Checking your secure session" rows={3} />
        </div>
      </div>
    )
  }

  if (!user) {
    return (
      <AuthPage
        onAuthenticated={(authenticatedUser) => {
          setSessionError(null)
          setDemoMode(false)
          setUser(authenticatedUser)
        }}
        connectionError={sessionError}
        onRetryConnection={() => void restoreSession()}
      />
    )
  }

  function navigateTo(page: PageId) {
    if (page === 'review') setReviewMode('queue')
    setActivePage(page)
    setMobileNavOpen(false)
  }

  function renderPage() {
    if (!user) return null

    switch (activePage) {
      case 'overview':
        return (
          <OverviewPage
            query={query}
            firstName={user.full_name.split(/\s+/)[0] || user.full_name}
            onNavigate={navigateTo}
            onDemoModeChange={setDemoMode}
          />
        )
      case 'transactions':
        return (
          <TransactionsPage query={query} onQueryChange={setQuery} />
        )
      case 'review':
        return <ReviewPage key={reviewMode} initialMode={reviewMode} onCountChange={setReviewCount} />
      case 'accuracy':
        return (
          <AccuracyPage
            onStartSpotCheck={() => {
              setReviewMode('spot')
              setActivePage('review')
            }}
          />
        )
      case 'accounts':
        return <AccountsPage />
      case 'connect':
        return <ConnectAccountPage onNavigate={navigateTo} />
      case 'budgets':
        return <BudgetsPage />
      case 'bills':
        return <BillsPage />
      case 'forecasts':
        return <ForecastsPage />
      case 'twin':
        return <TwinPage onNavigate={navigateTo} />
      case 'goals':
        return <SavingsGoalsPage />
      case 'insights':
        return <InsightsPage onNavigate={navigateTo} />
      case 'settings':
        return <SettingsPage />
    }
  }

  return (
    <div className="min-h-screen bg-[#f8f7f4] text-[#263830]">
      <a
        href="#main-content"
        className="sr-only z-[60] rounded-lg bg-white px-4 py-2 text-sm text-[#16845b] focus:not-sr-only focus:fixed focus:left-4 focus:top-4"
      >
        Skip to content
      </a>

      <div className="flex min-h-screen">
        <Sidebar activePage={activePage} onNavigate={navigateTo} demoMode={demoMode} reviewCount={reviewCount} />

        {mobileNavOpen && (
          <>
            <button
              type="button"
              onClick={() => setMobileNavOpen(false)}
              aria-label="Close navigation"
              className="fixed inset-0 z-40 bg-[#17241e]/30 backdrop-blur-[1px] lg:hidden"
            />
            <Sidebar
              mobile
              activePage={activePage}
              onNavigate={navigateTo}
              demoMode={demoMode}
              reviewCount={reviewCount}
              onClose={() => setMobileNavOpen(false)}
            />
          </>
        )}

        <div className="min-w-0 flex-1">
          <Topbar
            title={pageTitles[activePage]}
            activePage={activePage}
            user={user}
            query={query}
            onQueryChange={setQuery}
            onNavigate={navigateTo}
            onMenuClick={() => setMobileNavOpen(true)}
            onSignOut={() => void signOut()}
            signingOut={signingOut}
            signOutError={signOutError}
            demoMode={demoMode}
          />
          <main
            id="main-content"
            className="mx-auto w-full max-w-[1500px] px-4 py-5 sm:px-6 sm:py-7 lg:px-9"
          >
            <Suspense
              fallback={
                <section className="rounded-2xl border border-[#e7e9e4] bg-white p-3">
                  <LoadingState label={`Loading ${pageTitles[activePage]}`} rows={5} />
                </section>
              }
            >
              {renderPage()}
            </Suspense>
            <footer className="mt-8 border-t border-[#e7e9e4] py-4 text-center text-[10px] leading-5 text-slate-400">
              WealthIQ AI · Your records remain private to your account · Not financial advice
            </footer>
          </main>
        </div>
      </div>
    </div>
  )
}

export default App
