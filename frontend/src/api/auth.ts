import { postJson } from './client'
import type { AuthUser } from '../stores/session'

export interface LoginResponse {
  access_token: string
  token_type: string
  username: string
  role: AuthUser['role']
}

export const login = (username: string, password: string) =>
  postJson<LoginResponse>('/auth/login', { username, password })

export const logout = () => postJson<{ status: string }>('/auth/logout', {})
