// Installable app (PWA) and browser push helpers.
import type { PageId } from '../types'
import { getPushConfig, subscribePush, unsubscribePush } from './finance'

type InstallPromptEvent = Event & { prompt: () => Promise<void>; userChoice: Promise<{ outcome: string }> }

let installPrompt: InstallPromptEvent | null = null
const installListeners = new Set<() => void>()

export function registerServiceWorker(): void {
  if (!('serviceWorker' in navigator)) return
  window.addEventListener('beforeinstallprompt', (event) => {
    event.preventDefault()
    installPrompt = event as InstallPromptEvent
    installListeners.forEach((listener) => listener())
  })
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('/sw.js').catch(() => undefined)
  })
}

export function canInstall(): boolean {
  return installPrompt !== null
}

export function onInstallAvailable(listener: () => void): () => void {
  installListeners.add(listener)
  return () => installListeners.delete(listener)
}

export async function installApp(): Promise<boolean> {
  if (!installPrompt) return false
  await installPrompt.prompt()
  const { outcome } = await installPrompt.userChoice
  installPrompt = null
  return outcome === 'accepted'
}

export function isInstalled(): boolean {
  return window.matchMedia?.('(display-mode: standalone)').matches ?? false
}

export function pushSupported(): boolean {
  return 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window
}

function keyBytes(base64: string): Uint8Array<ArrayBuffer> {
  const padded = (base64 + '='.repeat((4 - (base64.length % 4)) % 4)).replace(/-/g, '+').replace(/_/g, '/')
  const raw = atob(padded)
  const bytes = new Uint8Array(new ArrayBuffer(raw.length))
  for (let index = 0; index < raw.length; index += 1) bytes[index] = raw.charCodeAt(index)
  return bytes
}

/** Ask permission, subscribe this browser and register it with the server. */
export async function enablePush(): Promise<void> {
  if (!pushSupported()) throw new Error('This browser does not support push notifications.')
  const config = await getPushConfig()
  if (!config.available || !config.public_key) throw new Error(config.message)
  const permission = await Notification.requestPermission()
  if (permission !== 'granted') {
    throw new Error('Notifications are blocked for this site. Allow them in your browser settings and try again.')
  }
  const registration = await navigator.serviceWorker.ready
  const subscription =
    (await registration.pushManager.getSubscription()) ??
    (await registration.pushManager.subscribe({
      userVisibleOnly: true,
      applicationServerKey: keyBytes(config.public_key),
    }))
  await subscribePush(subscription.toJSON())
}

export async function disablePush(): Promise<void> {
  if (!pushSupported()) return
  const registration = await navigator.serviceWorker.getRegistration()
  const subscription = await registration?.pushManager.getSubscription()
  if (subscription) {
    await unsubscribePush(subscription.endpoint)
    await subscription.unsubscribe()
  }
}

const PAGES: PageId[] = [
  'overview', 'transactions', 'review', 'accuracy', 'accounts', 'connect', 'budgets',
  'bills', 'forecasts', 'twin', 'goals', 'insights', 'settings',
]

export function isPageId(value: unknown): value is PageId {
  return typeof value === 'string' && (PAGES as string[]).includes(value)
}

/** The page named in ?page= (used when a push notification opens the app), removed from the URL. */
export function pageFromUrl(): PageId | null {
  const params = new URLSearchParams(window.location.search)
  const page = params.get('page')
  if (!page) return null
  params.delete('page')
  const query = params.toString()
  window.history.replaceState(null, '', `${window.location.pathname}${query ? `?${query}` : ''}${window.location.hash}`)
  return isPageId(page) ? page : null
}
