import { createRouter, createWebHistory, createMemoryHistory } from 'vue-router'

/**
 * 路由表：5 项主导航（以项目→数据为核心）+ 全部旧路由完整保留（不做 404）。
 *
 * 主导航：
 *   项目与数据 /projects（数据集工作区 /datasets/:id）
 *   实验复核 /reviews
 *   AI 助手 /ai
 *   实验中心 /lab
 *   平台管理 /platform（收纳系统管理 / 审计日志 / 全局概览）
 */
const routes = [
  { path: '/login', name: 'Login', component: () => import('../views/Login.vue') },
  { path: '/', redirect: '/projects' },

  // —— 项目与数据（核心主线） ——
  { path: '/projects', name: 'Projects', component: () => import('../views/Projects.vue') },
  { path: '/projects/:id', name: 'ProjectDetail', component: () => import('../views/ProjectDetail.vue') },
  { path: '/projects/:id/permissions', name: 'PermissionMatrix', component: () => import('../views/PermissionMatrix.vue') },
  { path: '/datasets/:id', name: 'DatasetWorkspace', component: () => import('../views/DatasetWorkspace.vue') },

  // —— AI / 实验中心 / 平台管理 ——
  { path: '/ai', name: 'AiAnalysis', component: () => import('../views/AiAnalysis.vue') },
  { path: '/lab', name: 'Lab', component: () => import('../views/Lab.vue') },
  { path: '/platform', name: 'PlatformAdmin', component: () => import('../views/PlatformAdmin.vue') },

  // —— 全部旧路由保留兼容 ——
  { path: '/dashboard', name: 'Dashboard', component: () => import('../views/Dashboard.vue') },
  { path: '/datasets', name: 'Datasets', component: () => import('../views/Datasets.vue') },
  { path: '/datasets/:id/import', name: 'Import', component: () => import('../views/Import.vue') },
  { path: '/datasets/:id/versions', name: 'VersionTimeline', component: () => import('../views/VersionTimeline.vue') },
  { path: '/datasets/:id/batches', name: 'BatchList', component: () => import('../views/BatchList.vue') },
  { path: '/versions', name: 'Versions', component: () => import('../views/Versions.vue') },
  { path: '/quality', name: 'QualityReport', component: () => import('../views/QualityReport.vue') },
  { path: '/versions/:id/issues', name: 'QualityBoard', component: () => import('../views/QualityBoard.vue') },
  { path: '/versions/:id/publish', name: 'Publish', component: () => import('../views/Publish.vue') },
  { path: '/experiments', name: 'Experiments', component: () => import('../views/Experiments.vue') },
  { path: '/experiments/compare', name: 'ExperimentCompare', component: () => import('../views/ExperimentCompare.vue') },

  { path: '/reviews', name: 'Reviews', component: () => import('../views/Reviews.vue') },
  { path: '/lineage', name: 'Lineage', component: () => import('../views/Lineage.vue') },
  { path: '/system', name: 'System', component: () => import('../views/System.vue') },
  { path: '/audit', name: 'Audit', component: () => import('../views/Audit.vue') },

  // 兜底：未匹配路由回到项目首页，避免演示断链
  { path: '/:pathMatch(.*)*', redirect: '/projects' },
]

const router = createRouter({
  // 浏览器用 WebHistory；Node 自测脚本（vite ssrLoadModule，无 window）退回 memory history
  history: typeof window === 'undefined' ? createMemoryHistory() : createWebHistory(import.meta.env.BASE_URL),
  routes,
})

router.beforeEach((to, from, next) => {
  const token = localStorage.getItem('token')
  if (!token && to.name !== 'Login') {
    next({ name: 'Login' })
  } else {
    next()
  }
})

export default router
