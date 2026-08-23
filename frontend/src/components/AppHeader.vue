<script setup lang="ts">
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { logout } from '../api/auth'
import { readableError } from '../api/client'
import { clearSession, user } from '../stores/session'

const router = useRouter()

const roleLabel = user.value?.role === 'PM' ? '基金经理' : '交易员'

async function handleLogout(): Promise<void> {
  try {
    await logout()
  } catch (error) {
    if (error instanceof Error && error.message.includes('401')) {
      // token 已失效也视为登出成功
    } else {
      ElMessage.warning(`登出提示：${readableError(error)}`)
    }
  }
  clearSession()
  await router.replace({ name: 'login' })
}

function goTo(path: string): void {
  void router.push(path)
}
</script>

<template>
  <header class="app-header">
    <div class="header-left">
      <span class="app-title">交易指令监控与操作台</span>
      <el-menu mode="horizontal" :default-active="$route.path" :ellipsis="false" class="header-menu">
        <el-menu-item index="/" @click="goTo('/')">指令控制台</el-menu-item>
        <el-menu-item index="/configs" v-if="user?.role === 'PM'" @click="goTo('/configs')">
          账户策略配置
        </el-menu-item>
        <el-menu-item index="/demo/rebuild-scenario" @click="goTo('/demo/rebuild-scenario')">
          演示场景
        </el-menu-item>
      </el-menu>
    </div>
    <div class="header-right">
      <span class="user-info">{{ user?.username }}（{{ roleLabel }}）</span>
      <el-button link type="primary" @click="handleLogout">退出登录</el-button>
    </div>
  </header>
</template>

<style scoped>
.app-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 16px;
  border-bottom: 1px solid #e4e7ed;
  background: #fff;
}
.header-left {
  display: flex;
  align-items: center;
  gap: 16px;
}
.app-title {
  font-size: 16px;
  font-weight: 600;
  white-space: nowrap;
}
.header-menu {
  border-bottom: none;
}
.header-right {
  display: flex;
  align-items: center;
  gap: 12px;
}
.user-info {
  font-size: 13px;
  color: #606266;
}
</style>
