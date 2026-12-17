<template>
  <!-- ElConfigProvider 不产生额外 DOM，仅向下 provide 语言包；按需注册后需显式指定中文，
       否则 el-table / el-empty 等内置文案会回退为英文（No Data） -->
  <el-config-provider :locale="zhCn">
    <div v-if="isLoginRoute" class="login-shell">
      <router-view />
    </div>
    <el-container v-else class="app-container">
      <el-aside v-if="userStore.userInfo" width="232px" class="app-aside">
        <div class="brand-head" @click="$router.push('/dashboard')">
          <div class="brand-mark" aria-hidden="true">
            <svg width="24" height="24" viewBox="0 0 24 24" fill="none">
              <path
                d="M12 2.5L4.5 5.8V11.6C4.5 16.4 7.7 20.6 12 21.8C16.3 20.6 19.5 16.4 19.5 11.6V5.8L12 2.5Z"
                stroke="#5EEAD4"
                stroke-width="1.8"
                fill="rgba(20, 184, 166, 0.16)"
              />
              <path
                d="M8.8 12.1L11 14.3L15.4 9.7"
                stroke="#F8FAFC"
                stroke-width="1.9"
                stroke-linecap="round"
                stroke-linejoin="round"
              />
            </svg>
          </div>
          <div class="brand-text">
            <h1 class="brand-title">研数盾</h1>
            <span class="brand-sub">科研数据治理平台</span>
          </div>
        </div>

        <div class="aside-scroll">
          <el-menu :default-active="activeMenu" router class="rdg-menu">
            <el-menu-item index="/dashboard">
              <el-icon><Odometer /></el-icon>
              <span>工作台</span>
            </el-menu-item>
            <el-menu-item index="/projects">
              <el-icon><Folder /></el-icon>
              <span>项目管理</span>
            </el-menu-item>
            <el-menu-item index="/datasets">
              <el-icon><Files /></el-icon>
              <span>数据资产</span>
            </el-menu-item>
            <el-menu-item index="/quality">
              <el-icon><TrendCharts /></el-icon>
              <span>质量治理</span>
            </el-menu-item>
            <el-menu-item index="/versions">
              <el-icon><Tickets /></el-icon>
              <span>版本管理</span>
            </el-menu-item>
            <el-menu-item index="/experiments">
              <el-icon><DataAnalysis /></el-icon>
              <span>实验管理</span>
            </el-menu-item>
            <el-menu-item index="/lineage">
              <el-icon><Share /></el-icon>
              <span>数据血缘</span>
            </el-menu-item>
            <el-menu-item index="/ai">
              <el-icon><ChatDotRound /></el-icon>
              <span>AI智能助手</span>
            </el-menu-item>
            <el-menu-item index="/system">
              <el-icon><Setting /></el-icon>
              <span>系统管理</span>
            </el-menu-item>
          </el-menu>
        </div>

        <div class="aside-foot">
          <span class="aside-dot" aria-hidden="true"></span>
          <span>快照不可变 · 只读隔离运行中</span>
        </div>
      </el-aside>

      <el-container class="app-body">
        <el-header class="app-header" height="58px">
          <div class="header-left">
            <span class="page-crumb-title">{{ currentSection.title }}</span>
            <span class="page-crumb-desc">{{ currentSection.desc }}</span>
          </div>
          <div class="header-right">
            <button
              type="button"
              class="theme-switch"
              :title="currentTheme === 'dark' ? '切换为浅色观测台' : '切换为深色指挥舱'"
              @click="toggleTheme"
            >
              <el-icon>
                <Sunny v-if="currentTheme === 'dark'" />
                <Moon v-else />
              </el-icon>
              <span>{{ currentTheme === 'dark' ? '浅色模式' : '深色模式' }}</span>
            </button>

            <el-dropdown v-if="userStore.userInfo" @command="handleCommand">
              <span class="user-chip">
                <span class="user-avatar">{{ userInitial }}</span>
                <span class="user-meta">
                  <span class="user-name">{{ userStore.userInfo.display_name }}</span>
                  <span class="user-role">{{ userStore.userInfo.role === 'admin' ? '系统管理员' : '团队成员' }}</span>
                </span>
                <el-icon class="user-caret"><ArrowDown /></el-icon>
              </span>
              <template #dropdown>
                <el-dropdown-menu>
                  <el-dropdown-item command="logout">退出登录</el-dropdown-item>
                </el-dropdown-menu>
              </template>
            </el-dropdown>
            <el-button v-else type="primary" @click="$router.push('/login')">登录</el-button>
          </div>
        </el-header>

        <el-main class="app-main">
          <div class="app-main-inner">
            <router-view />
          </div>
        </el-main>
      </el-container>
    </el-container>
  </el-config-provider>
