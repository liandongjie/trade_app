<script setup lang="ts">
import type { InstructionVersion } from '../types/trade'
import { instructionStatusMeta } from '../utils/status'

defineProps<{
  versions: InstructionVersion[]
  currentInstructionId: string
  loading: boolean
}>()

const emit = defineEmits<{ select: [instructionId: string] }>()
</script>

<template>
  <div v-if="versions.length" class="version-chain">
    <button
      v-for="version in versions"
      :key="version.instruction_id"
      type="button"
      class="version-node"
      :class="{ current: version.instruction_id === currentInstructionId }"
      :disabled="loading || version.instruction_id === currentInstructionId"
      @click="emit('select', version.instruction_id)"
    >
      <span class="version-number">V{{ version.version }}</span>
      <strong>{{ instructionStatusMeta[version.status].label }}</strong>
      <small>{{ version.instruction_id }}</small>
      <span class="version-links">
        前序：{{ version.rebuild_from_id || '—' }}<br />
        后续：{{ version.replaced_by_id || '—' }}
      </span>
    </button>
  </div>
  <el-empty v-else description="暂无版本记录" :image-size="70" />
</template>

