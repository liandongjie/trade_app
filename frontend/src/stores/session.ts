import { ref } from 'vue'

export type UserRole = 'PM' | 'TRADER'

export interface AuthUser {
  username: string
  role: UserRole
}

const TOKEN_KEY = 'trade_app.access_token'
const USER_KEY = 'trade_app.user'

function readStoredUser(): AuthUser | null {
  const raw = localStorage.getItem(USER_KEY)
  if (!raw) return null
  try {
    return JSON.parse(raw) as AuthUser
  } catch {
    return null
  }
}

export const accessToken = ref<string>(localStorage.getItem(TOKEN_KEY) ?? '')
export const user = ref<AuthUser | null>(readStoredUser())

export function saveSession(token: string, nextUser: AuthUser): void {
  accessToken.value = token
  user.value = nextUser
  localStorage.setItem(TOKEN_KEY, token)
  localStorage.setItem(USER_KEY, JSON.stringify(nextUser))
}

export function clearSession(): void {
  accessToken.value = ''
  user.value = null
  localStorage.removeItem(TOKEN_KEY)
  localStorage.removeItem(USER_KEY)
}

export function isAuthenticated(): boolean {
  return Boolean(accessToken.value && user.value)
}
