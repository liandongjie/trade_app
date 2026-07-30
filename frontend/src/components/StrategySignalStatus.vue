<script setup lang="ts">
import { computed } from 'vue'
import type { StrategySignalDisplayState } from '../types/trade'
import { formatBusinessDateTime } from '../utils/format'
import { signalStatusMeta } from '../utils/status'

const props = defineProps<{
  state: StrategySignalDisplayState
}>()

const showLatestAvailable = computed(
  () =>
    props.state.latestAvailableSignal !== null &&
    props.state.latestAvailableSignal.id !== props.state.latestSignal?.id,
)
</script>

<template>
  <section class="signal-status-summary" aria-label="策略信号状态" aria-live="polite">
    <div class="signal-status-heading">
      <strong>信号状态</strong>
      <span v-if="state.refreshing" class="signal-refreshing">正在刷新…</span>
    </div>

    <div v-if="state.initialLoading && !state.hasSuccessfulData" class="signal-status-loading">
      正在加载信号状态…
    </div>

    <template v-else>
      <el-alert
        v-if="state.error"
        class="signal-status-error"
        :title="state.error"
        type="error"
        :closable="false"
        show-icon
      />

      <div v-if="state.latestSignal" class="signal-record-panel">
        <div class="signal-record-title">
          <span>最近信号</span>
          <code :title="state.latestSignal.id">{{ state.latestSignal.id }}</code>
          <el-tag :type="signalStatusMeta[state.latestSignal.status].tone" effect="light" size="small">
            {{ signalStatusMeta[state.latestSignal.status].label }}
          </el-tag>
        </div>
        <dl class="signal-metadata-grid">
          <div>
            <dt>策略更新时间</dt>
            <dd>{{ formatBusinessDateTime(state.latestSignal.signal_time) }}</dd>
          </div>
          <div>
            <dt>状态更新时间</dt>
            <dd>{{ formatBusinessDateTime(state.latestSignal.updated_at) }}</dd>
          </div>
          <div v-if="state.latestSignal.status === 'AVAILABLE'">
            <dt>可用时间</dt>
            <dd>{{ formatBusinessDateTime(state.latestSignal.available_at) }}</dd>
          </div>
          <div v-if="state.latestSignal.status === 'FAILED'" class="signal-failure-reason">
            <dt>更新失败原因</dt>
            <dd :title="state.latestSignal.error_message || ''">
              {{ state.latestSignal.error_message || '—' }}
            </dd>
          </div>
        </dl>
      </div>
      <p v-else-if="state.latestSignalLoaded" class="signal-empty-text">暂无信号记录。</p>

      <div v-if="showLatestAvailable" class="latest-available-panel">
        <div class="signal-record-title">
          <span>当前最新可用信号</span>
          <code :title="state.latestAvailableSignal!.id">{{ state.latestAvailableSignal!.id }}</code>
          <el-tag type="success" effect="plain" size="small">可用</el-tag>
        </div>
        <dl class="signal-metadata-grid">
          <div>
            <dt>策略更新时间</dt>
            <dd>{{ formatBusinessDateTime(state.latestAvailableSignal!.signal_time) }}</dd>
          </div>
          <div>
            <dt>可用时间</dt>
            <dd>{{ formatBusinessDateTime(state.latestAvailableSignal!.available_at) }}</dd>
          </div>
        </dl>
      </div>
      <p
        v-else-if="
          state.latestSignal &&
          state.latestAvailableSignalLoaded &&
          !state.latestAvailableSignal
        "
        class="signal-empty-text"
      >
        当前暂无成功可用信号。
      </p>
    </template>
  </section>
</template>
