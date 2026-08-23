export type DecimalString = string
export type IsoDateTimeString = string

export type InstructionStatus =
  | 'PENDING_CONFIRM'
  | 'CONFIRMED'
  | 'EXECUTING'
  | 'COMPLETED'
  | 'CANCELED'
  | 'PARTIALLY_CANCELED'
  | 'REPLACED'
  | 'ERROR'

export type InstructionItemStatus =
  | 'PENDING'
  | 'PARTIALLY_EXECUTED'
  | 'COMPLETED'
  | 'CANCELED'
  | 'PARTIALLY_CANCELED'

export type InstructionEventType =
  | 'GENERATED'
  | 'CONFIRMED'
  | 'REBUILT'
  | 'CANCELED'
  | 'EXECUTION_ADVANCED'
  | 'COMPLETED'
  | 'ERROR'
  | 'RETRIED'

export type InstructionAction =
  | 'confirm'
  | 'rebuild'
  | 'cancel'
  | 'advance_execution'
  | 'retry'
  | 'detail'

export type TraderInstructionAction = 'confirm' | 'rebuild' | 'cancel' | 'retry'

export interface HealthResponse {
  status: string
  app_env: string
  demo_mode: boolean
}

export interface DashboardSummary {
  today_signal_count: number
  instruction_counts: Record<InstructionStatus, number>
}

export interface Strategy {
  id: string
  name: string
  enabled: boolean
  created_at: IsoDateTimeString
}

export interface HoldingSnapshot {
  symbol: string
  symbol_name: string
  quantity: number
  reference_price: DecimalString
}

export type AccountConstraints = {
  max_single_symbol_weight?: DecimalString
} & Record<string, unknown>

export interface TradeAccount {
  id: string
  name: string
  account_id: string
  account_name: string
  product_id: string
  product_name: string
  total_assets: DecimalString
  cash_reserve_ratio: DecimalString
  holdings: HoldingSnapshot[]
  constraints: AccountConstraints
  enabled: boolean
  created_at: IsoDateTimeString
}

export interface SignalWeight {
  symbol: string
  symbol_name: string
  target_weight: DecimalString
  reference_price: DecimalString
}

export type SignalStatus = 'UPDATING' | 'AVAILABLE' | 'FAILED'

export interface StrategySignal {
  id: string
  strategy_id: string
  strategy_name: string
  signal_time: IsoDateTimeString // 监控台业务语义：策略更新时间。
  weights: SignalWeight[]
  status: SignalStatus
  error_message: string | null
  available_at: IsoDateTimeString | null
  created_at: IsoDateTimeString
  updated_at: IsoDateTimeString
}

export interface StrategySignalDisplayState {
  latestSignal: StrategySignal | null
  latestAvailableSignal: StrategySignal | null
  latestSignalLoaded: boolean
  latestAvailableSignalLoaded: boolean
  initialLoading: boolean
  refreshing: boolean
  error: string | null
  hasSuccessfulData: boolean
}

export interface InstructionSummary {
  instruction_id: string
  strategy_id: string
  strategy_name: string
  signal_id: string
  signal_time: IsoDateTimeString // 监控台业务语义：策略更新时间。
  account_id: string
  account_name: string
  product_id: string
  product_name: string
  version: number
  rebuild_from_id: string | null
  replaced_by_id: string | null
  target_market_value: DecimalString
  planned_buy_amount: DecimalString
  planned_sell_amount: DecimalString
  buy_turnover: DecimalString | null
  sell_turnover: DecimalString | null
  amount_diff: DecimalString
  status: InstructionStatus
  execution_progress: DecimalString
  buy_execution_progress: DecimalString | null
  sell_execution_progress: DecimalString | null
  generated_at: IsoDateTimeString
  updated_at: IsoDateTimeString
  confirmed_at: IsoDateTimeString | null
  completed_at: IsoDateTimeString | null
  cancel_reason: string | null
  error_message: string | null
  allowed_actions: InstructionAction[]
}

export interface GenerationContext {
  total_assets: DecimalString
  cash_reserve_ratio: DecimalString
  holdings: HoldingSnapshot[]
  constraints: AccountConstraints
}

export interface InstructionItem {
  id: number
  symbol: string
  symbol_name: string
  side: 'BUY' | 'SELL'
  planned_quantity: number
  executed_quantity: number
  remaining_quantity: number
  reference_price: DecimalString
  planned_amount: DecimalString
  executed_amount: DecimalString
  status: InstructionItemStatus
}

export interface InstructionEvent {
  id: number
  event_type: InstructionEventType
  from_status: InstructionStatus | null
  to_status: InstructionStatus
  actor: string
  detail: Record<string, unknown>
  created_at: IsoDateTimeString
}

export interface InstructionVersion {
  instruction_id: string
  version: number
  status: InstructionStatus
  rebuild_from_id: string | null
  replaced_by_id: string | null
}

export interface InstructionDetail extends InstructionSummary {
  generation_attempt: GenerationAttempt | null
  generation_context: GenerationContext
  items: InstructionItem[]
  events: InstructionEvent[]
  version_chain: InstructionVersion[]
}

export interface InstructionFilters {
  strategy_id?: string
  account_id?: string
  status?: InstructionStatus
  instruction_id?: string
  start_time?: string
  end_time?: string
  include_history: boolean
}

export interface InstructionPage {
  items: InstructionSummary[]
  next_cursor: string | null
}

export type GenerationAttemptStatus = 'PENDING' | 'SUCCEEDED' | 'FAILED'

export interface GenerationAttempt {
  id: number
  request_id: string | null
  status: GenerationAttemptStatus
  config_version: number | null
  instruction_id: string | null
  error_message: string | null
  actor: string | null
  created_at: IsoDateTimeString
  updated_at: IsoDateTimeString
}

export interface AccountStrategyConfig {
  id: number
  account_id: string
  account_name: string
  strategy_id: string
  strategy_name: string
  version: number
  config_snapshot: Record<string, unknown>
  enabled: boolean
  created_by: string
  updated_by: string
  created_at: IsoDateTimeString
  updated_at: IsoDateTimeString
}

export interface AccountStrategyConfigEvent {
  id: number
  action: string
  version: number
  actor: string
  detail: Record<string, unknown>
  created_at: IsoDateTimeString
}
