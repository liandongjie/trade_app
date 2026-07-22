<script setup lang="ts">
import { reactive } from 'vue'
import type { InstructionFilters, InstructionStatus, Strategy, TradeAccount } from '../types/trade'
import { instructionStatuses } from '../utils/status'
import { toShanghaiIso } from '../utils/format'

defineProps<{
  strategies: Strategy[]
  accounts: TradeAccount[]
  loading: boolean
}>()

const emit = defineEmits<{
  query: [filters: InstructionFilters]
}>()

interface FilterForm {
  strategyId: string
  accountId: string
  status: InstructionStatus | ''
  instructionId: string
  startTime: string
  endTime: string
  includeHistory: boolean
}

const emptyForm = (): FilterForm => ({
  strategyId: '',
  accountId: '',
  status: '',
  instructionId: '',
  startTime: '',
  endTime: '',
  includeHistory: false,
})

const form = reactive<FilterForm>(emptyForm())

function submit() {
  emit('query', {
    strategy_id: form.strategyId || undefined,
    account_id: form.accountId || undefined,
    status: form.status || undefined,
    instruction_id: form.instructionId.trim() || undefined,
    start_time: toShanghaiIso(form.startTime),
    end_time: toShanghaiIso(form.endTime),
    include_history: form.includeHistory,
  })
}

function reset() {
  Object.assign(form, emptyForm())
  submit()
}
</script>

<template>
  <section class="filter-panel" aria-label="指令筛选">
    <el-form :model="form" label-position="top" @submit.prevent="submit">
      <div class="filter-grid">
        <el-form-item label="策略">
          <el-select v-model="form.strategyId" clearable placeholder="全部策略">
            <el-option v-for="strategy in strategies" :key="strategy.id" :label="strategy.name" :value="strategy.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="交易账户">
          <el-select v-model="form.accountId" clearable placeholder="全部交易账户">
            <el-option
              v-for="account in accounts"
              :key="account.account_id"
              :label="`${account.product_name} / ${account.account_name}`"
              :value="account.account_id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="状态">
          <el-select v-model="form.status" clearable placeholder="全部状态">
            <el-option v-for="status in instructionStatuses" :key="status.value" :label="status.label" :value="status.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="指令 ID">
          <el-input v-model="form.instructionId" clearable placeholder="精确输入指令 ID" @keyup.enter="submit" />
        </el-form-item>
        <el-form-item label="开始时间">
          <el-date-picker
            v-model="form.startTime"
            type="datetime"
            value-format="YYYY-MM-DDTHH:mm:ss"
            format="YYYY-MM-DD HH:mm:ss"
            placeholder="上海时间"
          />
        </el-form-item>
        <el-form-item label="结束时间">
          <el-date-picker
            v-model="form.endTime"
            type="datetime"
            value-format="YYYY-MM-DDTHH:mm:ss"
            format="YYYY-MM-DD HH:mm:ss"
            placeholder="上海时间（不含）"
          />
        </el-form-item>
      </div>
      <div class="filter-actions">
        <el-switch v-model="form.includeHistory" active-text="显示历史版本" />
        <div class="filter-buttons">
          <el-button :disabled="loading" @click="reset">重置筛选</el-button>
          <el-button type="primary" :loading="loading" native-type="submit">查询</el-button>
        </div>
      </div>
    </el-form>
  </section>
</template>
