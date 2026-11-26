import type { AuthUser } from '../types'

type Credentials = {
  email: string
  password: string
}

type Registration = Credentials & {
  full_name: string
}

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000')
  .replace(/\/+$/, '')

export class ApiError extends Error {
  status: number

  constructor(message: string, status: number) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

function isAuthUser(data: unknown): data is AuthUser {
  if (typeof data !== 'object' || data === null) return false
  const user = data as Record<string, unknown>
  return (
    typeof user.id === 'string' &&
    typeof user.email === 'string' &&
    typeof user.full_name === 'string' &&
    typeof user.created_at === 'string'
  )
}

function getErrorMessage(data: unknown): string {
  if (typeof data !== 'object' || data === null || !('detail' in data)) {
    return 'The request could not be completed. Please try again.'
  }

  const detail = data.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    const messages = detail
      .map((item) => {
        if (
          typeof item === 'object' &&
          item !== null &&
          'msg' in item &&
          typeof item.msg === 'string'
        ) {
          return item.msg
        }
        return null
      })
      .filter((message): message is string => message !== null)
    if (messages.length > 0) return messages.join(' ')
  }
  return 'The request could not be completed. Please try again.'
}

async function readUserResponse(response: Response): Promise<AuthUser> {
  let data: unknown
  try {
    data = await response.json()
  } catch {
    throw new ApiError('The server returned an unreadable response.', response.status)
  }

  if (!response.ok) {
    throw new ApiError(getErrorMessage(data), response.status)
  }
  if (!isAuthUser(data)) {
    throw new ApiError('The server returned an unexpected response.', response.status)
  }
  return data
}

export async function getCurrentUser(): Promise<AuthUser | null> {
  const response = await fetch(`${API_BASE_URL}/api/auth/me`, {
    credentials: 'include',
  })
  if (response.status === 401) return null
  return readUserResponse(response)
}

export async function register(
  credentials: Registration,
): Promise<AuthUser> {
  const response = await fetch(`${API_BASE_URL}/api/auth/register`, {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(credentials),
  })
  return readUserResponse(response)
}

export async function login(credentials: Credentials): Promise<AuthUser> {
  const response = await fetch(`${API_BASE_URL}/api/auth/login`, {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(credentials),
  })
  return readUserResponse(response)
}

export async function logout(): Promise<void> {
  const response = await fetch(`${API_BASE_URL}/api/auth/logout`, {
    method: 'POST',
    credentials: 'include',
  })
  if (!response.ok) {
    let data: unknown
    try {
      data = await response.json()
    } catch {
      throw new ApiError('The request could not be completed.', response.status)
    }
    throw new ApiError(getErrorMessage(data), response.status)
  }
}
