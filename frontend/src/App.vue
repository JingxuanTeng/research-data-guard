<script setup>
import { computed, ref, watch, onMounted, onUnmounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import { useUserStore } from './stores/user'
import { groups, pages, activePage } from './router/navigation'
import api from './api'
import Glyph from './components/Glyph.vue'
import OnboardingTour from './components/OnboardingTour.vue'
import './styles/shell.css'
import { currentTheme, toggleTheme } from './utils/theme'

const route = useRoute()
const router = useRouter()
const account = useUserStore()
const active = computed(() => activePage(route.path))
const details = {
  ProjectDetail: '成员与项目详情',
  PermissionMatrix: '权限矩阵',
  DatasetWorkspace: '数据工作区',
  Datasets: '数据集列表',
  Import: '数据导入',
  VersionTimeline: '版本时间线',
  BatchList: '批次追踪',
  QualityReport: '质量体检报告',
  QualityBoard: '质检看板',
  Versions: '版本管理',
  Publish: '修复与发布',
  Experiments: '实验管理',
  ExperimentCompare: '实验对比',
  Lineage: '数据血缘',
  Dashboard: '全局概览',
  System: '系统管理',
  Audit: '审计日志',
  Lab: '数据库实验中心',
}
const rail = ref(localStorage.getItem('rdg:rail') === '1')
const opened = ref(false)
const search = ref(false)
const tourOpen = ref(false)
const layoutKey = ref(0)
const input = ref()
const term = ref('')
const projects = ref([])
let autoTourTimer = null

function tourStorageKey(uid) {
  return `rdg:onboarding:v1:${uid || 'guest'}`
}
function markTourDone() {
  const uid = account.userInfo?.user_id
  if (uid) localStorage.setItem(tourStorageKey(uid), '1')
}
function startTour() {
  search.value = opened.value = false
  tourOpen.value = true
}
function maybeAutoStartTour() {
  if (autoTourTimer) {
    clearTimeout(autoTourTimer)
    autoTourTimer = null
  }
  const uid = account.userInfo?.user_id
  if (!uid || route.name === 'Login' || tourOpen.value || search.value) return
  if (localStorage.getItem(tourStorageKey(uid)) === '1') return
  autoTourTimer = setTimeout(() => {
    if (account.userInfo?.user_id === uid && route.name !== 'Login' && !search.value) {
      tourOpen.value = true
    }
  }, 450)
}
const matches = computed(() =>
  [...pages, ...projects.value].filter((p) =>
    p.title.toLowerCase().includes(term.value.trim().toLowerCase()),
  ),
)
function toggle() {
  if (mobile.matches) opened.value = !opened.value
  else {
    rail.value = !rail.value
    localStorage.setItem('rdg:rail', rail.value ? '1' : '0')
  }
}
async function find() {
  term.value = ''
  projects.value = []
  search.value = true
  try {
    const [pRes, dRes] = await Promise.all([
      api.get('/projects'),
      api.get('/datasets').catch(() => ({ data: { data: [] } })),
    ])
    const pItems = (pRes.data.data || []).map((p) => ({
      title: p.name,
      path: '/projects/' + p.project_id,
      id: 'projects',
      group: '科研项目',
    }))
    const dItems = (dRes.data.data || []).map((d) => ({
      title: d.name,
      path: '/datasets/' + d.dataset_id,
      id: 'datasets',
      group: '数据集 · 直接体检',
    }))
    projects.value = [...dItems, ...pItems]
  } catch {
    /* 页面导航仍可使用 */
  }
}
function openGuide() {
  startTour()
}
function logout() {
  account.logout()
  visit('/login')
}
function visit(path) {
  search.value = opened.value = false
  if (path) router.push(path)
}
function key(e) {
  if (e.key === 'Escape') opened.value = false
  if (
    (e.metaKey || e.ctrlKey) &&
    e.key.toLowerCase() === 'k' &&
    active.value &&
    !tourOpen.value &&
    !document.querySelector('.el-overlay:not([style*="display: none"])')
  ) {
    e.preventDefault()
    find()
  }
}
watch(
  () => route.fullPath,
  () => {
    opened.value = false
    document.title = (details[route.name] || active.value?.title || '科研数据治理平台') + ' · 研数盾'
    window.scrollTo(0, 0)
    maybeAutoStartTour()
  },
  { immediate: true },
)
watch(
  () => account.userInfo?.user_id,
  (uid) => {
    if (uid) {
      maybeAutoStartTour()
    } else {
      tourOpen.value = false
    }
  },
  { immediate: true },
)
watch(rail, () => {
  layoutKey.value += 1
  window.dispatchEvent(new Event('resize'))
}, { flush: 'post' })
const mobile = matchMedia('(max-width: 840px)')
const narrow = ref(mobile.matches)
function resetDrawer() {
  narrow.value = mobile.matches
  opened.value = false
}
mobile.addEventListener('change', resetDrawer)
onMounted(() => {
  window.addEventListener('keydown', key)
})
onUnmounted(() => {
  if (autoTourTimer) clearTimeout(autoTourTimer)
  window.removeEventListener('keydown', key)
  mobile.removeEventListener('change', resetDrawer)
})
</script>

<template>
  <el-config-provider :locale="zhCn">
    <router-view v-if="route.name === 'Login'" />
    <div v-else class="workspace" :data-page="active?.id" :class="{ rail, opened }">
      <a href="#content" class="skip">跳到主要内容</a>
      <button v-if="opened" class="shade" aria-label="关闭菜单" @click="opened = false"></button>
      <aside class="sidebar" id="side">
        <router-link to="/projects" class="brand">
          <img src="/mark.svg" alt="" width="39" />
          <span>研数盾<small>科研数据治理平台</small></span>
        </router-link>
        <nav aria-label="主导航">
          <section v-for="[label, links] in groups" :key="label">
            <h2>{{ label }}</h2>
            <router-link
              v-for="[id, name] in links"
              :key="id"
              :to="'/' + id"
              class="nav-link"
              :class="{ current: active?.id === id }"
              :data-tour="'nav-' + id"
              :aria-label="name"
              :data-tip="name"
              @click="opened = false"
            >
              <Glyph :name="id" /><span>{{ name }}</span>
            </router-link>
          </section>
        </nav>
        <button
          class="nav-link guide"
          data-tip="使用指南"
          aria-label="使用指南"
          @click="openGuide"
        >
          <Glyph name="help" /><span>使用指南</span>
        </button>
        <button type="button" @click="toggleTheme">
          {{ currentTheme === 'dark' ? '浅色模式' : '深色模式' }}
        </button>
      </aside>
      <div class="surface" :inert="opened">
        <header class="bar">
          <button
            class="tool resize"
            aria-label="切换导航栏"
            aria-controls="side"
            :aria-expanded="narrow ? opened : !rail"
            @click="toggle"
          >
            <Glyph name="panel" />
          </button>
          <div class="trail">
            <span>{{ active?.group }}</span
            ><Glyph name="next" :size="14" />
            <router-link v-if="active" :to="active.path">{{ active.title }}</router-link>
            <template v-if="details[route.name]"
              ><Glyph name="next" :size="14" /><b>{{ details[route.name] }}</b></template
            >
          </div>
          <button class="lookup" data-tour="topbar-search" aria-label="搜索数据集或项目" @click="find">
            <Glyph name="search" :size="17" /><span>搜索数据集或项目</span><kbd>Ctrl K</kbd>
          </button>
          <button
            class="tool"
            title="开始新手引导"
            aria-label="开始新手引导"
            @click="openGuide"
          >
            <Glyph name="help" :size="20" />
          </button>
          <router-link class="tool" to="/audit" title="最近操作记录" aria-label="最近操作记录"
            ><Glyph name="audit" :size="21"
          /></router-link>
          <el-dropdown
            trigger="click"
            @command="logout"
          >
            <button class="profile">
              <svg width="34" height="34" viewBox="0 0 40 40" aria-hidden="true">
                <rect width="40" height="40" fill="#b3e1d1" />
                <path fill="#155a54" d="M2 43Q3 28 19 28T38 43" />
                <path fill="#ffcb9d" d="M15 23V31Q21 36 25 30L24 24Q30 23 29 12L12 13 11 19Q9 23 15 23" />
                <path
                  fill="#203942"
                  d="M15 26Q11 25 10 19 7 10 12 10Q14 4 23 6Q32 7 30 15Q25 16 20 12L17 18 15 20Q11 17 12 21L15 23Z"
                />
                <path fill="none" stroke="#203942" d="M18 18h5v3h-5zm8 0h4v3h-4zm-3 1h3" />
              </svg>
              <span>{{ account.userInfo?.display_name }}</span
              ><Glyph name="down" :size="14" />
            </button>
            <template #dropdown
              ><el-dropdown-menu
                ><el-dropdown-item command="logout">退出登录</el-dropdown-item></el-dropdown-menu
              ></template
            >
          </el-dropdown>
        </header>
        <main id="content" tabindex="-1"><router-view :key="route.path" /></main>
      </div>
      <el-dialog v-model="search" title="快速搜索" width="510" top="12vh" @opened="input?.focus()">
        <el-input
          v-model="term"
          ref="input"
          size="large"
          clearable
          placeholder="输入页面或项目名称"
          @keyup.enter="matches.length && visit(matches[0].path)"
        />
        <div class="options">
          <button v-for="p in matches" :key="p.path" @click="visit(p.path)">
            <Glyph :name="p.id" :size="18" />{{ p.title }}<small>{{ p.group }}</small>
          </button>
          <p v-if="!matches.length">没有匹配的页面或项目</p>
        </div>
      </el-dialog>
      <OnboardingTour
        v-model:tour-open="tourOpen"
        :user-info="account.userInfo"
        :layout-key="layoutKey"
        @complete-tour="markTourDone"
        @navigate="visit"
        @ensure-sidebar="(v) => (opened = v)"
      />
    </div>
  </el-config-provider>
</template>
