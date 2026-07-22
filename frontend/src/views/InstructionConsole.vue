<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import {
  getAccounts,
  getDashboardSummary,
  getHealth,
  getInstructionDetail,
  getInstructions,
  getSignals,
  getStrategies,
} from '../api/trade'
import { readableError } from '../api/client'
import type {
  DashboardSummary,
  HealthResponse,
  InstructionDetail,
  InstructionFilters as InstructionFilterValues,
  InstructionSummary,
  Strategy,
  StrategySignal,
  TradeAccount,
} from '../types/trade'
import { businessDateToday, formatBusinessDateTime } from '../utils/format'
import InstructionDetailDrawer from '../components/InstructionDetailDrawer.vue'
import InstructionFiltersPanel from '../components/InstructionFilters.vue'
import InstructionGroups from '../components/InstructionGroups.vue'
import SummaryCards from '../components/SummaryCards.vue'

const health = ref<HealthResponse | null>(null)
const summary = ref<DashboardSummary | null>(null)
const strategies = ref<Strategy[]>([])
const accounts = ref<TradeAccount[]>([])
const signals = ref<StrategySignal[]>([])
const instructions = ref<InstructionSummary[]>([])
const filters = ref<InstructionFilterValues>({ include_history: false })
const initialLoading = ref(true)
const refreshing = ref(false)
const pageError = ref('')
const lastRefresh = ref<Date | null>(null)

const drawerVisible = ref(false)
const detail = ref<InstructionDetail | null>(null)
const detailLoading = ref(false)
const detailError = ref('')

let pageController: AbortController | null = null
let pageRequestId = 0
let detailController: AbortController | null = null
let detailRequestId = 0

const businessDate = computed(() => businessDateToday())
const lastRefreshText = computed(() => formatBusinessDateTime(lastRefresh.value))
const hasFilters = computed(() =>
  Boolean(
    filters.value.strategy_id ||
      filters.value.account_id ||
      filters.value.status ||
      filters.value.instruction_id ||
      filters.value.start_time ||
      filters.value.end_time ||
      filters.value.include_history,
  ),
)

async function loadPage(nextFilters: InstructionFilterValues = filters.value) {
  if (refreshing.value) pageController?.abort()
  const requestId = ++pageRequestId
  pageController?.abort()
  pageController = new AbortController()
  const firstLoad = initialLoading.value
  if (!firstLoad) refreshing.value = true
  pageError.value = ''
  try {
    const [nextHealth, nextSummary, nextStrategies, nextAccounts, nextSignals, nextInstructions] =
      await Promise.all([
        getHealth(pageController.signal),
        getDashboardSummary(pageController.signal),
        getStrategies(pageController.signal),
        getAccounts(pageController.signal),
        getSignals(pageController.signal),
        getInstructions(nextFilters, pageController.signal),
      ])
    if (requestId !== pageRequestId) return
    health.value = nextHealth
    summary.value = nextSummary
    strategies.value = nextStrategies
    accounts.value = nextAccounts
    signals.value = nextSignals
    instructions.value = nextInstructions
    filters.value = { ...nextFilters }
    lastRefresh.value = new Date()
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') return
    if (requestId === pageRequestId) pageError.value = readableError(error)
  } finally {
    if (requestId === pageRequestId) {
      initialLoading.value = false
      refreshing.value = false
    }
  }
}

function applyFilters(nextFilters: InstructionFilterValues) {
  loadPage(nextFilters)
}

async function openDetail(instructionId: string) {
  drawerVisible.value = true
  detailController?.abort()
  detailController = new AbortController()
  const requestId = ++detailRequestId
  detail.value = null
  detailError.value = ''
  detailLoading.value = true
  try {
    const nextDetail = await getInstructionDetail(instructionId, detailController.signal)
    if (requestId === detailRequestId) detail.value = nextDetail
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') return
    if (requestId === detailRequestId) detailError.value = readableError(error)
  } finally {
    if (requestId === detailRequestId) detailLoading.value = false
  }
}

function closeDetail() {
  detailController?.abort()
  detailRequestId += 1
  detail.value = null
  detailError.value = ''
  detailLoading.value = false
}

onMounted(() => loadPage())
onBeforeUnmount(() => {
  pageController?.abort()
  detailController?.abort()
})
</script>

<template>
  <main class="console-page">
    <header class="page-header">
      <div>
        <p class="eyebrow">PRIVATE FUND · INTERNAL DEMO</p>
        <h1>交易指令监控台</h1>
        <p class="page-subtitle">按策略信号查看账户级篮子指令、执行状态与版本历史</p>
      </div>
      <div class="header-meta">
        <div class="meta-item">
          <span>业务日期</span>
          <strong>{{ businessDate }}</strong>
        </div>
        <div class="meta-item">
          <span>最后刷新</span>
          <strong>{{ lastRefreshText }}</strong>
        </div>
        <el-button type="primary" :loading="refreshing" :disabled="initialLoading" @click="loadPage()">
          刷新数据
        </el-button>
      </div>
    </header>

    <el-alert
      v-if="health?.demo_mode !== false"
      class="demo-alert"
      title="当前为本地演示环境，不连接真实交易系统。"
      type="warning"
      :closable="false"
      show-icon
    />
    <el-alert
      v-else
      class="demo-alert"
      title="当前为只读环境，页面不会发起任何交易操作。"
      type="info"
      :closable="false"
      show-icon
    />
    <el-alert
      v-if="pageError"
      class="page-error"
      :title="pageError"
      type="error"
      show-icon
      @close="pageError = ''"
    >
      <template #default>
        <el-button link type="danger" @click="loadPage()">重新连接</el-button>
      </template>
    </el-alert>

    <SummaryCards :summary="summary" :loading="initialLoading || refreshing" />

    <InstructionFiltersPanel
      :strategies="strategies"
      :accounts="accounts"
      :loading="initialLoading || refreshing"
      @query="applyFilters"
    />

    <InstructionGroups
      :instructions="instructions"
      :loading="initialLoading || refreshing"
      :has-filters="hasFilters"
      @detail="openDetail"
    />

    <InstructionDetailDrawer
      v-model="drawerVisible"
      :detail="detail"
      :loading="detailLoading"
      :error="detailError"
      @select-version="openDetail"
      @closed="closeDetail"
    />
  </main>
</template>
