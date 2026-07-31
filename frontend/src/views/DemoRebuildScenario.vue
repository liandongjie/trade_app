<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  advanceDemoCancellation,
  getDemoScenario,
  publishDemoV2,
  rebuildDemoBasket,
  refreshDemoAccount,
  resetDemoScenario,
  stopAndCancelDemoBasket,
} from '../api/demoScenario'
import { ApiClientError, readableError } from '../api/client'
import type { ApiBlockingReason } from '../api/client'
import type { DemoScenarioAggregate } from '../types/demoScenario'
import { formatBusinessDateTime, formatMoney } from '../utils/format'
import { createRequestId } from '../utils/requestId'
import {
  demoBasketStatusMeta,
  demoScenarioSteps,
  demoStepMeta,
  demoTriggerTypeLabel,
} from '../utils/status'
import DemoBehaviorTimeline from '../components/DemoBehaviorTimeline.vue'
import DemoGenerationResult from '../components/DemoGenerationResult.vue'
import DemoSignalComparison from '../components/DemoSignalComparison.vue'

const scenario = ref<DemoScenarioAggregate | null>(null)
const initialLoading = ref(true)
const refreshing = ref(false)
const writePending = ref(false)
const writeAction = ref('')
const uninitialized = ref(false)
const environmentUnavailable = ref(false)
const pageError = ref('')
const actionError = ref('')
const actionBlockingReasons = ref<ApiBlockingReason[]>([])
const cancelRequestId = ref<string | null>(null)
const rebuildRequestId = ref<string | null>(null)

let readAbortController: AbortController | null = null
let readRequestId = 0
let componentActive = true

const currentStepIndex = computed(() =>
  scenario.value
    ? demoScenarioSteps.findIndex((step) => step.value === scenario.value?.scenario_step)
    : -1,
)
const busy = computed(() => initialLoading.value || refreshing.value || writePending.value)

function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError'
}

function applyScenario(next: DemoScenarioAggregate) {
  scenario.value = next
  uninitialized.value = false
  environmentUnavailable.value = false
  pageError.value = ''
  actionBlockingReasons.value = []
}

async function loadScenario(options: { preserveActionError?: boolean } = {}) {
  const requestId = ++readRequestId
  readAbortController?.abort()
  readAbortController = new AbortController()
  const controller = readAbortController
  if (scenario.value) refreshing.value = true
  else initialLoading.value = true
  pageError.value = ''
  if (!options.preserveActionError) {
    actionError.value = ''
    actionBlockingReasons.value = []
  }
  try {
    const next = await getDemoScenario(controller.signal)
    if (!componentActive || requestId !== readRequestId) return
    applyScenario(next)
  } catch (error) {
    if (isAbortError(error) || !componentActive || requestId !== readRequestId) return
    if (
      error instanceof ApiClientError &&
      error.status === 404 &&
      error.code === 'DEMO_SCENARIO_NOT_FOUND'
    ) {
      scenario.value = null
      uninitialized.value = true
      environmentUnavailable.value = false
      return
    }
    if (error instanceof ApiClientError && error.status === 404 && !error.code) {
      scenario.value = null
      uninitialized.value = false
      environmentUnavailable.value = true
      return
    }
    pageError.value = readableError(error)
  } finally {
    if (requestId === readRequestId) {
      initialLoading.value = false
      refreshing.value = false
    }
  }
}

async function runWrite(
  label: string,
  request: () => Promise<DemoScenarioAggregate>,
  onSuccess?: () => void,
) {
  if (writePending.value) return
  writePending.value = true
  writeAction.value = label
  actionError.value = ''
  actionBlockingReasons.value = []
  let refreshAfterError = false
  try {
    const next = await request()
    if (!componentActive) return
    applyScenario(next)
    onSuccess?.()
    ElMessage.success(`${label}成功`)
  } catch (error) {
    if (isAbortError(error) || !componentActive) return
    if (error instanceof ApiClientError) {
      actionBlockingReasons.value = error.blockingReasons ?? []
      if (error.code === 'INVALID_DEMO_SCENARIO_TRANSITION') {
        actionError.value = `当前步骤不允许该操作：${error.message}`
        refreshAfterError = true
      } else if (error.code === 'DEMO_REQUEST_ID_CONFLICT') {
        actionError.value = `请求ID冲突：${error.message}。不会自动更换ID。`
      } else if (error.code === 'DEMO_INVALID_REBUILD_REASON') {
        actionError.value = `前端实现错误：${error.message}`
      } else {
        actionError.value = readableError(error)
      }
    } else {
      actionError.value = readableError(error)
    }
  } finally {
    writePending.value = false
    writeAction.value = ''
  }
  if (refreshAfterError && componentActive) await loadScenario({ preserveActionError: true })
}

