<script setup lang="ts">
import InstructionConsole from './views/InstructionConsole.vue'
import DemoRebuildScenario from './views/DemoRebuildScenario.vue'

const currentPath = window.location.pathname.replace(/\/+$/, '') || '/'
const isDemoRebuildScenario = currentPath === '/demo/rebuild-scenario'
</script>

<template>
  <DemoRebuildScenario v-if="isDemoRebuildScenario" />
  <InstructionConsole v-else />
</template>

