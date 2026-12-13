import { createRouter, createWebHistory } from 'vue-router'

const routes = [
  { path: '/login', name: 'Login', component: () => import('../views/Login.vue') },
  { path: '/', redirect: '/projects' },
  { path: '/projects', name: 'Projects', component: () => import('../views/Projects.vue') },
  { path: '/projects/:id', name: 'ProjectDetail', component: () => import('../views/ProjectDetail.vue') },
  { path: '/datasets', name: 'Datasets', component: () => import('../views/Datasets.vue') },
  { path: '/datasets/:id/import', name: 'Import', component: () => import('../views/Import.vue') },
  { path: '/versions/:id/issues', name: 'QualityBoard', component: () => import('../views/QualityBoard.vue') },
  { path: '/datasets/:id/versions', name: 'VersionTimeline', component: () => import('../views/VersionTimeline.vue') },
  { path: '/versions/:id/publish', name: 'Publish', component: () => import('../views/Publish.vue') },
  { path: '/experiments', name: 'Experiments', component: () => import('../views/Experiments.vue') },
  { path: '/experiments/compare', name: 'ExperimentCompare', component: () => import('../views/ExperimentCompare.vue') },
  { path: '/lineage', name: 'Lineage', component: () => import('../views/Lineage.vue') },
  { path: '/audit', name: 'Audit', component: () => import('../views/Audit.vue') },
  { path: '/dashboard', name: 'Dashboard', component: () => import('../views/Dashboard.vue') },
  { path: '/ai', name: 'AiAnalysis', component: () => import('../views/AiAnalysis.vue') },
]

const router = createRouter({
  history: createWebHistory(),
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
