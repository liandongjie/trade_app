import type {
  InstructionEventType,
  InstructionItemStatus,
  InstructionStatus,
  SignalStatus,
} from '../types/trade'
import type {
  DemoBasketStatus,
  DemoBehaviorEventType,
  DemoScenarioStep,
  DemoTriggerType,
} from '../types/demoScenario'

export type TagTone = 'primary' | 'success' | 'warning' | 'info' | 'danger'

export const instructionStatusMeta: Record<InstructionStatus, { label: string; tone: TagTone }> = {
  PENDING_CONFIRM: { label: '待确认', tone: 'warning' },
  CONFIRMED: { label: '已确认/待执行', tone: 'primary' },
  EXECUTING: { label: '执行中', tone: 'primary' },
  COMPLETED: { label: '已完成', tone: 'success' },
  CANCELED: { label: '已取消', tone: 'info' },
  PARTIALLY_CANCELED: { label: '部分执行后取消', tone: 'warning' },
  REPLACED: { label: '已被替代', tone: 'info' },
  ERROR: { label: '异常', tone: 'danger' },
}

export const instructionStatuses = Object.entries(instructionStatusMeta).map(([value, meta]) => ({
  value: value as InstructionStatus,
  label: meta.label,
}))

export const signalStatusMeta: Record<SignalStatus, { label: string; tone: TagTone }> = {
  UPDATING: { label: '更新中', tone: 'info' },
  AVAILABLE: { label: '可用', tone: 'success' },
  FAILED: { label: '更新失败', tone: 'danger' },
}

export const itemStatusMeta: Record<InstructionItemStatus, { label: string; tone: TagTone }> = {
  PENDING: { label: '待执行', tone: 'info' },
  PARTIALLY_EXECUTED: { label: '部分执行', tone: 'warning' },
  COMPLETED: { label: '已完成', tone: 'success' },
  CANCELED: { label: '已取消', tone: 'info' },
  PARTIALLY_CANCELED: { label: '部分执行后取消', tone: 'warning' },
}

export const eventTypeLabel: Record<InstructionEventType, string> = {
  GENERATED: '指令生成',
  CONFIRMED: '确认指令',
  REBUILT: '重建指令',
  CANCELED: '取消指令',
  EXECUTION_ADVANCED: '执行推进',
  COMPLETED: '执行完成',
  ERROR: '发生异常',
  RETRIED: '异常重试',
}

export const sideLabel = { BUY: '买入', SELL: '卖出' } as const

export const demoStepMeta: Record<DemoScenarioStep, { label: string; tone: TagTone }> = {
  V1_BASKET_EXECUTING: { label: '原篮子执行中', tone: 'primary' },
  V2_AVAILABLE: { label: 'V2新信号可用', tone: 'primary' },
  CANCELLATION_REQUESTED: { label: '已提交停止撤单', tone: 'warning' },
  CANCELLATION_PARTIAL: { label: '撤单处理中', tone: 'warning' },
  CANCELLATION_COMPLETED: { label: '全部撤单完成', tone: 'success' },
  ACCOUNT_REFRESHED: { label: '账户数据已刷新', tone: 'success' },
  REBUILD_SUCCEEDED: { label: '重建成功', tone: 'success' },
}

export const demoScenarioSteps = Object.entries(demoStepMeta).map(([value, meta]) => ({
  value: value as DemoScenarioStep,
  label: meta.label,
}))

export const demoBasketStatusMeta: Record<DemoBasketStatus, { label: string; tone: TagTone }> = {
  EXECUTING: { label: '执行中', tone: 'primary' },
  CANCELLING: { label: '撤单中', tone: 'warning' },
  STOPPED: { label: '已停止', tone: 'info' },
  GENERATED: { label: '已生成', tone: 'success' },
}

export const demoTriggerTypeLabel: Record<DemoTriggerType, string> = {
  AUTO_SIGNAL: '新信号自动生成',
  MANUAL_REBUILD: '人工重新生成',
}

export const demoBehaviorEventLabel: Record<DemoBehaviorEventType, string> = {
  V1_SIGNAL_AVAILABLE: 'V1信号可用',
  V1_BASKET_AUTO_GENERATED: 'V1篮子自动生成',
  V2_SIGNAL_AVAILABLE: 'V2信号可用',
  BASKET_STOP_AND_CANCEL_REQUESTED: '停止并撤单请求',
  CANCELLATION_PROGRESS_UPDATED: '撤单进度更新',
  CANCELLATION_COMPLETED: '撤单完成',
  ACCOUNT_SNAPSHOT_REFRESHED: '账户快照已刷新',
  MANUAL_REBUILD_REQUESTED: '人工重建请求',
  BASKET_REBUILD_SUCCEEDED: '篮子重建成功',
}