</template>

<script setup>
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useUserStore } from './stores/user'
import { currentTheme, toggleTheme } from './utils/theme'

const userStore = useUserStore()
const router = useRouter()
const route = useRoute()

const isLoginRoute = computed(() => route.name === 'Login' || route.path === '/login')

const userInitial = computed(() => {
  const name = userStore.userInfo?.display_name || userStore.userInfo?.username || 'U'
  return String(name).trim().slice(0, 1).toUpperCase()
})

/**
 * 侧边栏高亮项：把子路由（项目详情/权限矩阵、数据集导入/版本/批次、
 * 版本异常明细/发布页、实验对比、审计日志）归并到所属主导航。
 * 9 项主导航的 index 均对应 router 中的真实路由（/versions 为版本管理总览页）。
 */
const activeMenu = computed(() => {
  const p = route.path
  if (p.startsWith('/projects')) return '/projects'
  if (p.startsWith('/datasets')) return '/datasets'
  if (p.startsWith('/quality')) return '/quality'
  if (p.startsWith('/versions')) return '/versions'
  if (p.startsWith('/experiments')) return '/experiments'
  if (p.startsWith('/lineage')) return '/lineage'
  if (p.startsWith('/ai')) return '/ai'
  if (p.startsWith('/system') || p.startsWith('/audit')) return '/system'
  if (p.startsWith('/dashboard')) return '/dashboard'
  return p
})

const SECTION_MAP = {
  '/dashboard': { title: '数据工作台', desc: '质量总分趋势、异常排名与最近质检动态' },
  '/projects': { title: '项目管理', desc: '科研项目概览、成员协作与权限矩阵' },
  '/datasets': { title: '数据资产', desc: '字段字典、八类质检规则、批次导入与快照' },
  '/quality': { title: '质量治理', desc: '版本体检评分、规则命中雷达与异常处置' },
  '/versions': { title: '版本管理', desc: '不可变数据快照演进、修复派生与发布门禁' },
  '/experiments': { title: '实验管理', desc: '模型训练版本绑定、指标记录与效果对比' },
  '/lineage': { title: '数据血缘', desc: '版本演进树、样本级溯源与下游实验影响分析' },
  '/ai': { title: 'AI 智能助手', desc: '受限只读 Text-to-SQL 查数与版本质量诊断' },
  '/system': { title: '系统管理', desc: '用户权限体系、量化实验记录与操作审计' },
}

const currentSection = computed(() => SECTION_MAP[activeMenu.value] || { title: '研数盾', desc: '科研数据治理平台' })

const handleCommand = (cmd) => {
  if (cmd === 'logout') {
    userStore.logout()
    router.push('/login')
  }
}
</script>

<style scoped>
.login-shell {
  min-height: 100vh;
  height: 100vh;
  overflow: auto;
}

.app-container {
  height: 100vh;
  background: var(--rdg-canvas);
}

.app-aside {
  background: linear-gradient(180deg, var(--rdg-rail-bg) 0%, var(--rdg-rail-bg-end) 100%);
  border-right: 1px solid var(--rdg-rail-border);
  display: flex;
  flex-direction: column;
  user-select: none;
}

.brand-head {
  display: flex;
  align-items: center;
  gap: 11px;
  padding: 18px 18px 16px;
  border-bottom: 1px solid var(--rdg-rail-border);
  cursor: pointer;
}

