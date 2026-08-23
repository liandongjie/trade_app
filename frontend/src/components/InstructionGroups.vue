<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type {
  InstructionStatus,
  InstructionSummary,
  Strategy,
  StrategySignalDisplayState,
  TraderInstructionAction,
} from '../types/trade'
import {
  formatBusinessDateTime,
  formatDiff,
  formatMoney,
  formatPercent,
  progressNumber,
} from '../utils/format'
import { instructionStatusMeta } from '../utils/status'
import StrategySignalStatus from './StrategySignalStatus.vue'

const props = defineProps<{
  instructions: InstructionSummary[]
  strategies: Strategy[]
  selectedStrategyId?: string
  signalStates: Record<string, StrategySignalDisplayState>
  loading: boolean
  hasFilters: boolean
}>()

const emit = defineEmits<{
  detail: [instructionId: string]
  action: [instruction: InstructionSummary, action: TraderInstructionAction]
}>()

const statusMeta = (status: InstructionStatus) => instructionStatusMeta[status]
const rowToInstruction = (row: unknown) => row as InstructionSummary
const traderActionOrder: TraderInstructionAction[] = ['confirm', 'rebuild', 'cancel', 'retry']
const actionLabel: Record<TraderInstructionAction, string> = {
  confirm: '确认',
  rebuild: '重建',
  cancel: '取消',
  retry: '重试',
}

const traderActions = (instruction: InstructionSummary) =>
  traderActionOrder.filter((action) => instruction.allowed_actions.includes(action))

const actionType = (action: TraderInstructionAction): 'primary' | 'warning' | 'danger' => {
  if (action === 'confirm') return 'primary'
  if (action === 'cancel') return 'danger'
  return 'warning'
}

interface SignalGroup {
  signalId: string
  signalTime: string
  instructions: InstructionSummary[]
}

interface StrategyGroup {
  strategyId: string
  strategyName: string | null
  signals: SignalGroup[]
}

const groups = computed<StrategyGroup[]>(() => {
  const strategies = new Map<string, StrategyGroup>()
  const signalMaps = new Map<string, Map<string, SignalGroup>>()
  props.instructions.forEach((instruction) => {
    let strategy = strategies.get(instruction.strategy_id)
    if (!strategy) {
      strategy = {
        strategyId: instruction.strategy_id,
        strategyName: instruction.strategy_name,
        signals: [],
      }
      strategies.set(instruction.strategy_id, strategy)
      signalMaps.set(instruction.strategy_id, new Map())
    }
    const signals = signalMaps.get(instruction.strategy_id)!
    let signal = signals.get(instruction.signal_id)
    if (!signal) {
      signal = {
        signalId: instruction.signal_id,
        signalTime: instruction.signal_time,
        instructions: [],
      }
      signals.set(instruction.signal_id, signal)
      strategy.signals.push(signal)
    }
    signal.instructions.push(instruction)
  })
  if (props.selectedStrategyId && !strategies.has(props.selectedStrategyId)) {
    const selectedStrategy = props.strategies.find(
      (strategy) => strategy.id === props.selectedStrategyId,
    )
    strategies.set(props.selectedStrategyId, {
      strategyId: props.selectedStrategyId,
      strategyName: selectedStrategy?.name ?? null,
      signals: [],
    })
  }
  return [...strategies.values()]
})

const unloadedSignalState: StrategySignalDisplayState = {
  latestSignal: null,
  latestAvailableSignal: null,
  latestSignalLoaded: false,
  latestAvailableSignalLoaded: false,
  initialLoading: true,
  refreshing: false,
  error: null,
  hasSuccessfulData: false,
}

const signalState = (strategyId: string) => props.signalStates[strategyId] ?? unloadedSignalState

const expandedSignals = ref<string[]>([])

watch(
  () => groups.value.flatMap((strategy) => strategy.signals.map((signal) => `${strategy.strategyId}:${signal.signalId}`)),
  (groupKeys) => {
    const retainedKeys = expandedSignals.value.filter((key) => groupKeys.includes(key))
    expandedSignals.value = retainedKeys.length > 0 ? retainedKeys : groupKeys
  },
  { immediate: true },
)
</script>

