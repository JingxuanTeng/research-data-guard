<template>
  <div class="login-container">
    <div class="login-card">
      <h2 class="login-title">研数盾</h2>
      <p class="login-subtitle">科研数据治理平台</p>
      <el-form :model="form" @submit.prevent="handleLogin" class="login-form">
        <el-form-item>
          <el-input v-model="form.username" placeholder="用户名" prefix-icon="User" size="large" />
        </el-form-item>
        <el-form-item>
          <el-input v-model="form.password" type="password" placeholder="密码" prefix-icon="Lock" size="large" show-password />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" native-type="submit" :loading="loading" size="large" style="width:100%">
            登录
          </el-button>
        </el-form-item>
      </el-form>
      <el-alert v-if="errorMsg" :title="errorMsg" type="error" show-icon :closable="false" />
      <div class="login-hint">
        <p>演示账号与密码</p>
        <p>admin / admin　·　alice / alice123　·　bob / bob123</p>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { useUserStore } from '../stores/user'

const router = useRouter()
const userStore = useUserStore()
const loading = ref(false)
const errorMsg = ref('')
const form = ref({ username: 'admin', password: 'admin' })

const handleLogin = async () => {
  if (loading.value) return
  loading.value = true
  errorMsg.value = ''
  try {
    const res = await userStore.login(form.value.username, form.value.password)
    if (res.code === 0) {
      router.push('/projects')
    } else {
      errorMsg.value = res.message || '登录失败'
    }
  } catch (e) {
    errorMsg.value = e.response?.data?.detail || e.response?.data?.message || '无法连接登录服务，请检查后端是否启动'
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.login-container {
  min-height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
}
.login-card {
  background: white;
  padding: 40px;
  border-radius: 12px;
  box-shadow: 0 8px 32px rgba(0,0,0,0.15);
  width: 400px;
}
.login-title { font-size: 28px; text-align: center; color: #333; margin-bottom: 4px; }
.login-subtitle { text-align: center; color: #999; margin-bottom: 32px; }
.login-form { margin-bottom: 16px; }
.login-hint { margin-top: 16px; font-size: 12px; color: #606777; line-height: 1.8; text-align: center; }
</style>
