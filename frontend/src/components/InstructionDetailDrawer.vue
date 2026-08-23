<script setup lang="ts">
import { ref, watch } from 'vue'
import type { InstructionDetail, InstructionItemStatus } from '../types/trade'
import {
  formatBusinessDateTime,
  formatDiff,
  formatMoney,
  formatPercent,
  progressNumber,
} from '../utils/format'
import { instructionStatusMeta, itemStatusMeta, sideLabel } from '../utils/status'
import InstructionContextPanel from './InstructionContextPanel.vue'
import InstructionEventTimeline from './InstructionEventTimeline.vue'
import InstructionVersionChain from './InstructionVersionChain.vue'

const props = defineProps<{
  modelValue: boolean
  detail: InstructionDetail | null
  loading: boolean
  error: string
}>()

const activeTab = ref('overview')

watch(
  () => props.modelValue,
  (isOpen) => {
    if (isOpen) activeTab.value = 'overview'
  },
)

const emit = defineEmits<{
  'update:modelValue': [value: boolean]
  'select-version': [instructionId: string]
  closed: []
}>()

const itemMeta = (status: InstructionItemStatus) => itemStatusMeta[status]
const sideText = (side: 'BUY' | 'SELL') => sideLabel[side]
</script>

<template>
  <el-drawer
    :model-value="modelValue"
    size="78%"
    direction="rtl"
    destroy-on-close
    @update:model-value="emit('update:modelValue', $event)"
    @closed="emit('closed')"
  >
    <template #header>
      <div class="drawer-heading">
        <div>
          <p class="eyebrow">账户级指令</p>
          <h2>{{ detail?.instruction_id || '指令详情' }}</h2>
        </div>
        <el-tag v-if="detail" :type="instructionStatusMeta[detail.status].tone" size="large">
          {{ instructionStatusMeta[detail.status].label }}
        </el-tag>
      </div>
    </template>

    <div v-if="loading" class="drawer-loading">
      <el-skeleton :rows="12" animated />
    </div>
    <el-result v-else-if="error" icon="error" title="详情加载失败" :sub-title="error" />
    <div v-else-if="detail" class="drawer-content">
      <el-tabs v-model="activeTab">
        <el-tab-pane label="指令概要" name="overview">
          <el-descriptions :column="3" border>
            <el-descriptions-item label="策略">{{ detail.strategy_name }}</el-descriptions-item>
            <el-descriptions-item label="信号 ID">{{ detail.signal_id }}</el-descriptions-item>
            <el-descriptions-item label="策略更新时间">{{ formatBusinessDateTime(detail.signal_time) }}</el-descriptions-item>
            <el-descriptions-item label="产品">
              {{ detail.product_name }}（{{ detail.product_id }}）
            </el-descriptions-item>
            <el-descriptions-item label="交易账户">
              {{ detail.account_name }}（{{ detail.account_id }}）
            </el-descriptions-item>
            <el-descriptions-item label="指令 ID">{{ detail.instruction_id }}</el-descriptions-item>
            <el-descriptions-item label="版本">V{{ detail.version }}</el-descriptions-item>
            <el-descriptions-item label="当前状态">
              {{ instructionStatusMeta[detail.status].label }}
            </el-descriptions-item>
            <el-descriptions-item label="目标市值">{{ formatMoney(detail.target_market_value) }}</el-descriptions-item>
            <el-descriptions-item label="计划买入">{{ formatMoney(detail.planned_buy_amount) }}</el-descriptions-item>
            <el-descriptions-item label="计划卖出">{{ formatMoney(detail.planned_sell_amount) }}</el-descriptions-item>
            <el-descriptions-item label="买/卖换手">
              <div class="direction-values">
                <span><b class="side-buy">买</b>{{ formatPercent(detail.buy_turnover) }}</span>
                <span><b class="side-sell">卖</b>{{ formatPercent(detail.sell_turnover) }}</span>
              </div>
            </el-descriptions-item>
            <el-descriptions-item label="Diff">
              <span :class="`diff-${formatDiff(detail.amount_diff).tone}`">{{ formatDiff(detail.amount_diff).text }}</span>
            </el-descriptions-item>
            <el-descriptions-item label="买/卖进度" :span="2">
              <div class="direction-progress-stack detail-direction-progress">
                <div class="direction-progress-row">
                  <b class="side-buy">买</b>
                  <template v-if="detail.buy_execution_progress !== null">
                    <el-progress :percentage="progressNumber(detail.buy_execution_progress)" :show-text="false" />
                    <span>{{ formatPercent(detail.buy_execution_progress) }}</span>
                  </template>
                  <span v-else class="no-direction-plan">—</span>
                </div>
                <div class="direction-progress-row">
                  <b class="side-sell">卖</b>
                  <template v-if="detail.sell_execution_progress !== null">
                    <el-progress :percentage="progressNumber(detail.sell_execution_progress)" :show-text="false" />
                    <span>{{ formatPercent(detail.sell_execution_progress) }}</span>
                  </template>
                  <span v-else class="no-direction-plan">—</span>
                </div>
              </div>
            </el-descriptions-item>
            <el-descriptions-item label="创建时间">{{ formatBusinessDateTime(detail.generated_at) }}</el-descriptions-item>
            <el-descriptions-item label="更新时间">{{ formatBusinessDateTime(detail.updated_at) }}</el-descriptions-item>
            <el-descriptions-item label="确认时间">{{ formatBusinessDateTime(detail.confirmed_at) }}</el-descriptions-item>
            <el-descriptions-item label="完成时间">{{ formatBusinessDateTime(detail.completed_at) }}</el-descriptions-item>
            <el-descriptions-item label="取消原因">{{ detail.cancel_reason || '—' }}</el-descriptions-item>
            <el-descriptions-item label="异常信息" :span="2">{{ detail.error_message || '—' }}</el-descriptions-item>
          </el-descriptions>

          <h3 class="drawer-section-title">股票级指令明细</h3>
          <el-table :data="detail.items" border stripe>
            <el-table-column prop="symbol" label="股票代码" width="110" />
            <el-table-column prop="symbol_name" label="股票名称" min-width="120" />
            <el-table-column label="方向" width="80">
              <template #default="scope">
                <span :class="scope.row.side === 'BUY' ? 'side-buy' : 'side-sell'">{{ sideText(scope.row.side) }}</span>
              </template>
            </el-table-column>
            <el-table-column label="参考价格" width="130" align="right">
              <template #default="scope">{{ formatMoney(scope.row.reference_price) }}</template>
            </el-table-column>
            <el-table-column prop="planned_quantity" label="计划数量" width="110" align="right" />
            <el-table-column prop="executed_quantity" label="已执行" width="100" align="right" />
            <el-table-column prop="remaining_quantity" label="剩余数量" width="110" align="right" />
            <el-table-column label="计划金额" width="150" align="right">
              <template #default="scope">{{ formatMoney(scope.row.planned_amount) }}</template>
            </el-table-column>
            <el-table-column label="已执行金额" width="150" align="right">
              <template #default="scope">{{ formatMoney(scope.row.executed_amount) }}</template>
            </el-table-column>
            <el-table-column label="明细状态" width="140">
              <template #default="scope">
                <el-tag :type="itemMeta(scope.row.status).tone" effect="light">
                  {{ itemMeta(scope.row.status).label }}
                </el-tag>
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>

        <el-tab-pane label="生成上下文" name="context">
          <InstructionContextPanel :context="detail.generation_context" />
        </el-tab-pane>

        <el-tab-pane label="行为日志" name="events">
          <InstructionEventTimeline :events="detail.events" />
        </el-tab-pane>

        <el-tab-pane label="生成尝试" name="attempt">
          <template v-if="detail.generation_attempt">
            <el-descriptions :column="1" border>
              <el-descriptions-item label="状态">
                <el-tag
                  :type="detail.generation_attempt.status === 'SUCCEEDED' ? 'success' : detail.generation_attempt.status === 'FAILED' ? 'danger' : 'warning'"
                  effect="light"
                >
                  {{ detail.generation_attempt.status }}
                </el-tag>
              </el-descriptions-item>
              <el-descriptions-item label="request_id">
                {{ detail.generation_attempt.request_id || '—' }}
              </el-descriptions-item>
              <el-descriptions-item label="配置版本">
                {{ detail.generation_attempt.config_version ?? '—' }}
              </el-descriptions-item>
              <el-descriptions-item label="生成指令">
                {{ detail.generation_attempt.instruction_id || '—' }}
              </el-descriptions-item>
              <el-descriptions-item label="操作人">
                {{ detail.generation_attempt.actor || '—' }}
              </el-descriptions-item>
              <el-descriptions-item label="错误信息">
                {{ detail.generation_attempt.error_message || '—' }}
              </el-descriptions-item>
              <el-descriptions-item label="创建时间">
                {{ detail.generation_attempt.created_at }}
              </el-descriptions-item>
            </el-descriptions>
          </template>
          <el-empty v-else description="无生成尝试记录" />
        </el-tab-pane>

        <el-tab-pane :label="`版本链 (${detail.version_chain.length})`" name="versions">
          <InstructionVersionChain
            :versions="detail.version_chain"
            :current-instruction-id="detail.instruction_id"
            :loading="loading"
            @select="emit('select-version', $event)"
          />
        </el-tab-pane>
      </el-tabs>
    </div>
  </el-drawer>
</template>
