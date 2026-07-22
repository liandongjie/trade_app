<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { InstructionStatus, InstructionSummary } from '../types/trade'
import { formatBusinessDateTime, formatDiff, formatMoney, progressNumber } from '../utils/format'
import { instructionStatusMeta } from '../utils/status'

const props = defineProps<{
  instructions: InstructionSummary[]
  loading: boolean
  hasFilters: boolean
}>()

const emit = defineEmits<{ detail: [instructionId: string] }>()

const statusMeta = (status: InstructionStatus) => instructionStatusMeta[status]

interface SignalGroup {
  signalId: string
  signalTime: string
  instructions: InstructionSummary[]
}

interface StrategyGroup {
  strategyId: string
  strategyName: string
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
  return [...strategies.values()]
})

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
        v-if="!loading && instructions.length === 0"
        :description="hasFilters ? '没有符合当前筛选条件的指令' : '暂无交易指令'"
      />

      <article v-for="strategy in groups" v-else :key="strategy.strategyId" class="strategy-block">
        <header class="strategy-heading">
          <div>
            <h3>{{ strategy.strategyName }}</h3>
            <span>{{ strategy.strategyId }}</span>
          </div>
          <el-tag type="info" effect="plain">{{ strategy.signals.length }} 个信号</el-tag>
        </header>

        <el-collapse v-model="expandedSignals">
          <el-collapse-item
            v-for="signal in strategy.signals"
            :key="signal.signalId"
            :name="`${strategy.strategyId}:${signal.signalId}`"
          >
            <template #title>
              <div class="signal-title">
                <strong>{{ signal.signalId }}</strong>
                <span>信号时间 {{ formatBusinessDateTime(signal.signalTime) }}</span>
                <el-tag size="small" effect="plain">{{ signal.instructions.length }} 个账户版本</el-tag>
              </div>
            </template>

            <el-table :data="signal.instructions" stripe table-layout="fixed">
              <el-table-column prop="account_name" label="账户" width="120" fixed />
              <el-table-column label="指令 ID" min-width="230" show-overflow-tooltip>
                <template #default="scope">{{ scope.row.instruction_id }}</template>
              </el-table-column>
              <el-table-column label="版本" width="76" align="center">
                <template #default="scope">V{{ scope.row.version }}</template>
              </el-table-column>
              <el-table-column label="目标市值" width="155" align="right">
                <template #default="scope">{{ formatMoney(scope.row.target_market_value) }}</template>
              </el-table-column>
              <el-table-column label="计划买入" width="155" align="right">
                <template #default="scope">{{ formatMoney(scope.row.planned_buy_amount) }}</template>
              </el-table-column>
              <el-table-column label="计划卖出" width="155" align="right">
                <template #default="scope">{{ formatMoney(scope.row.planned_sell_amount) }}</template>
              </el-table-column>
              <el-table-column label="Diff" min-width="190">
                <template #default="scope">
                  <span class="diff-text" :class="`diff-${formatDiff(scope.row.amount_diff).tone}`">
                    {{ formatDiff(scope.row.amount_diff).text }}
                  </span>
                </template>
              </el-table-column>
              <el-table-column label="状态" width="140">
                <template #default="scope">
                  <el-tag :type="statusMeta(scope.row.status).tone" effect="light">
                    {{ statusMeta(scope.row.status).label }}
                  </el-tag>
                </template>
              </el-table-column>
              <el-table-column label="执行进度" width="155">
                <template #default="scope">
                  <div class="progress-cell">
                    <el-progress :percentage="progressNumber(scope.row.execution_progress)" :show-text="false" />
                    <span>{{ scope.row.execution_progress }}%</span>
                  </div>
                </template>
              </el-table-column>
              <el-table-column label="生成时间" width="175">
                <template #default="scope">{{ formatBusinessDateTime(scope.row.generated_at) }}</template>
              </el-table-column>
              <el-table-column label="操作" width="90" fixed="right" align="center">
                <template #default="scope">
                  <el-button link type="primary" @click="emit('detail', scope.row.instruction_id)">详情</el-button>
                </template>
              </el-table-column>
            </el-table>
          </el-collapse-item>
        </el-collapse>
      </article>
    </div>
  </section>
</template>
