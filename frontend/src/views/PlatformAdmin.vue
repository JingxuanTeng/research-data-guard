<script setup>
import { ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import System from './System.vue'
import Audit from './Audit.vue'
import Dashboard from './Dashboard.vue'

const VALID_TABS = new Set(['system', 'audit', 'dashboard'])
const route = useRoute()
const router = useRouter()
const activeTab = ref('system')

watch(
  () => route.query.tab,
  (t) => {
    const val = String(t || 'system')
    activeTab.value = VALID_TABS.has(val) ? val : 'system'
  },
  { immediate: true },
)

function onTabChange(name) {
  const val = String(name)
  const q = { ...route.query }
  if (val === 'system') delete q.tab
  else q.tab = val
  router.replace({ query: q })
}
</script>

<template>
  <div class="pa-wrap">
    <div class="page-card pa-head">
      <h2>平台管理</h2>
      <p>统一收纳系统信息、操作审计日志与跨项目全局治理概览，保持日常数据检查界面清爽。</p>
    </div>

    <div class="page-card pa-tabs">
      <el-tabs v-model="activeTab" @tab-change="onTabChange">
        <el-tab-pane label="系统管理" name="system" lazy>
          <System />
        </el-tab-pane>
        <el-tab-pane label="审计日志" name="audit" lazy>
          <Audit />
        </el-tab-pane>
        <el-tab-pane label="全局概览" name="dashboard" lazy>
          <Dashboard />
        </el-tab-pane>
      </el-tabs>
    </div>
  </div>
</template>

<style scoped>
.pa-head {
  margin-bottom: 16px;
}
.pa-tabs {
  padding-top: 10px;
}
</style>
