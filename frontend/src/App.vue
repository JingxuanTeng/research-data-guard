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
          <el-menu :default-active="$route.path" router>
            <el-menu-item index="/projects">
              <el-icon><Folder /></el-icon>
              <span>项目总览</span>
            </el-menu-item>
            <el-menu-item index="/datasets">
              <el-icon><Files /></el-icon>
              <span>数据集</span>
            </el-menu-item>
            <el-menu-item index="/experiments">
              <el-icon><DataAnalysis /></el-icon>
              <span>实验管理</span>
            </el-menu-item>
            <el-menu-item index="/experiments/compare">
              <el-icon><TrendCharts /></el-icon>
              <span>实验对比</span>
            </el-menu-item>
            <el-menu-item index="/lineage">
              <el-icon><Share /></el-icon>
              <span>血缘追踪</span>
            </el-menu-item>
            <el-menu-item index="/dashboard">
              <el-icon><Odometer /></el-icon>
              <span>数据看板</span>
            </el-menu-item>
            <el-menu-item index="/audit">
              <el-icon><Document /></el-icon>
              <span>审计日志</span>
            </el-menu-item>
            <el-menu-item index="/ai">
              <el-icon><ChatDotRound /></el-icon>
              <span>AI 智能分析</span>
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
import { useUserStore } from './stores/user'
import { useRouter } from 'vue-router'

const userStore = useUserStore()
const router = useRouter()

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
