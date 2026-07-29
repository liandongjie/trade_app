<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import type { InstructionFilters, InstructionStatus, Strategy, TradeAccount } from '../types/trade'
import { instructionStatuses } from '../utils/status'
import { toShanghaiIso } from '../utils/format'

const props = defineProps<{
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
const advancedSections = ref<string[]>([])
const accountKeyword = ref('')

const filteredAccounts = computed(() => {
  const keyword = accountKeyword.value.trim().toLowerCase()
  if (!keyword) return props.accounts
  return props.accounts.filter((account) =>
    [account.product_name, account.product_id, account.account_name, account.account_id].some(
      (value) => value.toLowerCase().includes(keyword),
    ),
  )
})

function filterAccounts(keyword: string) {
  accountKeyword.value = keyword
}

function handleAccountVisible(visible: boolean) {
  if (!visible) accountKeyword.value = ''
}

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
  accountKeyword.value = ''
  submit()
}
</script>

<template>
  <section class="filter-panel" aria-label="指令筛选">
    <el-form :model="form" label-position="top" @submit.prevent="submit">
      <div class="filter-grid common-filter-grid">
        <el-form-item label="策略">
          <el-select v-model="form.strategyId" clearable placeholder="全部策略">
            <el-option v-for="strategy in strategies" :key="strategy.id" :label="strategy.name" :value="strategy.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="交易账户">
          <el-select
            v-model="form.accountId"
            clearable
            filterable
            popper-class="account-select-dropdown"
            placeholder="按产品或账户搜索"
            :filter-method="filterAccounts"
            @clear="accountKeyword = ''"
            @visible-change="handleAccountVisible"
          >
            <el-option
              v-for="account in filteredAccounts"
              :key="account.account_id"
              :label="`${account.product_name} / ${account.account_name} · ${account.account_id}`"
              :value="account.account_id"
            >
              <div class="account-option" :title="`产品 ID：${account.product_id}`">
                <strong>{{ account.product_name }}</strong>
                <small>{{ account.account_name }} · {{ account.account_id }}</small>
              </div>
            </el-option>
          </el-select>
        </el-form-item>
        <el-form-item label="状态">
          <el-select v-model="form.status" clearable placeholder="全部状态">
            <el-option v-for="status in instructionStatuses" :key="status.value" :label="status.label" :value="status.value" />
          </el-select>
        </el-form-item>
      </div>
      <el-collapse v-model="advancedSections" class="advanced-filter-collapse">
        <el-collapse-item title="更多筛选" name="advanced">
          <div class="filter-grid advanced-filter-grid">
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
            <el-form-item label="历史版本">
              <el-switch v-model="form.includeHistory" active-text="显示历史版本" />
            </el-form-item>
          </div>
        </el-collapse-item>
      </el-collapse>
      <div class="filter-actions filter-actions-end">
        <div class="filter-buttons">
          <el-button :disabled="loading" @click="reset">重置筛选</el-button>
          <el-button type="primary" :loading="loading" native-type="submit">查询</el-button>
        </div>
      </div>
    </el-form>
  </section>
</template>
