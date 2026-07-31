<script setup lang="ts">
import type { DemoBehaviorLog } from '../types/demoScenario'
import { eventDetailText, formatBusinessDateTime } from '../utils/format'
import { demoBehaviorEventLabel } from '../utils/status'

defineProps<{ logs: DemoBehaviorLog[] }>()
</script>

<template>
  <section class="demo-panel demo-log-panel">
    <div class="demo-panel-heading">
      <div>
        <p class="demo-section-kicker">BEHAVIOR LOGS</p>
        <h2>场景行为日志</h2>
      </div>
      <span class="result-count">{{ logs.length }} 条</span>
    </div>
    <el-timeline class="demo-timeline">
      <el-timeline-item
        v-for="log in logs"
        :key="log.log_id"
        :timestamp="formatBusinessDateTime(log.occurred_at)"
        placement="top"
        type="primary"
      >
        <div class="demo-log-card">
          <div class="demo-log-heading">
            <strong>{{ demoBehaviorEventLabel[log.event_type] }}</strong>
            <el-tag type="success" size="small">{{ log.result }}</el-tag>
          </div>
          <p><code>{{ log.log_id }}</code></p>
          <p>操作人：{{ log.actor_type }} · <code>{{ log.actor_id }}</code></p>
          <p>详情：{{ eventDetailText(log.details) }}</p>
        </div>
      </el-timeline-item>
    </el-timeline>
  </section>
</template>
