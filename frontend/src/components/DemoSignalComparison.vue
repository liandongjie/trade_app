<script setup lang="ts">
import { computed } from 'vue'
import type {
  DemoCurrentBasket,
  DemoScenarioStep,
  DemoSignal,
  DemoSignalWeight,
} from '../types/demoScenario'
import { formatBusinessDateTime, formatRatioPercent } from '../utils/format'

const props = defineProps<{
  scenarioStep: DemoScenarioStep
  latestAvailableSignal: DemoSignal
  currentBasket: DemoCurrentBasket
}>()

// DEMO-REBUILD-001 固定展示基准：只用于权重对比，不参与任何业务计算。
const v1Reference: DemoSignal = {
  signal_id: 'SIG-DEMO-V1',
  status: 'AVAILABLE',
  signal_time: '2026-07-30T09:20:00+08:00',
  available_at: '2026-07-30T09:20:00+08:00',
  weights: [
    { symbol: 'SIM001.SZ', target_weight: '0.250', reference_price: '10.00' },
    { symbol: 'SIM002.SZ', target_weight: '0.250', reference_price: '20.00' },
    { symbol: 'SIM003.SZ', target_weight: '0.250', reference_price: '25.00' },
    { symbol: 'SIM004.SZ', target_weight: '0.250', reference_price: '50.00' },
  ],
}

const v2Published = computed(() => props.scenarioStep !== 'V1_BASKET_EXECUTING')
const comparisonRows = computed(() =>
  v1Reference.weights.map((v1) => ({
    symbol: v1.symbol,
    v1,
    v2: props.latestAvailableSignal.weights.find((entry) => entry.symbol === v1.symbol) ?? null,
  })),
)

function weightText(weight: DemoSignalWeight | null): string {
  return weight ? formatRatioPercent(weight.target_weight) : '—'
}
</script>

<template>
  <section class="demo-panel demo-signal-panel">
    <div class="demo-panel-heading">
      <div>
        <p class="demo-section-kicker">SIGNAL COMPARISON</p>
        <h2>信号权重对比</h2>
      </div>
      <el-tag type="info" effect="plain">固定Demo基准</el-tag>
    </div>

    <div class="demo-signal-meta">
      <span>V1信号</span>
      <code title="SIG-DEMO-V1">SIG-DEMO-V1</code>
      <small>{{ formatBusinessDateTime(v1Reference.signal_time) }}</small>
    </div>

    <el-alert
      v-if="!v2Published"
      title="等待发布演示V2；当前只展示固定V1基准。"
      type="info"
      :closable="false"
      show-icon
    />
    <template v-else>
      <div class="demo-signal-meta demo-signal-meta-v2">
        <span>后端最新可用信号</span>
        <code :title="latestAvailableSignal.signal_id">{{ latestAvailableSignal.signal_id }}</code>
        <small>{{ formatBusinessDateTime(latestAvailableSignal.available_at) }}</small>
      </div>
      <el-alert
        :title="
          currentBasket.used_signal_id === 'SIG-DEMO-V1'
            ? '当前旧篮子仍使用SIG-DEMO-V1；V2可用不表示已经生成或交易。'
            : `当前新篮子使用${currentBasket.used_signal_id}。`
        "
        type="warning"
        :closable="false"
        show-icon
      />
    </template>

    <div class="demo-table-scroll">
      <el-table :data="comparisonRows" class="demo-data-table" size="small">
        <el-table-column prop="symbol" label="标的" min-width="130" />
        <el-table-column label="V1目标权重" min-width="130">
          <template #default="{ row }">{{ weightText(row.v1) }}</template>
        </el-table-column>
        <el-table-column label="V2目标权重" min-width="130">
          <template #default="{ row }">{{ v2Published ? weightText(row.v2) : '等待发布' }}</template>
        </el-table-column>
        <el-table-column label="参考价格" min-width="120">
          <template #default="{ row }">{{ row.v2?.reference_price ?? row.v1.reference_price }}</template>
        </el-table-column>
      </el-table>
    </div>
    <p class="demo-footnote">固定V1数据只用于本页面对比，不参与门禁、金额、数量或篮子计算。</p>
  </section>
</template>
