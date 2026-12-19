<template>
  <div class="login-container">
    <section class="scene">
      <div class="brand">
        <img src="/mark.svg" alt="" width="42" /><span>研数盾<small>科研数据治理平台</small></span>
      </div>
    </section>
    <div class="login-card">
      <h1>欢迎回来</h1>
      <p class="login-subtitle">登录研数盾，继续你的科研工作。</p>
      <el-form :model="form" @submit.prevent="handleLogin" class="login-form" label-position="top">
        <el-form-item label="用户名">
          <el-input
            autocomplete="username"
            v-model="form.username"
            placeholder="用户名"
            prefix-icon="User"
            size="large"
          />
        </el-form-item>
        <el-form-item label="密码">
          <el-input
            autocomplete="current-password"
            v-model="form.password"
            type="password"
            placeholder="密码"
            prefix-icon="Lock"
            size="large"
            show-password
          />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" native-type="submit" :loading="loading" size="large" style="width: 100%">
            登录
          </el-button>
        </el-form-item>
      </el-form>
      <el-alert v-if="errorMsg" :title="errorMsg" type="error" show-icon :closable="false" />
      <div class="login-hint">
        <p>选择演示账号，自动填入用户名与密码</p>
        <div class="demo-roles">
          <button
            v-for="[name, username, password] in demos"
            :key="username"
            @click="chooseDemo(username, password)"
            :aria-pressed="form.username === username"
          >
            {{ name }}<small>{{ username }}</small>
          </button>
        </div>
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
const demos = [
  ['管理员', 'admin', 'admin'],
  ['编辑', 'alice', 'alice123'],
  ['审核员', 'bob', 'bob123'],
]
const form = ref({ username: 'admin', password: 'admin' })

function chooseDemo(username, password) {
  form.value = { username, password }
  errorMsg.value = ''
}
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
    errorMsg.value =
      e.response?.data?.detail || e.response?.data?.message || '无法连接登录服务，请检查后端是否启动'
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.login-container {
  min-height: 100dvh;
  background: linear-gradient(#ffffffaa, #ffffff77),
    url('../styles/mist.svg') right bottom / cover no-repeat, #e7f5ee;
  display: grid;
  grid-template-columns: 1.15fr 1fr;
  padding: 20px;
}
.scene {
  background:
    linear-gradient(180deg, #e9f8ef, #d6f1e9 24%, transparent 65%),
    url('../styles/valley.webp') 80% bottom / auto 68% no-repeat,
    #b3e7dc;
  border-radius: 24px;
  padding: 38px;
}
.brand {
  padding: 0;
}
.login-card {
  align-self: center;
  justify-self: center;
  width: min(76%, 390px);
  padding: 55px 0;
  animation: enter 0.5s;
}
.login-card h1 {
  font-size: 32px;
  letter-spacing: -0.04em;
}
.login-subtitle {
  color: var(--muted);
  margin: 6px 0 34px;
  font-size: 15px;
}
.login-form :deep(.el-input__wrapper),
.login-form .el-button {
  min-height: 48px;
  border-radius: 10px;
}
.login-form .el-button {
  margin-top: 8px;
}
.login-hint {
  margin-top: 30px;
  border-top: 1px solid var(--line);
  padding-top: 22px;
  color: var(--muted);
  font-size: 13px;
}
.demo-roles {
  display: flex;
  gap: 10px;
  margin-top: 14px;
}
.demo-roles button {
  flex: 1;
  padding: 10px;
  border-radius: 10px;
  border: 1px solid var(--line);
  font-weight: 600;
  color: var(--ink);
}
.demo-roles small {
  display: block;
  opacity: 0.8;
  font-size: 12px;
  font-weight: 400;
}
.demo-roles button:hover,
.demo-roles button[aria-pressed='true'] {
  background: #edf9f5;
  border-color: #a9dccd;
  color: var(--green);
}
@media (max-width: 780px) {
  .login-container {
    grid-template-columns: 1fr;
    padding: 12px;
    grid-template-rows: 160px 1fr;
  }
  .scene {
    padding: 22px;
    background: url('../styles/valley.webp') 72% bottom/auto 100%;
  }
  .login-card {
    width: min(92%, 410px);
    padding: 26px 0;
  }
}
</style>
