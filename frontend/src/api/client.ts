const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || '/api/v1').replace(/\/$/, '')

type QueryValue = string | boolean | undefined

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

export async function getJson<T>(
  path: string,
  query?: Record<string, QueryValue>,
  signal?: AbortSignal,
): Promise<T> {
  let response: Response
  try {
    response = await fetch(`${API_BASE_URL}${path}${buildQuery(query)}`, {
      signal,
      headers: { Accept: 'application/json' },
    })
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
): Promise<T> {
  let response: Response
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      method: 'POST',
      signal,
      headers: { Accept: 'application/json', 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    })
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error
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
