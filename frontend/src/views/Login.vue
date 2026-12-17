<template>
  <div class="login-page">
    <section class="login-brand">
      <div class="brand-badge">
        <svg width="26" height="26" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <path
            d="M12 2.5L4.5 5.8V11.6C4.5 16.4 7.7 20.6 12 21.8C16.3 20.6 19.5 16.4 19.5 11.6V5.8L12 2.5Z"
            stroke="#5EEAD4"
            stroke-width="1.8"
            fill="rgba(20, 184, 166, 0.18)"
          />
          <path
            d="M8.8 12.1L11 14.3L15.4 9.7"
            stroke="#F8FAFC"
            stroke-width="1.9"
            stroke-linecap="round"
            stroke-linejoin="round"
          />
        </svg>
        <span>研数盾 · Research Data Guard</span>
      </div>

      <h1 class="hero-heading">面向科研团队的数据质量治理与实验溯源工作台</h1>
      <p class="hero-lead">
        把 CSV 预检、八类质检规则、不可变版本快照、样本级血缘影响分析与只读 AI 问数统一收口到数据库层，让每一次模型实验结果可验证、可回溯。
      </p>

      <div class="feature-grid">
        <div class="feature-item">
          <div class="feature-num">19 表 · 23 触发器</div>
          <div class="feature-desc">已发布快照与审计记录由 MySQL 引擎层强约束防篡改</div>
        </div>
        <div class="feature-item">
          <div class="feature-num">8 类质检规则</div>
          <div class="feature-desc">存储过程集合式质检与版本健康评分，异常透明闭环</div>
        </div>
        <div class="feature-item">
          <div class="feature-num">递归血缘 · 只读 AI</div>
          <div class="feature-desc">快速定位异常样本影响面，脱敏只读账号安全问数</div>
        </div>
      </div>
    </section>

    <section class="login-panel">
      <div class="login-card">
        <h2 class="login-title">账号登录</h2>
        <p class="login-subtitle">进入科研数据治理工作台</p>

        <el-form :model="form" @submit.prevent="handleLogin" class="login-form">
          <el-form-item>
            <el-input v-model="form.username" placeholder="用户名" size="large" />
          </el-form-item>
          <el-form-item>
            <el-input v-model="form.password" type="password" placeholder="密码" size="large" show-password />
          </el-form-item>
          <el-form-item>
            <el-button type="primary" native-type="submit" :loading="loading" size="large" style="width:100%">
              登录工作台
            </el-button>
          </el-form-item>
        </el-form>

        <el-alert v-if="errorMsg" :title="errorMsg" type="error" show-icon :closable="false" />

        <div class="demo-accounts">
          <div class="demo-title">快捷切换演示账号</div>
          <div class="demo-chips">
            <button
              v-for="acc in demoAccounts"
              :key="acc.username"
              type="button"
              class="demo-chip"
              :class="{ active: form.username === acc.username }"
              @click="fillDemo(acc)"
            >
              <strong>{{ acc.username }}</strong>
              <span>{{ acc.roleLabel }}</span>
            </button>
          </div>
          <p class="demo-note">admin / admin　·　alice / alice123　·　bob / bob123</p>
        </div>
      </div>
    </section>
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

const demoAccounts = [
  { username: 'admin', password: 'admin', roleLabel: '系统管理员' },
  { username: 'alice', password: 'alice123', roleLabel: '项目编辑' },
  { username: 'bob', password: 'bob123', roleLabel: '审核复核' },
]

