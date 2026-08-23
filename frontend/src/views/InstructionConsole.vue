<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  cancelInstruction,
  confirmInstruction,
  getAccounts,
  getDashboardSummary,
  getHealth,
  getInstructionDetail,
  getInstructions,
  getLatestAvailableSignal,
  getSignals,
  getStrategies,
  rebuildInstruction,
  retryInstruction,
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
  StrategySignalDisplayState,
  TradeAccount,
  TraderInstructionAction,
} from '../types/trade'
import { businessDateToday, formatBusinessDateTime } from '../utils/format'
import { instructionStatusMeta } from '../utils/status'
import InstructionDetailDrawer from '../components/InstructionDetailDrawer.vue'
import InstructionFiltersPanel from '../components/InstructionFilters.vue'
import InstructionGroups from '../components/InstructionGroups.vue'
import SummaryCards from '../components/SummaryCards.vue'

const health = ref<HealthResponse | null>(null)
const summary = ref<DashboardSummary | null>(null)
const strategies = ref<Strategy[]>([])
const accounts = ref<TradeAccount[]>([])
const PAGE_SIZE = 50
const instructions = ref<InstructionSummary[]>([])
const nextCursor = ref<string | null>(null)
const signalStates = ref<Record<string, StrategySignalDisplayState>>({})
const filters = ref<InstructionFilterValues>({ include_history: false })
const initialLoading = ref(true)
const refreshing = ref(false)
const pageError = ref('')
const lastRefresh = ref<Date | null>(null)

const drawerVisible = ref(false)
const detail = ref<InstructionDetail | null>(null)
const detailLoading = ref(false)
const detailError = ref('')
const detailInstructionId = ref<string | null>(null)

const actionDialogVisible = ref(false)
const actionTarget = ref<InstructionSummary | null>(null)
const actionKind = ref<TraderInstructionAction>('confirm')
const actionReason = ref('')
const actionSubmitting = ref(false)
const actionError = ref('')

const actionLabels: Record<TraderInstructionAction, string> = {
  confirm: '确认',
  rebuild: '重建',
  cancel: '取消',
  retry: '重试',
}
const actionTitle = computed(() => `${actionLabels[actionKind.value]}交易指令`)
const actionReasonLength = computed(() => actionReason.value.trim().length)
const actionReasonTooLong = computed(() => actionReasonLength.value > 500)
const canSubmitAction = computed(() => !actionReasonTooLong.value)
const actionRemarkSuggestion = computed(() =>
  actionKind.value === 'rebuild' || actionKind.value === 'cancel'
    ? '建议填写原因，便于后续审计。'
    : '',
)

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

const emptySignalState = (): StrategySignalDisplayState => ({
  latestSignal: null,
  latestAvailableSignal: null,
  latestSignalLoaded: false,
  latestAvailableSignalLoaded: false,
  initialLoading: true,
  refreshing: false,
  error: null,
  hasSuccessfulData: false,
})

function targetStrategyIds(
  nextInstructions: InstructionSummary[],
  selectedStrategyId?: string,
): string[] {
  const ids = new Set(nextInstructions.map((instruction) => instruction.strategy_id))
  if (selectedStrategyId) ids.add(selectedStrategyId)
  return [...ids]
}

function beginSignalStateLoad(strategyIds: string[]) {
  const nextStates: Record<string, StrategySignalDisplayState> = {}
  strategyIds.forEach((strategyId) => {
    const current = signalStates.value[strategyId]
    nextStates[strategyId] = current
      ? {
          ...current,
          initialLoading: !current.hasSuccessfulData,
          refreshing: current.hasSuccessfulData,
          error: null,
        }
      : emptySignalState()
  })
  signalStates.value = nextStates
}

function latestSignalsByStrategy(nextSignals: StrategySignal[]): Map<string, StrategySignal> {
  const latest = new Map<string, StrategySignal>()
  nextSignals.forEach((signal) => {
    if (!latest.has(signal.strategy_id)) latest.set(signal.strategy_id, signal)
  })
  return latest
}

