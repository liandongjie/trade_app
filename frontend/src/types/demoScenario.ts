import type { DecimalString, IsoDateTimeString } from './trade'

export type DemoScenarioStep =
  | 'V1_BASKET_EXECUTING'
  | 'V2_AVAILABLE'
  | 'CANCELLATION_REQUESTED'
  | 'CANCELLATION_PARTIAL'
  | 'CANCELLATION_COMPLETED'
  | 'ACCOUNT_REFRESHED'
  | 'REBUILD_SUCCEEDED'

export type DemoTriggerType = 'AUTO_SIGNAL' | 'MANUAL_REBUILD'
export type DemoBasketStatus = 'EXECUTING' | 'CANCELLING' | 'STOPPED' | 'GENERATED'
export type DemoRebuildReason =
  | 'NEW_SIGNAL'
  | 'CONFIG_CHANGED'
  | 'BASKET_UNSATISFACTORY'
  | 'GENERATION_FAILED'
  | 'MANUAL_ADJUSTMENT'
export type DemoTradeSide = 'BUY' | 'SELL'

export interface DemoSignalWeight {
  symbol: string
  target_weight: DecimalString
  reference_price: DecimalString
}

export interface DemoSignal {
  signal_id: string
  status: 'AVAILABLE'
  signal_time: IsoDateTimeString
  available_at: IsoDateTimeString
  weights: DemoSignalWeight[]
}

export interface DemoCurrentBasket {
  basket_id: string
  used_signal_id: string
  trigger_type: DemoTriggerType
  generation_attempt_id: string
  generated_at: IsoDateTimeString
  execution_started_at: IsoDateTimeString | null
  status: DemoBasketStatus
  has_fills: boolean
  submission_stopped: boolean
}

export interface DemoOrderGuard {
  reported_count: number
  pending_cancel_count: number
  canceled_count: number
  cancel_failed_count: number
  submission_stopped: boolean
}

export interface DemoAccountPosition {
  symbol: string
  quantity: number
  price: DecimalString
  market_value: DecimalString
  sellable_quantity: number
}

export interface DemoAccountSnapshot {
  snapshot_id: string
  total_assets: DecimalString
  available_cash: DecimalString
  position_updated_at: IsoDateTimeString
  cash_updated_at: IsoDateTimeString
  contains_frozen_positions: boolean
  contains_frozen_cash: boolean
  positions: DemoAccountPosition[]
}

export interface DemoConfigSnapshot {
  config_id: string
  product_id: string
  account_id: string
  alpha: string
  sub_strategy: string
  enabled: boolean
  signal_type: 'WEIGHT'
  bmk: string
  coefficient: DecimalString
  forbidden_symbols: string[]
  trade_start_time: string
  trade_end_time: string
  updated_at: IsoDateTimeString
  valid: boolean
}

export interface DemoGenerationOrder {
  symbol: string
  side: DemoTradeSide
  quantity: number
  price: DecimalString
  amount: DecimalString
}

export interface DemoExcludedItem {
  symbol: string
  reason: string
}

export interface DemoGenerationWarning {
  code: string
  message: string
}

export interface DemoGeneration {
  attempt_id: string
  basket_id: string | null
  status: 'SUCCEEDED' | 'FAILED'
  trigger_type: DemoTriggerType
  generated_at: IsoDateTimeString
  theoretical_adjustments: DemoGenerationOrder[]
  executable_orders: DemoGenerationOrder[]
  excluded_items: DemoExcludedItem[]
  warnings: DemoGenerationWarning[]
  totals: {
    buy_amount: DecimalString
    sell_amount: DecimalString
  }
}

export type DemoBlockingCode =
  | 'NO_AVAILABLE_SIGNAL'
  | 'BASKET_NOT_STOPPED'
  | 'ACTIVE_REPORTED_ORDERS'
  | 'PENDING_CANCEL_ORDERS'
  | 'ACCOUNT_SNAPSHOT_MISSING'
  | 'ACCOUNT_SNAPSHOT_STALE'
  | 'CONFIG_INVALID'
  | 'GENERATOR_UNAVAILABLE'
  | 'GENERATION_IN_PROGRESS'
  | 'SCENARIO_REBUILD_COMPLETED'

export interface DemoBlockingReason {
  code: DemoBlockingCode
  message: string
}

export interface DemoRebuildReadiness {
  allowed: boolean
  blocking_reasons: DemoBlockingReason[]
}

export type DemoBehaviorEventType =
  | 'V1_SIGNAL_AVAILABLE'
  | 'V1_BASKET_AUTO_GENERATED'
  | 'V2_SIGNAL_AVAILABLE'
  | 'BASKET_STOP_AND_CANCEL_REQUESTED'
  | 'CANCELLATION_PROGRESS_UPDATED'
  | 'CANCELLATION_COMPLETED'
  | 'ACCOUNT_SNAPSHOT_REFRESHED'
  | 'MANUAL_REBUILD_REQUESTED'
  | 'BASKET_REBUILD_SUCCEEDED'

export interface DemoBehaviorLog {
  log_id: string
  event_type: DemoBehaviorEventType
  actor_type: 'SYSTEM' | 'TRADER'
  actor_id: string
  occurred_at: IsoDateTimeString
  result: 'SUCCEEDED'
  details: Record<string, unknown>
}

export interface DemoScenarioAggregate {
  scenario_id: string
  scenario_step: DemoScenarioStep
  scenario_time: IsoDateTimeString
  scenario_version: number
  strategy: {
    strategy_id: string
    strategy_name: string
  }
  account: {
    account_id: string
    product_id: string
    alpha: string
  }
  latest_signal: DemoSignal
  latest_available_signal: DemoSignal
  current_basket: DemoCurrentBasket
  order_guard: DemoOrderGuard
  account_snapshot: DemoAccountSnapshot | null
  config_snapshot: DemoConfigSnapshot
  generation: DemoGeneration | null
  rebuild_readiness: DemoRebuildReadiness
  behavior_logs: DemoBehaviorLog[]
}
