<script setup lang="ts">
import { reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { login } from '../api/auth'
import { readableError } from '../api/client'
import { saveSession } from '../stores/session'

const route = useRoute()
const router = useRouter()

const form = reactive({ username: '', password: '' })
const submitting = ref(false)
const error = ref('')

async function submit(): Promise<void> {
  const username = form.username.trim()
  if (!username || !form.password) {
    error.value = '请输入用户名和密码'
    return
  }
  submitting.value = true
  error.value = ''
  try {
    const result = await login(username, form.password)
    saveSession(result.access_token, { username: result.username, role: result.role })
    const redirect = typeof route.query.redirect === 'string' ? route.query.redirect : '/'
    await router.replace(redirect)
  } catch (err) {
    error.value = readableError(err)
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <div class="login-page">
    <el-card class="login-card">
      <template #header>
        <div class="login-title">交易指令监控与操作台</div>
      </template>
      <el-form label-position="top" @submit.prevent="submit">
        <el-form-item label="用户名">
          <el-input
            v-model="form.username"
            placeholder="demo_pm / demo_trader"
            autocomplete="username"
            data-test="username"
          />
        </el-form-item>
        <el-form-item label="密码">
          <el-input
            v-model="form.password"
            type="password"
            placeholder="请输入密码"
            autocomplete="current-password"
            show-password
            data-test="password"
            @keyup.enter="submit"
          />
        </el-form-item>
        <el-alert
          v-if="error"
          :title="error"
          type="error"
          :closable="false"
          class="login-error"
          data-test="login-error"
        />
        <el-button
          type="primary"
          native-type="submit"
          :loading="submitting"
          class="login-submit"
          data-test="login-submit"
        >
          登 录
        </el-button>
      </el-form>
      <div class="login-hint">
        演示账号：PM 角色 demo_pm / demo-pm-pass；交易员角色 demo_trader / demo-trader-pass
      </div>
    </el-card>
  </div>
</template>

<style scoped>
.login-page {
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  background: linear-gradient(135deg, #0f172a 0%, #1e3a5f 100%);
}
.login-card {
  width: 380px;
}
.login-title {
  font-size: 18px;
  font-weight: 600;
  text-align: center;
}
.login-submit {
  width: 100%;
  margin-top: 8px;
}
.login-hint {
  margin-top: 16px;
  font-size: 12px;
  color: #909399;
  line-height: 1.6;
}
</style>
