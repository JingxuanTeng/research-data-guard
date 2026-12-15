<template>
  <!-- ElConfigProvider 不产生额外 DOM，仅向下 provide 语言包；按需注册后需显式指定中文，
       否则 el-table / el-empty 等内置文案会回退为英文（No Data） -->
  <el-config-provider :locale="zhCn">
    <el-container class="app-container">
      <el-header class="app-header">
        <div class="header-left">
          <h1 class="app-title">研数盾</h1>
          <span class="app-subtitle">科研数据治理平台</span>
        </div>
        <div class="header-right">
          <el-dropdown v-if="userStore.userInfo" @command="handleCommand">
            <span class="user-info">
              {{ userStore.userInfo.display_name }}
              <el-icon><ArrowDown /></el-icon>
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
      <el-container>
        <el-aside width="220px" class="app-aside" v-if="userStore.userInfo">
          <el-menu :default-active="activeMenu" router>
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
        </el-aside>
        <el-main class="app-main">
          <router-view />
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

const userStore = useUserStore()
const router = useRouter()
const route = useRoute()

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

const handleCommand = (cmd) => {
  if (cmd === 'logout') {
    userStore.logout()
    router.push('/login')
  }
}
</script>

<style scoped>
.app-container { height: 100vh; }
.app-header {
  background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
  color: white;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 24px;
}
.app-title { font-size: 22px; margin: 0; }
.app-subtitle { margin-left: 12px; opacity: 0.8; font-size: 14px; }
.header-left { display: flex; align-items: center; }
.header-right .user-info { color: white; cursor: pointer; }
.app-aside { background: #fff; border-right: 1px solid #e8e8e8; }
.app-main { background: #f5f5f5; padding: 20px; }
</style>