const fillDemo = (acc) => {
  form.value.username = acc.username
  form.value.password = acc.password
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
    errorMsg.value = e.response?.data?.detail || e.response?.data?.message || '无法连接登录服务，请检查后端是否启动'
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.login-page {
  min-height: 100vh;
  display: grid;
  grid-template-columns: 1.15fr 0.85fr;
  background: #0b1220;
}

.login-brand {
  position: relative;
  padding: 56px 64px;
  display: flex;
  flex-direction: column;
  justify-content: center;
  color: #f8fafc;
  background:
    radial-gradient(circle at 18% 20%, rgba(20, 184, 166, 0.22), transparent 46%),
    radial-gradient(circle at 82% 78%, rgba(37, 99, 235, 0.2), transparent 50%),
    linear-gradient(145deg, #09101f 0%, #0f1d33 55%, #0e2d3b 100%);
  border-right: 1px solid rgba(148, 163, 184, 0.14);
}

.brand-badge {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  align-self: flex-start;
  padding: 8px 14px;
  border-radius: 999px;
  background: rgba(15, 23, 42, 0.65);
  border: 1px solid rgba(94, 234, 212, 0.3);
  color: #e2e8f0;
  font-size: 13.5px;
  font-weight: 600;
  margin-bottom: 28px;
}

.hero-heading {
  font-size: 32px;
  line-height: 1.3;
  font-weight: 700;
  letter-spacing: -0.02em;
  max-width: 560px;
  margin: 0 0 16px;
  color: #f8fafc;
}

.hero-lead {
  font-size: 15px;
  line-height: 1.75;
  color: #b7cede;
  max-width: 540px;
  margin: 0 0 36px;
}

.feature-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 14px;
  max-width: 640px;
}

.feature-item {
  padding: 16px;
  border-radius: 10px;
  background: rgba(15, 23, 42, 0.62);
  border: 1px solid rgba(148, 163, 184, 0.2);
}

.feature-num {
  font-size: 14px;
  font-weight: 700;
  color: #5eead4;
  margin-bottom: 6px;
  font-variant-numeric: tabular-nums;
}

.feature-desc {
  font-size: 12.5px;
  line-height: 1.6;
  color: #cbd5e1;
}

.login-panel {
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 40px 28px;
  background: var(--rdg-canvas);
}

.login-card {
  width: 100%;
  max-width: 410px;
  background: var(--rdg-surface);
  border: 1px solid var(--rdg-border);
  border-radius: 14px;
  padding: 36px 34px 30px;
  box-shadow: var(--rdg-shadow-md);
}

.login-title {
  font-size: 24px;
  font-weight: 700;
  color: var(--rdg-text);
  margin: 0 0 6px;
}

.login-subtitle {
  font-size: 13.5px;
  color: var(--rdg-text-muted);
  margin: 0 0 26px;
}

.login-form {
  margin-bottom: 14px;
}

.demo-accounts {
  margin-top: 22px;
  padding-top: 18px;
  border-top: 1px solid var(--rdg-border-light);
}

.demo-title {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--rdg-text-secondary);
  margin-bottom: 10px;
}

.demo-chips {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 8px;
}

.demo-chip {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 2px;
  padding: 8px 6px;
  border-radius: 8px;
  border: 1px solid var(--rdg-border);
  background: var(--rdg-surface-muted);
  color: var(--rdg-text);
  cursor: pointer;
  transition: border-color 0.16s ease, background-color 0.16s ease;
}

.demo-chip strong {
  font-size: 13px;
  font-family: var(--rdg-font-mono);
}

.demo-chip span {
  font-size: 11px;
  color: var(--rdg-text-muted);
}

.demo-chip:hover,
.demo-chip.active {
  border-color: var(--rdg-primary);
  background: var(--rdg-primary-soft);
}

.demo-chip.active strong {
  color: var(--rdg-primary);
}

.demo-note {
  margin: 10px 0 0;
  font-size: 11.5px;
  color: var(--rdg-text-muted);
  text-align: center;
  font-family: var(--rdg-font-mono);
}

@media (max-width: 960px) {
  .login-page {
    grid-template-columns: 1fr;
  }
  .login-brand {
    padding: 36px 28px;
  }
  .feature-grid {
    grid-template-columns: 1fr;
  }
}
</style>
