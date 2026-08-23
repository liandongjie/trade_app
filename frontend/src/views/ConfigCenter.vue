<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  getAccountStrategyConfigEvents,
  getAccountStrategyConfigs,
  upsertAccountStrategyConfig,
} from '../api/trade'
import { readableError } from '../api/client'
import type { AccountStrategyConfig, AccountStrategyConfigEvent } from '../types/trade'

const configs = ref<AccountStrategyConfig[]>([])
const loading = ref(false)
const pageError = ref('')

const editVisible = ref(false)
const editTarget = ref<AccountStrategyConfig | null>(null)
const editText = ref('')
const editError = ref('')
const editSubmitting = ref(false)

const historyVisible = ref(false)
const historyEvents = ref<AccountStrategyConfigEvent[]>([])
const historyLoading = ref(false)
const historyTitle = ref('')

const rowToConfig = (row: unknown) => row as AccountStrategyConfig

function snapshotPreview(config: AccountStrategyConfig): string {
  const snapshot = config.config_snapshot
  const parts: string[] = []
  if (snapshot.cash_reserve_ratio !== undefined) {
    parts.push(`现金预留 ${snapshot.cash_reserve_ratio}`)
  }
  const banned = snapshot.banned_symbols
  if (Array.isArray(banned) && banned.length) parts.push(`禁买 ${banned.length} 只`)
  const constraints = snapshot.constraints
  if (constraints && typeof constraints === 'object' && Object.keys(constraints).length) {
    parts.push('含约束')
  }
  return parts.length ? parts.join('；') : '默认'
}

async function loadConfigs(): Promise<void> {
  loading.value = true
  pageError.value = ''
  try {
    configs.value = await getAccountStrategyConfigs()
  } catch (error) {
    pageError.value = readableError(error)
  } finally {
    loading.value = false
  }
}

function openEdit(config: AccountStrategyConfig): void {
  editTarget.value = config
  editText.value = JSON.stringify(config.config_snapshot ?? {}, null, 2)
  editError.value = ''
  editVisible.value = true
}

async function saveEdit(): Promise<void> {
  const target = editTarget.value
  if (!target || editSubmitting.value) return
  let snapshot: Record<string, unknown>
  try {
    snapshot = JSON.parse(editText.value) as Record<string, unknown>
    if (!snapshot || typeof snapshot !== 'object' || Array.isArray(snapshot)) {
      throw new Error('配置必须是 JSON 对象')
    }
  } catch (error) {
    editError.value = `JSON 格式错误：${error instanceof Error ? error.message : error}`
    return
  }
  editSubmitting.value = true
  editError.value = ''
  try {
    const updated = await upsertAccountStrategyConfig(
      target.account_id,
      target.strategy_id,
      snapshot,
    )
    editVisible.value = false
    ElMessage.success(`配置已更新为 v${updated.version}`)
    await loadConfigs()
  } catch (error) {
    editError.value = readableError(error)
  } finally {
    editSubmitting.value = false
  }
}

async function openHistory(config: AccountStrategyConfig): Promise<void> {
  historyVisible.value = true
  historyTitle.value = `${config.account_name} / ${config.strategy_name} 配置版本历史`
  historyEvents.value = []
  historyLoading.value = true
  try {
    historyEvents.value = await getAccountStrategyConfigEvents(config.id)
  } catch (error) {
    ElMessage.error(readableError(error))
  } finally {
    historyLoading.value = false
  }
}

onMounted(() => loadConfigs())
</script>

<template>
  <main class="config-page">
    <header class="page-header">
      <div>
        <p class="eyebrow">PRIVATE FUND · PM WORKSPACE</p>
        <h1>账户策略配置中心</h1>
        <p class="page-subtitle">
          基金经理维护「产品/账户 × 策略」的生成参数，最新配置进入下一次指令生成的快照
        </p>
      </div>
      <el-button type="primary" :loading="loading" @click="loadConfigs">刷新</el-button>
    </header>

    <el-alert
      v-if="pageError"
      :title="pageError"
      type="error"
      show-icon
      :closable="false"
      class="config-error"
    />

    <el-table v-loading="loading" :data="configs" border stripe>
      <el-table-column label="交易账户" min-width="180">
        <template #default="{ row }">
          <div>{{ row.account_name }}</div>
          <div class="sub">{{ row.account_id }} · {{ row.product_name || row.account_id }}</div>
        </template>
      </el-table-column>
      <el-table-column prop="strategy_name" label="策略" min-width="120" />
      <el-table-column label="版本" width="80" align="center">
        <template #default="{ row }">v{{ row.version }}</template>
      </el-table-column>
      <el-table-column label="生成参数" min-width="220">
        <template #default="{ row }">{{ snapshotPreview(rowToConfig(row)) }}</template>
      </el-table-column>
      <el-table-column prop="updated_by" label="更新人" width="110" />
      <el-table-column prop="updated_at" label="更新时间" min-width="160" />
      <el-table-column label="操作" width="150" fixed="right">
        <template #default="{ row }">
          <el-button link type="primary" @click="openEdit(rowToConfig(row))">编辑</el-button>
          <el-button link type="primary" @click="openHistory(rowToConfig(row))">历史</el-button>
        </template>
      </el-table-column>
    </el-table>

    <el-dialog v-model="editVisible" title="编辑账户策略配置" width="620px">
      <div class="dialog-tip">
        支持字段：cash_reserve_ratio（0~1）、constraints（对象）、banned_symbols（标的数组）。保存会生成新版本并记录审计事件。
      </div>
      <el-input
        v-model="editText"
        type="textarea"
        :rows="10"
        class="json-editor"
        spellcheck="false"
      />
      <el-alert v-if="editError" :title="editError" type="error" :closable="false" />
      <template #footer>
        <el-button @click="editVisible = false">取消</el-button>
        <el-button type="primary" :loading="editSubmitting" @click="saveEdit">保存新版本</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="historyVisible" :title="historyTitle" width="720px">
      <el-table v-loading="historyLoading" :data="historyEvents" border>
        <el-table-column prop="id" label="ID" width="70" />
        <el-table-column prop="action" label="动作" width="100" />
        <el-table-column prop="version" label="版本" width="80" align="center" />
        <el-table-column prop="actor" label="操作人" width="120" />
        <el-table-column label="变更明细" min-width="200">
          <template #default="{ row }">
            <code class="event-detail">{{ JSON.stringify(row.detail) }}</code>
          </template>
        </el-table-column>
        <el-table-column prop="created_at" label="时间" min-width="160" />
      </el-table>
    </el-dialog>
  </main>
</template>

<style scoped>
.config-page {
  padding: 16px 24px 32px;
}
.config-error {
  margin-bottom: 12px;
}
.sub {
  font-size: 12px;
  color: #909399;
}
.dialog-tip {
  margin-bottom: 12px;
  font-size: 13px;
  color: #606266;
}
.json-editor {
  font-family: 'JetBrains Mono', Consolas, monospace;
}
.event-detail {
  font-size: 12px;
  word-break: break-all;
}
</style>
