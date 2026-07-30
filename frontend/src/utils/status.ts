import type {
  InstructionEventType,
  InstructionItemStatus,
  InstructionStatus,
  SignalStatus,
} from '../types/trade'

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
