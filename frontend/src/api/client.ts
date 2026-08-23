import { accessToken, clearSession, saveSession } from '../stores/session'

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || '/api/v1').replace(/\/$/, '')

type QueryValue = string | number | boolean | undefined

interface FastApiValidationIssue {
  loc?: Array<string | number>
  msg?: string
}

interface ErrorPayload {
  code?: string
  message?: string
  detail?: FastApiValidationIssue[] | string
  blocking_reasons?: ApiBlockingReason[]
}

interface RefreshResponse {
  access_token: string
  username: string
  role: 'PM' | 'TRADER'
}

export interface ApiBlockingReason {
  code: string
  message: string
}

export class ApiClientError extends Error {
  constructor(
    message: string,
    readonly status?: number,
    readonly code?: string,
    readonly blockingReasons?: ApiBlockingReason[],
  ) {
    super(message)
    this.name = 'ApiClientError'
  }
}

let sessionExpiredHandler: (() => void) | null = null
let refreshing: Promise<boolean> | null = null

export function onSessionExpired(handler: () => void): void {
  sessionExpiredHandler = handler
}

function buildQuery(query?: Record<string, QueryValue>): string {
  if (!query) return ''
  const params = new URLSearchParams()
  Object.entries(query).forEach(([key, value]) => {
    if (value === undefined || value === '') return
    params.set(key, String(value))
  })
  const serialized = params.toString()
  return serialized ? `?${serialized}` : ''
}

function validationMessage(detail: FastApiValidationIssue[]): string {
  return detail
    .map((issue) => {
      const location = issue.loc?.slice(1).join('.')
      return [location, issue.msg].filter(Boolean).join('：')
    })
    .filter(Boolean)
    .join('；')
}

async function parseError(response: Response): Promise<ApiClientError> {
  let payload: ErrorPayload | undefined
  try {
    payload = (await response.json()) as ErrorPayload
  } catch {
    payload = undefined
  }

  if (payload?.message) {
    return new ApiClientError(
      payload.message,
      response.status,
      payload.code,
      payload.blocking_reasons,
    )
  }
  if (Array.isArray(payload?.detail)) {
    return new ApiClientError(
      validationMessage(payload.detail) || '请求参数不符合后端要求',
      response.status,
    )
  }
  if (typeof payload?.detail === 'string') {
    return new ApiClientError(payload.detail, response.status)
  }
  return new ApiClientError(`请求失败（HTTP ${response.status}）`, response.status)
}

function authHeaders(extra?: Record<string, string>): Record<string, string> {
  const headers: Record<string, string> = {
    Accept: 'application/json',
    ...extra,
  }
  if (accessToken.value) headers.Authorization = `Bearer ${accessToken.value}`
  return headers
}

function refreshAccessToken(): Promise<boolean> {
  if (refreshing) return refreshing
  refreshing = fetch(`${API_BASE_URL}/auth/refresh`, {
    method: 'POST',
    headers: { Accept: 'application/json' },
    credentials: 'include',
  })
    .then(async (response) => {
      if (!response.ok) return false
      const payload = (await response.json()) as RefreshResponse
      saveSession(payload.access_token, {
        username: payload.username,
        role: payload.role,
      })
      return true
    })
    .catch(() => false)
    .finally(() => {
      refreshing = null
    })
  return refreshing
}

async function requestWithRetry(
  request: () => Promise<Response>,
  retryOnUnauthorized: boolean,
): Promise<Response> {
  const response = await request()
  if (response.status !== 401 || !retryOnUnauthorized) return response
  if (await refreshAccessToken()) {
    return request()
  }
  clearSession()
  sessionExpiredHandler?.()
  return response
}

export async function getJson<T>(
  path: string,
  query?: Record<string, QueryValue>,
  signal?: AbortSignal,
): Promise<T> {
  let response: Response
  try {
    response = await requestWithRetry(
      () =>
        fetch(`${API_BASE_URL}${path}${buildQuery(query)}`, {
          signal,
          headers: authHeaders(),
        }),
      true,
    )
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    throw new ApiClientError('无法连接后端，请确认 FastAPI 服务已启动')
  }
  if (!response.ok) throw await parseError(response)
  return (await response.json()) as T
}

export async function postJson<T>(
  path: string,
  body: unknown,
  signal?: AbortSignal,
  headers?: Record<string, string>,
): Promise<T> {
  let response: Response
  try {
    response = await requestWithRetry(
      () =>
        fetch(`${API_BASE_URL}${path}`, {
          method: 'POST',
          signal,
          headers: authHeaders({ 'Content-Type': 'application/json', ...headers }),
          body: JSON.stringify(body),
        }),
      true,
    )
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    throw new ApiClientError('无法连接后端，请确认 FastAPI 服务已启动')
  }
  if (!response.ok) throw await parseError(response)
  return (await response.json()) as T
}

export async function putJson<T>(path: string, body: unknown): Promise<T> {
  let response: Response
  try {
    response = await requestWithRetry(
      () =>
        fetch(`${API_BASE_URL}${path}`, {
          method: 'PUT',
          headers: authHeaders({ 'Content-Type': 'application/json' }),
          body: JSON.stringify(body),
        }),
      true,
    )
  } catch {
    throw new ApiClientError('无法连接后端，请确认 FastAPI 服务已启动')
  }
  if (!response.ok) throw await parseError(response)
  return (await response.json()) as T
}

export function readableError(error: unknown): string {
  if (error instanceof ApiClientError) {
    if (error.status === 404) return `未找到数据：${error.message}`
    if (error.status === 422) return `请求参数有误：${error.message}`
    if (error.status && error.status >= 500) return `后端服务异常：${error.message}`
    return error.message
  }
  if (error instanceof Error) return error.message
  return '请求失败，请稍后重试'
}
