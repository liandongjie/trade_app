import { getJson, postJson } from './client'
import type { DemoRebuildReason, DemoScenarioAggregate } from '../types/demoScenario'

export const DEMO_REBUILD_SCENARIO_ID = 'DEMO-REBUILD-001'
const BASE_PATH = `/demo/scenarios/${DEMO_REBUILD_SCENARIO_ID}`

export const getDemoScenario = (signal?: AbortSignal) =>
  getJson<DemoScenarioAggregate>(BASE_PATH, undefined, signal)

export const resetDemoScenario = (signal?: AbortSignal) =>
  postJson<DemoScenarioAggregate>(`${BASE_PATH}/reset`, {}, signal)

export const publishDemoV2 = (signal?: AbortSignal) =>
  postJson<DemoScenarioAggregate>(`${BASE_PATH}/publish-v2`, {}, signal)

export const stopAndCancelDemoBasket = (requestId: string, signal?: AbortSignal) =>
  postJson<DemoScenarioAggregate>(
    `${BASE_PATH}/stop-and-cancel`,
    { request_id: requestId, actor_id: 'demo_trader' },
    signal,
    { 'X-Request-ID': requestId },
  )

export const advanceDemoCancellation = (signal?: AbortSignal) =>
  postJson<DemoScenarioAggregate>(`${BASE_PATH}/advance-cancellation`, {}, signal)

export const refreshDemoAccount = (signal?: AbortSignal) =>
  postJson<DemoScenarioAggregate>(`${BASE_PATH}/refresh-account`, {}, signal)

export const rebuildDemoBasket = (
  requestId: string,
  reason: DemoRebuildReason = 'NEW_SIGNAL',
  signal?: AbortSignal,
) =>
  postJson<DemoScenarioAggregate>(
    `${BASE_PATH}/rebuild`,
    { request_id: requestId, actor_id: 'demo_trader', reason },
    signal,
    { 'X-Request-ID': requestId },
  )
