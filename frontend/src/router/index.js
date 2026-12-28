import { createRouter, createWebHistory, createMemoryHistory } from 'vue-router'

/**
 * 路由表：12 项主导航 + 全部旧路由保留（别名/子入口，不做 404）。
 *
 * 主导航：
 *   工作台 /dashboard · 项目管理 /projects · 数据资产 /datasets · 质量治理 /quality ·
 *   版本管理 /versions · 实验管理 /experiments · 数据血缘 /lineage · AI智能助手 /ai ·
 *   系统管理 /system · 实验中心 /lab · 审计日志 /audit
 */
const routes = [
  { path: '/login', name: 'Login', component: () => import('../views/Login.vue') },
  { path: '/', redirect: '/dashboard' },

  // —— 工作台 ——
  { path: '/dashboard', name: 'Dashboard', component: () => import('../views/Dashboard.vue') },

  // —— 项目管理 ——
  { path: '/projects', name: 'Projects', component: () => import('../views/Projects.vue') },
  { path: '/projects/:id', name: 'ProjectDetail', component: () => import('../views/ProjectDetail.vue') },
  { path: '/projects/:id/permissions', name: 'PermissionMatrix', component: () => import('../views/PermissionMatrix.vue') },

  // —— 数据资产 ——
  { path: '/datasets', name: 'Datasets', component: () => import('../views/Datasets.vue') },
  { path: '/datasets/:id/import', name: 'Import', component: () => import('../views/Import.vue') },
  { path: '/datasets/:id/versions', name: 'VersionTimeline', component: () => import('../views/VersionTimeline.vue') },
  { path: '/datasets/:id/batches', name: 'BatchList', component: () => import('../views/BatchList.vue') },

  // —— 版本管理（新增总览页；旧版异常明细 / 发布页按 /versions/:id/* 保留） ——
  { path: '/versions', name: 'Versions', component: () => import('../views/Versions.vue') },

  // —— 质量治理（新增体检报告；旧版质检看板保留） ——
  { path: '/quality', name: 'QualityReport', component: () => import('../views/QualityReport.vue') },
  { path: '/versions/:id/issues', name: 'QualityBoard', component: () => import('../views/QualityBoard.vue') },
  { path: '/versions/:id/publish', name: 'Publish', component: () => import('../views/Publish.vue') },

  // —— 实验管理 ——
  { path: '/experiments', name: 'Experiments', component: () => import('../views/Experiments.vue') },
  { path: '/experiments/compare', name: 'ExperimentCompare', component: () => import('../views/ExperimentCompare.vue') },

  // —— 数据血缘 / AI / 系统管理 ——
  { path: '/reviews', name: 'Reviews', component: () => import('../views/Reviews.vue') },
  { path: '/lineage', name: 'Lineage', component: () => import('../views/Lineage.vue') },
  { path: '/ai', name: 'AiAnalysis', component: () => import('../views/AiAnalysis.vue') },
  { path: '/system', name: 'System', component: () => import('../views/System.vue') },

  // —— 平台 · 数据库实验中心（课程《踩分点》18 项知识点/实验的交互式演示） ——
  { path: '/lab', name: 'Lab', component: () => import('../views/Lab.vue') },

  // —— 旧路由保留：审计日志 ——
  { path: '/audit', name: 'Audit', component: () => import('../views/Audit.vue') },

  // 兜底：未匹配路由回到工作台，避免演示断链
  { path: '/:pathMatch(.*)*', redirect: '/dashboard' },
]

const router = createRouter({
  // 浏览器用 WebHistory；Node 自测脚本（vite ssrLoadModule，无 window）退回 memory history，
  // 仅用于校验 12 项导航路径均能解析到真实路由（不命中兜底 /:pathMatch(.*)*）。
  history: typeof window === 'undefined' ? createMemoryHistory() : createWebHistory(),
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
