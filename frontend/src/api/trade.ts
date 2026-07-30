import { ApiClientError, getJson, postJson } from './client'
import type {
  DashboardSummary,
  HealthResponse,
  InstructionDetail,
  InstructionFilters,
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

export const getInstructions = (filters: InstructionFilters, signal?: AbortSignal) =>
  getJson<InstructionSummary[]>(
    '/instructions',
    {
      strategy_id: filters.strategy_id,
      account_id: filters.account_id,
      status: filters.status,
      instruction_id: filters.instruction_id,
      start_time: filters.start_time,
      end_time: filters.end_time,
      include_history: filters.include_history,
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

export const confirmInstruction = (instructionId: string, reason?: string) =>
  postJson<InstructionSummary>(actionPath(instructionId, 'confirm'), actionBody(reason))

export const rebuildInstruction = (instructionId: string, reason?: string) =>
  postJson<InstructionSummary>(actionPath(instructionId, 'rebuild'), actionBody(reason))

export const cancelInstruction = (instructionId: string, reason?: string) =>
  postJson<InstructionSummary>(actionPath(instructionId, 'cancel'), actionBody(reason))

export const retryInstruction = (instructionId: string, reason?: string) =>
  postJson<InstructionSummary>(actionPath(instructionId, 'retry'), actionBody(reason))