async function loadPage(nextFilters: InstructionFilterValues = filters.value) {
  if (refreshing.value) pageController?.abort()
  const requestId = ++pageRequestId
  pageController?.abort()
  pageController = new AbortController()
  const firstLoad = initialLoading.value
  if (!firstLoad) refreshing.value = true
  pageError.value = ''
  const controller = pageController
  const signalListResult = getSignals(controller.signal).then(
    (value) => ({ ok: true as const, value }),
    (error: unknown) => ({ ok: false as const, error }),
  )
  try {
    const [nextHealth, nextSummary, nextStrategies, nextAccounts, nextInstructionPage] =
      await Promise.all([
        getHealth(controller.signal),
        getDashboardSummary(controller.signal),
        getStrategies(controller.signal),
        getAccounts(controller.signal),
        getInstructions({ ...nextFilters, limit: PAGE_SIZE }, controller.signal),
      ])
    if (requestId !== pageRequestId) return

    const nextInstructions = nextInstructionPage.items
    nextCursor.value = nextInstructionPage.next_cursor
    const strategyIds = targetStrategyIds(nextInstructions, nextFilters.strategy_id)
    beginSignalStateLoad(strategyIds)
    health.value = nextHealth
    summary.value = nextSummary
    strategies.value = nextStrategies
    accounts.value = nextAccounts
    instructions.value = nextInstructions
    filters.value = { ...nextFilters }
    lastRefresh.value = new Date()

    const [nextSignalListResult, latestAvailableResults] = await Promise.all([
      signalListResult,
      Promise.allSettled(
        strategyIds.map((strategyId) => getLatestAvailableSignal(strategyId, controller.signal)),
      ),
    ])
    if (requestId !== pageRequestId || controller.signal.aborted) return

    const latestSignals = nextSignalListResult.ok
      ? latestSignalsByStrategy(nextSignalListResult.value)
      : new Map<string, StrategySignal>()
    const nextSignalStates: Record<string, StrategySignalDisplayState> = {}
    strategyIds.forEach((strategyId, index) => {
      const current = signalStates.value[strategyId] ?? emptySignalState()
      const errors: string[] = []
      let latestSignal = current.latestSignal
      let latestSignalLoaded = current.latestSignalLoaded
      if (nextSignalListResult.ok) {
        latestSignal = latestSignals.get(strategyId) ?? null
        latestSignalLoaded = true
      } else {
        errors.push(`最近信号：${readableError(nextSignalListResult.error)}`)
      }

      let latestAvailableSignal = current.latestAvailableSignal
      let latestAvailableSignalLoaded = current.latestAvailableSignalLoaded
      const latestAvailableResult = latestAvailableResults[index]
      if (latestAvailableResult.status === 'fulfilled') {
        latestAvailableSignal = latestAvailableResult.value
        latestAvailableSignalLoaded = true
      } else {
        errors.push(`当前最新可用信号：${readableError(latestAvailableResult.reason)}`)
      }

      nextSignalStates[strategyId] = {
        latestSignal,
        latestAvailableSignal,
        latestSignalLoaded,
        latestAvailableSignalLoaded,
        initialLoading: false,
        refreshing: false,
        error: errors.length
          ? `${current.hasSuccessfulData ? '刷新失败' : '加载失败'}：${errors.join('；')}`
          : null,
        hasSuccessfulData:
          current.hasSuccessfulData ||
          nextSignalListResult.ok ||
          latestAvailableResult.status === 'fulfilled',
      }
    })
    signalStates.value = nextSignalStates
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

async function loadMore() {
  if (!nextCursor.value || refreshing.value || initialLoading.value) return
  refreshing.value = true
  pageError.value = ''
  try {
    const page = await getInstructions({
      ...filters.value,
      limit: PAGE_SIZE,
      cursor: nextCursor.value,
    })
    instructions.value = [...instructions.value, ...page.items]
    nextCursor.value = page.next_cursor
  } catch (error) {
    pageError.value = readableError(error)
  } finally {
    refreshing.value = false
  }
}

async function openDetail(instructionId: string) {
  drawerVisible.value = true
  detailInstructionId.value = instructionId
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
  detailInstructionId.value = null
  detailError.value = ''
  detailLoading.value = false
}

function openAction(instruction: InstructionSummary, action: TraderInstructionAction) {
  actionTarget.value = instruction
  actionKind.value = action
  actionReason.value = ''
  actionError.value = ''
  actionDialogVisible.value = true
}

async function submitAction() {
  const target = actionTarget.value
  const reason = actionReason.value.trim()
  if (!target || reason.length > 500 || actionSubmitting.value) return

  actionSubmitting.value = true
  actionError.value = ''
  try {
    const requests: Record<TraderInstructionAction, (id: string, value?: string) => Promise<unknown>> = {
      confirm: confirmInstruction,
      rebuild: rebuildInstruction,
      cancel: cancelInstruction,
      retry: retryInstruction,
    }
    await requests[actionKind.value](target.instruction_id, reason || undefined)
    const refreshDetailId =
      drawerVisible.value && detailInstructionId.value === target.instruction_id
        ? target.instruction_id
        : null
    actionDialogVisible.value = false
    ElMessage.success(`${actionLabels[actionKind.value]}成功`)
    await Promise.all([
      loadPage(),
      refreshDetailId ? openDetail(refreshDetailId) : Promise.resolve(),
    ])
    actionReason.value = ''
    actionTarget.value = null
  } catch (error) {
    actionError.value = readableError(error)
  } finally {
    actionSubmitting.value = false
  }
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
        <el-button
          v-if="health?.demo_mode === true"
          tag="a"
          href="/demo/rebuild-scenario"
          plain
        >
          重建流程演示
        </el-button>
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
      :strategies="strategies"
      :selected-strategy-id="filters.strategy_id"
      :signal-states="signalStates"
      :loading="initialLoading || refreshing"
      :has-filters="hasFilters"
      @detail="openDetail"
      @action="openAction"
    />

    <div v-if="nextCursor" class="load-more-row">
      <el-button :loading="refreshing" @click="loadMore">加载更多</el-button>
    </div>

    <InstructionDetailDrawer
      v-model="drawerVisible"
      :detail="detail"
      :loading="detailLoading"
      :error="detailError"
      @select-version="openDetail"
      @closed="closeDetail"
    />

    <el-dialog
      v-model="actionDialogVisible"
      :title="actionTitle"
      width="560px"
      :close-on-click-modal="!actionSubmitting"
      :close-on-press-escape="!actionSubmitting"
      :show-close="!actionSubmitting"
    >
      <el-descriptions v-if="actionTarget" :column="1" border class="action-summary">
        <el-descriptions-item label="当前产品">
          {{ actionTarget.product_name }}（{{ actionTarget.product_id }}）
        </el-descriptions-item>
        <el-descriptions-item label="当前交易账户">
          {{ actionTarget.account_name }}（{{ actionTarget.account_id }}）
        </el-descriptions-item>
        <el-descriptions-item label="指令 ID">{{ actionTarget.instruction_id }}</el-descriptions-item>
        <el-descriptions-item label="当前状态">
          {{ instructionStatusMeta[actionTarget.status].label }}
        </el-descriptions-item>
        <el-descriptions-item label="操作名称">{{ actionLabels[actionKind] }}</el-descriptions-item>
      </el-descriptions>
      <el-form label-position="top" class="action-form" @submit.prevent="submitAction">
        <el-form-item label="备注（选填）" :error="actionReasonTooLong ? '备注不能超过 500 个字符' : ''">
          <el-input
            v-model="actionReason"
            type="textarea"
            :rows="4"
            placeholder="可填写本次操作备注"
            :disabled="actionSubmitting"
          />
          <div class="remark-help">
            <span>{{ actionRemarkSuggestion }}</span>
            <span :class="{ 'remark-count-error': actionReasonTooLong }">{{ actionReasonLength }}/500</span>
          </div>
        </el-form-item>
      </el-form>
      <el-alert v-if="actionError" :title="actionError" type="error" show-icon :closable="false" />
      <template #footer>
        <el-button :disabled="actionSubmitting" @click="actionDialogVisible = false">取消</el-button>
        <el-button
          type="primary"
          :loading="actionSubmitting"
          :disabled="!canSubmitAction"
          @click="submitAction"
        >
          确认{{ actionLabels[actionKind] }}
        </el-button>
      </template>
    </el-dialog>
  </main>
</template>