<template>
  <section class="instruction-section" aria-label="账户级交易指令">
    <div class="section-heading">
      <div>
        <p class="eyebrow">账户级篮子</p>
        <h2>交易指令</h2>
      </div>
      <span class="result-count">{{ instructions.length }} 条结果</span>
    </div>

    <div v-loading="loading" class="instruction-content">
      <el-empty
        v-if="!loading && groups.length === 0"
        :description="hasFilters ? '没有符合当前筛选条件的指令' : '暂无交易指令'"
      />

      <article v-for="strategy in groups" v-else :key="strategy.strategyId" class="strategy-block">
        <header class="strategy-heading">
          <div>
            <h3>{{ strategy.strategyName || strategy.strategyId }}</h3>
            <span v-if="strategy.strategyName">{{ strategy.strategyId }}</span>
          </div>
          <el-tag type="info" effect="plain">{{ strategy.signals.length }} 个信号</el-tag>
        </header>

        <StrategySignalStatus :state="signalState(strategy.strategyId)" />

        <el-collapse v-if="strategy.signals.length" v-model="expandedSignals">
          <el-collapse-item
            v-for="signal in strategy.signals"
            :key="signal.signalId"
            :name="`${strategy.strategyId}:${signal.signalId}`"
          >
            <template #title>
              <div class="signal-title">
                <strong>{{ signal.signalId }}</strong>
                <span>策略更新时间 {{ formatBusinessDateTime(signal.signalTime) }}</span>
                <el-tag size="small" effect="plain">{{ signal.instructions.length }} 个账户版本</el-tag>
              </div>
            </template>

            <el-table class="instruction-table" :data="signal.instructions" stripe table-layout="fixed">
              <el-table-column label="产品 / 交易账户" min-width="142">
                <template #default="scope">
                  <div class="identity-cell" :title="`产品 ID：${scope.row.product_id}`">
                    <strong>{{ scope.row.product_name }}</strong>
                    <small>{{ scope.row.account_name }} · {{ scope.row.account_id }}</small>
                  </div>
                </template>
              </el-table-column>
              <el-table-column label="指令 ID" min-width="166">
                <template #default="scope">
                  <span class="instruction-id-cell" :title="scope.row.instruction_id">
                    {{ scope.row.instruction_id }}
                  </span>
                </template>
              </el-table-column>
              <el-table-column label="创建时间" width="96">
                <template #default="scope">
                  <span class="compact-datetime">{{ formatBusinessDateTime(scope.row.generated_at) }}</span>
                </template>
              </el-table-column>
              <el-table-column label="目标市值" width="102" align="right">
                <template #default="scope">{{ formatMoney(scope.row.target_market_value) }}</template>
              </el-table-column>
              <el-table-column label="买/卖金额" min-width="112" align="right">
                <template #default="scope">
                  <div class="direction-values">
                    <span><b class="side-buy">买</b>{{ formatMoney(scope.row.planned_buy_amount) }}</span>
                    <span><b class="side-sell">卖</b>{{ formatMoney(scope.row.planned_sell_amount) }}</span>
                  </div>
                </template>
              </el-table-column>
              <el-table-column label="买/卖换手" width="78" align="right">
                <template #default="scope">
                  <div class="direction-values">
                    <span><b class="side-buy">买</b>{{ formatPercent(scope.row.buy_turnover) }}</span>
                    <span><b class="side-sell">卖</b>{{ formatPercent(scope.row.sell_turnover) }}</span>
                  </div>
                </template>
              </el-table-column>
              <el-table-column label="Diff" min-width="90">
                <template #default="scope">
                  <span
                    class="diff-text"
                    :class="`diff-${formatDiff(scope.row.amount_diff).tone}`"
                    :title="formatDiff(scope.row.amount_diff).text"
                  >
                    {{ formatDiff(scope.row.amount_diff).text }}
                  </span>
                </template>
              </el-table-column>
              <el-table-column label="操作" width="118" align="center">
                <template #default="scope">
                  <div v-if="traderActions(rowToInstruction(scope.row)).length" class="action-buttons">
                    <el-button
                      v-for="action in traderActions(rowToInstruction(scope.row))"
                      :key="action"
                      link
                      size="small"
                      :type="actionType(action)"
                      @click="emit('action', rowToInstruction(scope.row), action)"
                    >
                      {{ actionLabel[action] }}
                    </el-button>
                  </div>
                  <span v-else>—</span>
                </template>
              </el-table-column>
              <el-table-column label="状态" width="110">
                <template #default="scope">
                  <el-tag :type="statusMeta(scope.row.status).tone" effect="light" size="small">
                    {{ statusMeta(scope.row.status).label }}
                  </el-tag>
                </template>
              </el-table-column>
              <el-table-column label="买/卖进度" min-width="132">
                <template #default="scope">
                  <div class="direction-progress-stack">
                    <div class="direction-progress-row">
                      <b class="side-buy">买</b>
                      <template v-if="scope.row.buy_execution_progress !== null">
                        <el-progress :percentage="progressNumber(scope.row.buy_execution_progress)" :show-text="false" />
                        <span>{{ formatPercent(scope.row.buy_execution_progress) }}</span>
                      </template>
                      <span v-else class="no-direction-plan">—</span>
                    </div>
                    <div class="direction-progress-row">
                      <b class="side-sell">卖</b>
                      <template v-if="scope.row.sell_execution_progress !== null">
                        <el-progress :percentage="progressNumber(scope.row.sell_execution_progress)" :show-text="false" />
                        <span>{{ formatPercent(scope.row.sell_execution_progress) }}</span>
                      </template>
                      <span v-else class="no-direction-plan">—</span>
                    </div>
                  </div>
                </template>
              </el-table-column>
              <el-table-column label="更新时间" width="96">
                <template #default="scope">
                  <span class="compact-datetime">{{ formatBusinessDateTime(scope.row.updated_at) }}</span>
                </template>
              </el-table-column>
              <el-table-column label="详情" width="46" align="center">
                <template #default="scope">
                  <el-button link type="primary" size="small" @click="emit('detail', scope.row.instruction_id)">详情</el-button>
                </template>
              </el-table-column>
            </el-table>
          </el-collapse-item>
        </el-collapse>
        <el-empty v-else class="strategy-instruction-empty" description="当前筛选条件下暂无交易指令" />
      </article>
    </div>
  </section>
</template>