.brand-mark {
  width: 38px;
  height: 38px;
  border-radius: 10px;
  background: rgba(20, 184, 166, 0.14);
  border: 1px solid rgba(94, 234, 212, 0.28);
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.brand-text {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.brand-title {
  margin: 0;
  font-size: 18px;
  font-weight: 700;
  letter-spacing: 0.02em;
  color: #f8fafc;
  line-height: 1.2;
}

.brand-sub {
  font-size: 11px;
  color: var(--rdg-rail-muted);
  margin-top: 2px;
  white-space: nowrap;
}

.aside-scroll {
  flex: 1;
  overflow-y: auto;
  padding: 12px 10px;
}

.rdg-menu {
  background: transparent;
  border-right: none;
}

.rdg-menu :deep(.el-menu-item) {
  height: 42px;
  line-height: 42px;
  margin-bottom: 4px;
  border-radius: 8px;
  color: var(--rdg-rail-text);
  font-size: 14px;
  font-weight: 500;
  border: 1px solid transparent;
  transition: background-color 0.16s ease, color 0.16s ease, border-color 0.16s ease;
}

.rdg-menu :deep(.el-menu-item:hover) {
  background: var(--rdg-rail-hover);
  color: #f8fafc;
}

.rdg-menu :deep(.el-menu-item.is-active) {
  background: var(--rdg-rail-active-bg);
  border-color: var(--rdg-rail-active-border);
  color: var(--rdg-rail-active-text);
  font-weight: 600;
}

.rdg-menu :deep(.el-menu-item .el-icon) {
  font-size: 16px;
  margin-right: 10px;
}

.aside-foot {
  padding: 12px 16px;
  border-top: 1px solid var(--rdg-rail-border);
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 11px;
  color: var(--rdg-rail-muted);
}

.aside-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #2dd4bf;
  box-shadow: 0 0 0 3px rgba(45, 212, 191, 0.18);
  flex-shrink: 0;
}

.app-body {
  min-width: 0;
  background: var(--rdg-canvas);
}

.app-header {
  background: var(--rdg-topbar-bg);
  border-bottom: 1px solid var(--rdg-topbar-border);
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 24px;
  gap: 16px;
}

.header-left {
  display: flex;
  align-items: baseline;
  gap: 12px;
  min-width: 0;
}

.page-crumb-title {
  font-size: 16px;
  font-weight: 650;
  color: var(--rdg-text);
  white-space: nowrap;
}

.page-crumb-desc {
  font-size: 12.5px;
  color: var(--rdg-text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.header-right {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-shrink: 0;
}

.theme-switch {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 6px 12px;
  border-radius: 999px;
  border: 1px solid var(--rdg-border);
  background: var(--rdg-surface-muted);
  color: var(--rdg-text-secondary);
  font-size: 12.5px;
  font-weight: 500;
  cursor: pointer;
  transition: background-color 0.16s ease, border-color 0.16s ease, color 0.16s ease;
}

.theme-switch:hover {
  border-color: var(--rdg-primary);
  color: var(--rdg-primary);
  background: var(--rdg-primary-soft);
}

.user-chip {
  display: inline-flex;
  align-items: center;
  gap: 9px;
  padding: 4px 10px 4px 5px;
  border-radius: 999px;
  border: 1px solid var(--rdg-border);
  background: var(--rdg-surface-muted);
  cursor: pointer;
  transition: border-color 0.16s ease, background-color 0.16s ease;
}

.user-chip:hover {
  border-color: var(--rdg-primary);
}

.user-avatar {
  width: 28px;
  height: 28px;
  border-radius: 50%;
  background: var(--rdg-primary);
  color: #ffffff;
  font-size: 12px;
  font-weight: 700;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

.user-meta {
  display: flex;
  flex-direction: column;
  line-height: 1.15;
}

.user-name {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--rdg-text);
}

.user-role {
  font-size: 10.5px;
  color: var(--rdg-text-muted);
}

.user-caret {
  color: var(--rdg-text-muted);
  font-size: 12px;
}

.app-main {
  background: var(--rdg-canvas);
  padding: 20px 24px;
  overflow-y: auto;
}

.app-main-inner {
  max-width: 1480px;
  margin: 0 auto;
}

@media (max-width: 960px) {
  .page-crumb-desc {
    display: none;
  }
}
</style>
