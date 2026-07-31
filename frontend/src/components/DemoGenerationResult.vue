<script setup lang="ts">
import type { DemoGeneration, DemoTradeSide } from '../types/demoScenario'
import { formatBusinessDateTime, formatMoney } from '../utils/format'
import { demoTriggerTypeLabel, sideLabel } from '../utils/status'

defineProps<{ generation: DemoGeneration | null }>()

function sideText(side: DemoTradeSide): string {
  return sideLabel[side]
}
</script>

<template>
  <section class="demo-panel demo-generation-panel">
    <div class="demo-panel-heading">
      <div>
        <p class="demo-section-kicker">DETERMINISTIC OUTPUT</p>
        <h2>固定生成结果</h2>
      </div>
    </div>
    <el-empty v-if="!generation" description="尚未发起重新生成" :image-size="64" />
    <template v-else>
      <el-descriptions :column="3" border class="demo-descriptions">
        <el-descriptions-item label="Attempt ID"><code>{{ generation.attempt_id }}</code></el-descriptions-item>
        <el-descriptions-item label="Basket ID"><code>{{ generation.basket_id ?? '—' }}</code></el-descriptions-item>
        <el-descriptions-item label="状态"><el-tag type="success">生成成功</el-tag></el-descriptions-item>
        <el-descriptions-item label="触发方式">{{ demoTriggerTypeLabel[generation.trigger_type] }}</el-descriptions-item>
        <el-descriptions-item label="生成时间">{{ formatBusinessDateTime(generation.generated_at) }}</el-descriptions-item>
        <el-descriptions-item label="金额汇总">
          买入 {{ formatMoney(generation.totals.buy_amount) }} · 卖出 {{ formatMoney(generation.totals.sell_amount) }}
        </el-descriptions-item>
      </el-descriptions>

      <h3 class="demo-subheading">理论调整</h3>
      <div class="demo-table-scroll">
        <el-table :data="generation.theoretical_adjustments" class="demo-data-table" size="small">
          <el-table-column prop="symbol" label="标的" min-width="125" />
          <el-table-column label="方向" min-width="90">
            <template #default="{ row }"><span :class="`side-${row.side.toLowerCase()}`">{{ sideText(row.side) }}</span></template>
          </el-table-column>
          <el-table-column prop="quantity" label="理论数量" min-width="110" />
          <el-table-column prop="price" label="价格" min-width="90" />
          <el-table-column label="理论金额" min-width="130">
            <template #default="{ row }">{{ formatMoney(row.amount) }}</template>
          </el-table-column>
        </el-table>
      </div>

      <h3 class="demo-subheading">实际可执行订单</h3>
      <div class="demo-table-scroll">
        <el-table :data="generation.executable_orders" class="demo-data-table demo-executable-table" size="small">
          <el-table-column prop="symbol" label="标的" min-width="125" />
          <el-table-column label="方向" min-width="90">
            <template #default="{ row }"><el-tag type="danger">{{ sideText(row.side) }}</el-tag></template>
          </el-table-column>
          <el-table-column prop="quantity" label="实际数量" min-width="110" />
          <el-table-column prop="price" label="价格" min-width="90" />
          <el-table-column label="实际金额" min-width="130">
            <template #default="{ row }">{{ formatMoney(row.amount) }}</template>
          </el-table-column>
        </el-table>
      </div>

      <div class="demo-result-grid">
        <div>
          <h3 class="demo-subheading">剔除项</h3>
          <div v-for="item in generation.excluded_items" :key="item.symbol" class="demo-excluded-item">
            <code>{{ item.symbol }}</code><el-tag type="info">{{ item.reason }}</el-tag>
          </div>
        </div>
        <div>
          <h3 class="demo-subheading">警告</h3>
          <el-alert
            v-for="warning in generation.warnings"
            :key="warning.code"
            :title="warning.message"
            :description="warning.code"
            type="warning"
            :closable="false"
            show-icon
          />
        </div>
      </div>
    </template>
  </section>
</template>
