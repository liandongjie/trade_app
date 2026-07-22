<script setup lang="ts">
import { computed } from 'vue'
import type { GenerationContext } from '../types/trade'
import { formatMoney, formatRatioPercent } from '../utils/format'

const props = defineProps<{ context: GenerationContext }>()

const constraints = computed(() =>
  Object.entries(props.context.constraints).map(([key, value]) => ({
    key,
    label: key === 'max_single_symbol_weight' ? '单票最大权重' : key,
    value: key === 'max_single_symbol_weight' && typeof value === 'string'
      ? formatRatioPercent(value)
      : displayValue(value),
  })),
)

function displayValue(value: unknown): string {
  if (value === null || value === undefined) return '—'
  if (typeof value === 'boolean') return value ? '是' : '否'
  if (typeof value === 'string' || typeof value === 'number') return String(value)
  if (Array.isArray(value)) return `${value.length} 项配置`
  return '已配置结构化规则'
}
</script>

<template>
  <div class="context-panel">
    <el-descriptions :column="2" border>
      <el-descriptions-item label="总资产">{{ formatMoney(context.total_assets) }}</el-descriptions-item>
      <el-descriptions-item label="现金预留比例">{{ formatRatioPercent(context.cash_reserve_ratio) }}</el-descriptions-item>
    </el-descriptions>

    <h4>持仓快照</h4>
    <el-table :data="context.holdings" border size="small">
      <el-table-column prop="symbol" label="股票代码" width="120" />
      <el-table-column prop="symbol_name" label="股票名称" min-width="140" />
      <el-table-column prop="quantity" label="持仓数量" min-width="120" align="right" />
      <el-table-column label="参考价格" min-width="140" align="right">
        <template #default="scope">{{ formatMoney(scope.row.reference_price) }}</template>
      </el-table-column>
    </el-table>

    <h4>账户约束</h4>
    <el-descriptions v-if="constraints.length" :column="2" border>
      <el-descriptions-item v-for="constraint in constraints" :key="constraint.key" :label="constraint.label">
        {{ constraint.value }}
      </el-descriptions-item>
    </el-descriptions>
    <el-empty v-else description="未配置账户约束" :image-size="60" />
  </div>
</template>

