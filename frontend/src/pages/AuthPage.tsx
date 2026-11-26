import { useState } from 'react'
import type { FormEvent } from 'react'
import { ArrowRight, Eye, EyeOff, ShieldCheck, WalletCards } from 'lucide-react'
import { ApiError, login, register } from '../lib/auth'
import type { AuthUser } from '../types'

type AuthPageProps = {
  onAuthenticated: (user: AuthUser) => void
  connectionError?: string | null
  onRetryConnection?: () => void
}

type AuthMode = 'login' | 'register'

export function AuthPage({
  onAuthenticated,
  connectionError,
  onRetryConnection,
}: AuthPageProps) {
  const [mode, setMode] = useState<AuthMode>('login')
  const [fullName, setFullName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [passwordVisible, setPasswordVisible] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError(null)
    setSubmitting(true)
    try {
      const user =
        mode === 'register'
          ? await register({ full_name: fullName, email, password })
          : await login({ email, password })
      onAuthenticated(user)
    } catch (requestError) {
      setError(
        requestError instanceof ApiError
          ? requestError.message
          : 'Unable to reach WealthIQ AI. Check that the backend is running and try again.',
      )
    } finally {
      setSubmitting(false)
    }
  }

  function changeMode(nextMode: AuthMode) {
    setMode(nextMode)
    setError(null)
  }

  return (
    <main className="flex min-h-screen items-center justify-center bg-[#f7f8f6] px-4 py-10 sm:px-6">
      <div className="grid w-full max-w-[980px] overflow-hidden rounded-[26px] border border-[#e7e9e4] bg-white shadow-[0_18px_60px_rgba(27,39,35,0.07)] md:grid-cols-[0.92fr_1.08fr]">
        <section className="hidden flex-col justify-between bg-[#213a30] p-10 text-white md:flex">
          <div>
            <div className="flex items-center gap-3">
              <span className="flex h-11 w-11 items-center justify-center rounded-2xl bg-white/10">
                <WalletCards size={22} aria-hidden="true" />
              </span>
              <div>
                <p className="text-[15px] font-semibold tracking-[-0.02em]">WealthIQ AI</p>
                <p className="mt-0.5 text-[10px] tracking-wide text-white/55">PERSONAL FINANCE</p>
              </div>
            </div>
            <div className="mt-16 max-w-[320px]">
              <p className="text-xs font-medium uppercase tracking-[0.15em] text-[#b8d7c3]">
                Your financial workspace
              </p>
              <h1 className="mt-4 text-[32px] font-semibold leading-[1.15] tracking-[-0.04em]">
                A clearer view of your money starts here.
              </h1>
              <p className="mt-4 text-sm leading-6 text-white/65">
                Sign in to your private account and keep your planning in one
                considered, secure space.
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2 text-[11px] text-white/55">
            <ShieldCheck size={15} aria-hidden="true" />
            Private account access with secure sign-in
          </div>
        </section>

        <section className="px-6 py-8 sm:px-10 sm:py-10">
          <div className="mb-8 flex items-center gap-3 md:hidden">
            <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#e8f1eb] text-[#397456]">
              <WalletCards size={20} aria-hidden="true" />
            </span>
            <div>
              <p className="text-sm font-semibold text-[#24352e]">WealthIQ AI</p>
              <p className="text-[10px] text-slate-400">PERSONAL FINANCE</p>
            </div>
          </div>

          <div className="mb-7">
            <p className="text-[10px] font-semibold uppercase tracking-[0.15em] text-[#789081]">
              Welcome to your workspace
            </p>
            <h2 className="mt-2 text-[25px] font-semibold tracking-[-0.035em] text-[#20332b]">
              {mode === 'login' ? 'Sign in to WealthIQ' : 'Create your account'}
            </h2>
            <p className="mt-2 text-[13px] leading-5 text-slate-500">
              {mode === 'login'
                ? 'Use your email and password to continue.'
                : 'Set up your account to access your personal workspace.'}
            </p>
          </div>

          <div className="mb-6 grid grid-cols-2 rounded-xl bg-[#f4f6f3] p-1">
            <button
              type="button"
              onClick={() => changeMode('login')}
              aria-pressed={mode === 'login'}
              className={`rounded-lg px-3 py-2.5 text-xs font-semibold transition ${
                mode === 'login'
                  ? 'bg-white text-[#29483a] shadow-sm'
                  : 'text-slate-500 hover:text-[#29483a]'
              }`}
            >
              Sign in
            </button>
            <button
              type="button"
              onClick={() => changeMode('register')}
              aria-pressed={mode === 'register'}
              className={`rounded-lg px-3 py-2.5 text-xs font-semibold transition ${
                mode === 'register'
                  ? 'bg-white text-[#29483a] shadow-sm'
                  : 'text-slate-500 hover:text-[#29483a]'
              }`}
            >
              Create account
            </button>
          </div>

          {connectionError && (
            <div
              role="alert"
              className="mb-5 rounded-xl border border-[#f2d9d4] bg-[#fff7f5] px-3.5 py-3 text-xs leading-5 text-[#a95146]"
            >
              <p>{connectionError}</p>
              {onRetryConnection && (
                <button
                  type="button"
                  onClick={onRetryConnection}
                  className="mt-2 font-semibold underline underline-offset-2"
                >
                  Retry connection
                </button>
              )}
            </div>
          )}

          {error && (
            <p
              role="alert"
              className="mb-5 rounded-xl border border-[#f2d9d4] bg-[#fff7f5] px-3.5 py-3 text-xs leading-5 text-[#a95146]"
            >
              {error}
            </p>
          )}

          <form onSubmit={submit} className="space-y-4">
            {mode === 'register' && (
              <label className="block">
                <span className="mb-1.5 block text-xs font-medium text-[#44544c]">
                  Full name
                </span>
                <input
                  type="text"
                  name="full_name"
                  autoComplete="name"
                  required
                  minLength={1}
                  maxLength={100}
                  value={fullName}
                  onChange={(event) => setFullName(event.target.value)}
                  className="h-11 w-full rounded-xl border border-[#e2e7e1] bg-[#fffefa] px-3.5 text-sm text-[#293a32] outline-none transition placeholder:text-slate-400 focus:border-[#8db49a] focus:ring-2 focus:ring-[#e5f0e9]"
                  placeholder="Your name"
                />
              </label>
            )}

            <label className="block">
              <span className="mb-1.5 block text-xs font-medium text-[#44544c]">
                Email address
              </span>
              <input
                type="email"
                name="email"
                autoComplete="email"
                required
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                className="h-11 w-full rounded-xl border border-[#e2e7e1] bg-[#fffefa] px-3.5 text-sm text-[#293a32] outline-none transition placeholder:text-slate-400 focus:border-[#8db49a] focus:ring-2 focus:ring-[#e5f0e9]"
                placeholder="you@example.com"
              />
            </label>

            <label className="block">
              <span className="mb-1.5 block text-xs font-medium text-[#44544c]">
                Password
              </span>
              <span className="relative block">
                <input
                  type={passwordVisible ? 'text' : 'password'}
                  name="password"
                  autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
                  required
                  minLength={mode === 'register' ? 12 : 1}
                  maxLength={128}
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  className="h-11 w-full rounded-xl border border-[#e2e7e1] bg-[#fffefa] px-3.5 pr-11 text-sm text-[#293a32] outline-none transition placeholder:text-slate-400 focus:border-[#8db49a] focus:ring-2 focus:ring-[#e5f0e9]"
                  placeholder={mode === 'register' ? 'At least 12 characters' : 'Your password'}
                />
                <button
                  type="button"
                  onClick={() => setPasswordVisible((visible) => !visible)}
                  aria-label={passwordVisible ? 'Hide password' : 'Show password'}
                  className="absolute inset-y-0 right-0 flex w-11 items-center justify-center text-slate-400 hover:text-slate-600"
                >
                  {passwordVisible ? (
                    <EyeOff size={16} aria-hidden="true" />
                  ) : (
                    <Eye size={16} aria-hidden="true" />
                  )}
                </button>
              </span>
              {mode === 'register' && (
                <span className="mt-1.5 block text-[10px] text-slate-400">
                  Use 12–128 characters.
                </span>
              )}
            </label>

            <button
              type="submit"
              disabled={submitting}
              className="mt-2 inline-flex h-11 w-full items-center justify-center gap-2 rounded-xl bg-[#26714f] px-4 text-sm font-semibold text-white transition hover:bg-[#1d5e40] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#26714f] disabled:cursor-wait disabled:opacity-65"
            >
              {submitting
                ? mode === 'login'
                  ? 'Signing in…'
                  : 'Creating account…'
                : mode === 'login'
                  ? 'Sign in'
                  : 'Create account'}
              {!submitting && <ArrowRight size={16} aria-hidden="true" />}
            </button>
          </form>

          <p className="mt-6 border-t border-[#edf0eb] pt-4 text-[10px] leading-4 text-slate-400">
            Dashboard totals use your records. Live bank links are unavailable;
            reviewed CSV imports and synthetic sandbox data are supported.
            Sample records are only added when you request them.
          </p>
        </section>
      </div>
    </main>
  )
}
