<script setup lang="ts">
import { computed } from 'vue'
import type { DashboardSummary, InstructionStatus } from '../types/trade'

const props = defineProps<{ summary: DashboardSummary | null; loading: boolean }>()

const cards: Array<{ label: string; status?: InstructionStatus; signal?: true; tone: string }> = [
  { label: '今日信号', signal: true, tone: 'blue' },
  { label: '待确认', status: 'PENDING_CONFIRM', tone: 'amber' },
  { label: '已确认', status: 'CONFIRMED', tone: 'indigo' },
  { label: '执行中', status: 'EXECUTING', tone: 'cyan' },
  { label: '异常', status: 'ERROR', tone: 'red' },
  { label: '已完成', status: 'COMPLETED', tone: 'green' },
  { label: '已取消', status: 'CANCELED', tone: 'gray' },
  { label: '部分执行后取消', status: 'PARTIALLY_CANCELED', tone: 'orange' },
]

const values = computed(() =>
  cards.map((card) => ({
    ...card,
    value: card.signal
      ? props.summary?.today_signal_count ?? 0
      : props.summary?.instruction_counts[card.status!] ?? 0,
  })),
)
</script>

<template>
  <section class="summary-grid" aria-label="今日统计">
    <div v-for="card in values" :key="card.label" class="summary-card" :class="`tone-${card.tone}`">
      <span class="summary-label">{{ card.label }}</span>
      <el-skeleton v-if="loading && !summary" :rows="1" animated />
      <strong v-else class="summary-value">{{ card.value }}</strong>
    </div>
  </section>
</template>

