import { ApiClientError, getJson, postJson, putJson } from './client'
import { createRequestId } from '../utils/requestId'
import type {
  AccountStrategyConfig,
  AccountStrategyConfigEvent,
  DashboardSummary,
  HealthResponse,
  InstructionDetail,
  InstructionFilters,
  InstructionPage,
  InstructionSummary,
  Strategy,
  StrategySignal,
  TradeAccount,
} from '../types/trade'

export const getHealth = (signal?: AbortSignal) =>
  getJson<HealthResponse>('/health', undefined, signal)

export const getDashboardSummary = (signal?: AbortSignal) =>
  getJson<DashboardSummary>('/dashboard/summary', undefined, signal)

export const getStrategies = (signal?: AbortSignal) =>
  getJson<Strategy[]>('/strategies', undefined, signal)

export const getAccounts = (signal?: AbortSignal) =>
  getJson<TradeAccount[]>('/accounts', undefined, signal)

export const getSignals = (signal?: AbortSignal) =>
  getJson<StrategySignal[]>('/signals', undefined, signal)

export async function getLatestAvailableSignal(
  strategyId: string,
  signal?: AbortSignal,
): Promise<StrategySignal | null> {
  try {
    return await getJson<StrategySignal>(
      '/signals/latest-available',
      { strategy_id: strategyId },
      signal,
    )
  } catch (error) {
    if (
      error instanceof ApiClientError &&
      error.status === 404 &&
      error.code === 'LATEST_AVAILABLE_SIGNAL_NOT_FOUND'
    ) {
      return null
    }
    throw error
  }
}

export interface InstructionsQuery extends InstructionFilters {
  limit?: number
  cursor?: string
}

export const getInstructions = (filters: InstructionsQuery, signal?: AbortSignal) =>
  getJson<InstructionPage>(
    '/instructions',
    {
      strategy_id: filters.strategy_id,
      account_id: filters.account_id,
      status: filters.status,
      instruction_id: filters.instruction_id,
      start_time: filters.start_time,
      end_time: filters.end_time,
      include_history: filters.include_history,
      limit: filters.limit,
      cursor: filters.cursor,
    },
    signal,
  )

export const getInstructionDetail = (instructionId: string, signal?: AbortSignal) =>
  getJson<InstructionDetail>(`/instructions/${encodeURIComponent(instructionId)}`, undefined, signal)

const actionPath = (instructionId: string, action: string) =>
  `/instructions/${encodeURIComponent(instructionId)}/${action}`

const actionBody = (reason?: string) => {
  const normalized = reason?.trim()
  return normalized ? { reason: normalized } : {}
}

const postInstructionAction = (
  instructionId: string,
  action: string,
  reason?: string,
) => {
  // 同一次调用内的鉴权重试复用该 ID；下一次用户操作会重新生成。
  const requestId = createRequestId('trade-')
  return postJson<InstructionSummary>(
    actionPath(instructionId, action),
    actionBody(reason),
    undefined,
    { 'X-Request-ID': requestId },
  )
}

export const confirmInstruction = (instructionId: string, reason?: string) =>
  postInstructionAction(instructionId, 'confirm', reason)

export const rebuildInstruction = (instructionId: string, reason?: string) =>
  postInstructionAction(instructionId, 'rebuild', reason)

export const cancelInstruction = (instructionId: string, reason?: string) =>
  postInstructionAction(instructionId, 'cancel', reason)

export const retryInstruction = (instructionId: string, reason?: string) =>
  postInstructionAction(instructionId, 'retry', reason)

export const getAccountStrategyConfigs = (signal?: AbortSignal) =>
  getJson<AccountStrategyConfig[]>('/account-strategy-configs', undefined, signal)

export const upsertAccountStrategyConfig = (
  accountId: string,
  strategyId: string,
  configSnapshot: Record<string, unknown>,
) =>
  putJson<AccountStrategyConfig>(
    `/account-strategy-configs/${encodeURIComponent(accountId)}/${encodeURIComponent(strategyId)}`,
    { config_snapshot: configSnapshot },
  )

export const getAccountStrategyConfigEvents = (configId: number, signal?: AbortSignal) =>
  getJson<AccountStrategyConfigEvent[]>(
    `/account-strategy-configs/${configId}/events`,
    undefined,
    signal,
  )
