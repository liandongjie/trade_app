<script setup lang="ts">
import type { InstructionEvent } from '../types/trade'
import { eventDetailText, formatBusinessDateTime } from '../utils/format'
import { eventTypeLabel, instructionStatusMeta } from '../utils/status'

defineProps<{ events: InstructionEvent[] }>()
</script>

<template>
  <el-timeline v-if="events.length" class="event-timeline">
    <el-timeline-item
      v-for="event in events"
      :key="event.id"
      :timestamp="formatBusinessDateTime(event.created_at)"
      placement="top"
    >
      <div class="event-card">
        <div class="event-heading">
          <strong>{{ eventTypeLabel[event.event_type] }}</strong>
          <span>操作人：{{ event.actor }}</span>
        </div>
        <div class="event-transition">
          <span>{{ event.from_status ? instructionStatusMeta[event.from_status].label : '无' }}</span>
          <span aria-hidden="true">→</span>
          <span>{{ instructionStatusMeta[event.to_status].label }}</span>
        </div>
        <p>{{ eventDetailText(event.detail) }}</p>
      </div>
    </el-timeline-item>
  </el-timeline>
  <el-empty v-else description="暂无事件记录" :image-size="70" />
</template>