async function initializeScenario() {
  await runWrite('初始化演示场景', () => resetDemoScenario(), () => {
    cancelRequestId.value = null
    rebuildRequestId.value = null
  })
}

async function confirmReset() {
  try {
    await ElMessageBox.confirm(
      '重置会清除当前演示进度、撤单请求、账户快照和生成结果，并恢复到V1篮子执行中。',
      '确认重置演示场景',
      { type: 'warning', confirmButtonText: '确认重置', cancelButtonText: '保留当前进度' },
    )
  } catch {
    return
  }
  await runWrite('重置演示场景', () => resetDemoScenario(), () => {
    cancelRequestId.value = null
    rebuildRequestId.value = null
  })
}

async function confirmStopAndCancel() {
  try {
    await ElMessageBox.confirm(
      '将停止继续发送旧篮子委托，并推进固定Demo撤单流程；已成交部分不会回滚。这不是真实交易操作。',
      '停止并撤销当前篮子（演示）',
      { type: 'warning', confirmButtonText: '确认演示撤单', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  cancelRequestId.value ??= createRequestId('REQ-CANCEL-')
  await runWrite('提交停止撤单', () => stopAndCancelDemoBasket(cancelRequestId.value!))
}

async function confirmRebuild() {
  try {
    await ElMessageBox.confirm(
      '将使用SIG-DEMO-V2、当前账户快照和当前配置快照重新计算完整篮子；不处理旧篮子剩余部分，并返回固定Demo生成结果。',
      '使用最新数据重新生成',
      { type: 'warning', confirmButtonText: '确认重新生成', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  rebuildRequestId.value ??= createRequestId('REQ-REBUILD-')
  await runWrite('重新生成篮子', () => rebuildDemoBasket(rebuildRequestId.value!, 'NEW_SIGNAL'))
}

function booleanText(value: boolean): string {
  return value ? '是' : '否'
}

onMounted(() => loadScenario())
onBeforeUnmount(() => {
  componentActive = false
  readRequestId += 1
  readAbortController?.abort()
})
</script>

<template>
  <main class="console-page demo-scenario-page">
    <header class="page-header demo-page-header">
      <div>
        <p class="eyebrow">DETERMINISTIC DEMO · NO REAL TRADING</p>
        <h1>取消后重建流程演示</h1>
        <p class="page-subtitle">部分成交后停止旧篮子、完成撤单、刷新账户并按最新信号重新生成</p>
      </div>
      <div class="demo-header-actions">
        <el-button v-if="!writePending" tag="a" href="/">返回交易指令监控台</el-button>
        <el-button v-else disabled>写请求处理中</el-button>
      </div>
    </header>

    <div class="demo-banner-grid">
      <el-alert title="确定性Demo" description="所有步骤和结果均为固定演示编排。" type="warning" :closable="false" show-icon />
      <el-alert title="不连接真实交易系统" description="页面不会调用真实柜台、账户或PM接口。" type="info" :closable="false" show-icon />
      <el-alert title="非真实篮子算法" description="固定生成结果不代表公司真实篮子生成算法。" type="info" :closable="false" show-icon />
    </div>

    <el-alert
      v-if="pageError"
      class="page-error"
      :title="pageError"
      type="error"
      show-icon
      @close="pageError = ''"
    >
      <template #default><el-button link type="danger" :disabled="writePending" @click="loadScenario()">重试读取</el-button></template>
    </el-alert>
    <el-alert v-if="actionError" class="page-error" :title="actionError" type="error" show-icon closable @close="actionError = ''" />

    <section v-if="initialLoading" class="demo-panel demo-loading-panel">
      <el-skeleton :rows="7" animated />
    </section>

    <section v-else-if="environmentUnavailable" class="demo-panel demo-state-panel">
      <el-result icon="warning" title="当前环境未启用重建流程Demo" sub-title="该环境没有注册确定性场景控制接口。">
        <template #extra><el-button tag="a" href="/">返回交易指令监控台</el-button></template>
      </el-result>
    </section>

    <section v-else-if="uninitialized" class="demo-panel demo-state-panel">
      <el-result icon="info" title="场景尚未初始化" sub-title="初始化后将恢复到V1篮子执行中的固定起点。">
        <template #extra>
          <el-button type="primary" :loading="writePending" @click="initializeScenario">初始化演示场景</el-button>
        </template>
      </el-result>
    </section>

    <template v-else-if="scenario">
      <section class="demo-panel demo-scenario-toolbar">
        <div class="demo-toolbar-title">
          <div>
            <p class="demo-section-kicker">SCENARIO WORKSPACE</p>
            <h2>部分成交后按最新信号重新生成</h2>
          </div>
          <el-tag :type="demoStepMeta[scenario.scenario_step].tone" size="large">
            {{ demoStepMeta[scenario.scenario_step].label }}
          </el-tag>
        </div>
        <div class="demo-toolbar-meta">
          <div><span>场景ID</span><code :title="scenario.scenario_id">{{ scenario.scenario_id }}</code></div>
          <div><span>业务时间</span><strong>{{ formatBusinessDateTime(scenario.scenario_time) }}</strong></div>
          <div><span>场景版本</span><strong>V{{ scenario.scenario_version }}</strong></div>
        </div>
        <div class="demo-toolbar-actions">
          <el-button :loading="refreshing" :disabled="busy" @click="loadScenario()">刷新当前状态</el-button>
          <el-button type="danger" plain :disabled="busy" @click="confirmReset">重置场景</el-button>
          <span v-if="writePending" class="demo-writing-hint">{{ writeAction }}请求已发送，请等待服务端结果；页面不会主动撤销该请求。</span>
        </div>
      </section>

      <section class="demo-panel demo-step-panel">
        <div class="demo-panel-heading"><div><p class="demo-section-kicker">MANUAL FLOW</p><h2>场景步骤</h2></div></div>
        <ol class="demo-steps">
          <li
            v-for="(step, index) in demoScenarioSteps"
            :key="step.value"
            :class="{ completed: index < currentStepIndex, current: index === currentStepIndex }"
          >
            <span>{{ index + 1 }}</span><strong>{{ step.label }}</strong>
          </li>
        </ol>
      </section>

      <div class="demo-two-column-grid">
        <section class="demo-panel">
          <div class="demo-panel-heading"><div><p class="demo-section-kicker">CURRENT BASKET</p><h2>当前篮子摘要</h2></div></div>
          <el-descriptions :column="2" border class="demo-descriptions">
            <el-descriptions-item label="篮子ID"><code>{{ scenario.current_basket.basket_id }}</code></el-descriptions-item>
            <el-descriptions-item label="使用信号"><code>{{ scenario.current_basket.used_signal_id }}</code></el-descriptions-item>
            <el-descriptions-item label="触发方式">{{ demoTriggerTypeLabel[scenario.current_basket.trigger_type] }}</el-descriptions-item>
            <el-descriptions-item label="Attempt ID"><code>{{ scenario.current_basket.generation_attempt_id }}</code></el-descriptions-item>
            <el-descriptions-item label="生成时间">{{ formatBusinessDateTime(scenario.current_basket.generated_at) }}</el-descriptions-item>
            <el-descriptions-item label="开始执行">{{ formatBusinessDateTime(scenario.current_basket.execution_started_at) }}</el-descriptions-item>
            <el-descriptions-item label="篮子状态"><el-tag :type="demoBasketStatusMeta[scenario.current_basket.status].tone">{{ demoBasketStatusMeta[scenario.current_basket.status].label }}</el-tag></el-descriptions-item>
            <el-descriptions-item label="已有成交">{{ booleanText(scenario.current_basket.has_fills) }}</el-descriptions-item>
            <el-descriptions-item label="停止继续提交">{{ booleanText(scenario.current_basket.submission_stopped) }}</el-descriptions-item>
          </el-descriptions>
        </section>

        <section class="demo-panel">
          <div class="demo-panel-heading"><div><p class="demo-section-kicker">ORDER GUARD</p><h2>停止与撤单状态</h2></div></div>
          <div class="demo-metric-grid">
            <div><span>停止提交</span><strong>{{ booleanText(scenario.order_guard.submission_stopped) }}</strong></div>
            <div><span>活动委托</span><strong>{{ scenario.order_guard.reported_count }}</strong></div>
            <div><span>待撤委托</span><strong>{{ scenario.order_guard.pending_cancel_count }}</strong></div>
            <div><span>已撤委托</span><strong>{{ scenario.order_guard.canceled_count }}</strong></div>
            <div><span>撤单失败</span><strong>{{ scenario.order_guard.cancel_failed_count }}</strong></div>
          </div>
          <div class="demo-action-row">
            <el-button v-if="scenario.scenario_step === 'V1_BASKET_EXECUTING'" type="primary" :disabled="busy" @click="runWrite('发布V2信号', () => publishDemoV2())">发布V2（演示）</el-button>
            <el-button v-else-if="scenario.scenario_step === 'V2_AVAILABLE'" type="warning" :disabled="busy" @click="confirmStopAndCancel">停止并撤销当前篮子（演示）</el-button>
            <el-button v-else-if="scenario.scenario_step === 'CANCELLATION_REQUESTED'" type="primary" :disabled="busy" @click="runWrite('推进撤单', () => advanceDemoCancellation())">推进撤单（演示）</el-button>
            <el-button v-else-if="scenario.scenario_step === 'CANCELLATION_PARTIAL'" type="primary" :disabled="busy" @click="runWrite('继续推进撤单', () => advanceDemoCancellation())">继续推进撤单（演示）</el-button>
          </div>
          <p v-if="cancelRequestId" class="demo-request-id">本轮撤单 request_id：<code>{{ cancelRequestId }}</code></p>
        </section>
      </div>

      <DemoSignalComparison
        :scenario-step="scenario.scenario_step"
        :latest-available-signal="scenario.latest_available_signal"
        :current-basket="scenario.current_basket"
      />

      <div class="demo-two-column-grid demo-snapshot-grid">
        <section class="demo-panel">
          <div class="demo-panel-heading"><div><p class="demo-section-kicker">ACCOUNT SNAPSHOT</p><h2>撤单后账户快照</h2></div></div>
          <template v-if="scenario.account_snapshot">
            <el-descriptions :column="2" border class="demo-descriptions">
              <el-descriptions-item label="快照ID"><code>{{ scenario.account_snapshot.snapshot_id }}</code></el-descriptions-item>
              <el-descriptions-item label="总资产">{{ formatMoney(scenario.account_snapshot.total_assets) }}</el-descriptions-item>
              <el-descriptions-item label="可用资金">{{ formatMoney(scenario.account_snapshot.available_cash) }}</el-descriptions-item>
              <el-descriptions-item label="持仓更新时间">{{ formatBusinessDateTime(scenario.account_snapshot.position_updated_at) }}</el-descriptions-item>
              <el-descriptions-item label="资金更新时间">{{ formatBusinessDateTime(scenario.account_snapshot.cash_updated_at) }}</el-descriptions-item>
              <el-descriptions-item label="包含冻结持仓">{{ booleanText(scenario.account_snapshot.contains_frozen_positions) }}</el-descriptions-item>
              <el-descriptions-item label="包含冻结资金">{{ booleanText(scenario.account_snapshot.contains_frozen_cash) }}</el-descriptions-item>
            </el-descriptions>
            <el-alert class="demo-inline-alert" title="当前Demo快照不包含冻结资金和冻结持仓。" type="info" :closable="false" show-icon />
            <div class="demo-table-scroll">
              <el-table :data="scenario.account_snapshot.positions" class="demo-data-table" size="small">
                <el-table-column prop="symbol" label="标的" min-width="120" />
                <el-table-column prop="quantity" label="持仓数量" min-width="105" />
                <el-table-column prop="sellable_quantity" label="可卖数量" min-width="105" />
                <el-table-column prop="price" label="价格" min-width="90" />
                <el-table-column label="市值" min-width="130"><template #default="{ row }">{{ formatMoney(row.market_value) }}</template></el-table-column>
              </el-table>
            </div>
          </template>
          <template v-else>
            <el-empty description="尚未刷新撤单完成后的账户数据" :image-size="64" />
            <div class="demo-action-row">
              <el-button v-if="scenario.scenario_step === 'CANCELLATION_COMPLETED'" type="primary" :disabled="busy" @click="runWrite('刷新账户快照', () => refreshDemoAccount())">刷新账户快照（演示）</el-button>
            </div>
          </template>
        </section>

        <section class="demo-panel">
          <div class="demo-panel-heading"><div><p class="demo-section-kicker">CONFIG SNAPSHOT</p><h2>只读配置快照</h2></div><el-tag type="info">不可编辑</el-tag></div>
          <el-descriptions :column="2" border class="demo-descriptions">
            <el-descriptions-item label="配置ID"><code>{{ scenario.config_snapshot.config_id }}</code></el-descriptions-item>
            <el-descriptions-item label="产品ID"><code>{{ scenario.config_snapshot.product_id }}</code></el-descriptions-item>
            <el-descriptions-item label="账户ID"><code>{{ scenario.config_snapshot.account_id }}</code></el-descriptions-item>
            <el-descriptions-item label="Alpha">{{ scenario.config_snapshot.alpha }}</el-descriptions-item>
            <el-descriptions-item label="子策略">{{ scenario.config_snapshot.sub_strategy }}</el-descriptions-item>
            <el-descriptions-item label="启用">{{ booleanText(scenario.config_snapshot.enabled) }}</el-descriptions-item>
            <el-descriptions-item label="信号类型">{{ scenario.config_snapshot.signal_type }}</el-descriptions-item>
            <el-descriptions-item label="基准">{{ scenario.config_snapshot.bmk }}</el-descriptions-item>
            <el-descriptions-item label="系数">{{ scenario.config_snapshot.coefficient }}</el-descriptions-item>
            <el-descriptions-item label="禁止标的">{{ scenario.config_snapshot.forbidden_symbols.join('、') || '无' }}</el-descriptions-item>
            <el-descriptions-item label="交易时段">{{ scenario.config_snapshot.trade_start_time }}–{{ scenario.config_snapshot.trade_end_time }}</el-descriptions-item>
            <el-descriptions-item label="更新时间">{{ formatBusinessDateTime(scenario.config_snapshot.updated_at) }}</el-descriptions-item>
            <el-descriptions-item label="配置有效">{{ booleanText(scenario.config_snapshot.valid) }}</el-descriptions-item>
          </el-descriptions>
        </section>
      </div>

      <section class="demo-panel demo-readiness-panel">
        <div class="demo-panel-heading">
          <div><p class="demo-section-kicker">SERVER-SIDE GATE</p><h2>重新生成门禁</h2></div>
          <el-tag :type="scenario.rebuild_readiness.allowed ? 'success' : 'warning'" size="large">
            {{ scenario.rebuild_readiness.allowed ? '允许重新生成' : '当前不可重新生成' }}
          </el-tag>
        </div>
        <div v-if="scenario.rebuild_readiness.blocking_reasons.length" class="demo-blocking-list">
          <div v-for="reason in scenario.rebuild_readiness.blocking_reasons" :key="reason.code">
            <strong>{{ reason.message }}</strong><code>{{ reason.code }}</code>
          </div>
        </div>
        <div v-if="actionBlockingReasons.length" class="demo-blocking-list demo-request-blocking-list">
          <div v-for="reason in actionBlockingReasons" :key="reason.code">
            <strong>{{ reason.message }}</strong><code>{{ reason.code }}</code>
          </div>
        </div>
        <div class="demo-action-row">
          <el-button type="primary" :disabled="busy || !scenario.rebuild_readiness.allowed" @click="confirmRebuild">
            使用最新数据重新生成
          </el-button>
        </div>
        <p v-if="rebuildRequestId" class="demo-request-id">本轮重建 request_id：<code>{{ rebuildRequestId }}</code></p>
        <p class="demo-footnote">按钮状态和阻塞原因完全来自后端聚合，前端不复制门禁算法。</p>
      </section>

      <DemoGenerationResult :generation="scenario.generation" />
      <DemoBehaviorTimeline :logs="scenario.behavior_logs" />
    </template>
  </main>
</template>
