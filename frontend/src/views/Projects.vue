<script setup>
import { computed, onMounted, ref } from 'vue'
import api from '../api'
import { ElMessage } from '../plugins/services'
import Glyph from '../components/Glyph.vue'
import MetricArt from '../components/MetricArt.vue'
import { useUserStore } from '../stores/user'
import '../styles/projects.css'

const metrics = [
  ['projects', '科研项目', null],
  ['datasets', '数据集', 'dataset_count'],
  ['versions', '数据版本', 'version_count'],
  ['experiments', '实验记录', 'experiment_count'],
]
const projects = ref([])
const activity = ref([])
const error = ref('')
const loading = ref(true)
const showDialog = ref(false)
const creating = ref(false)
const form = ref({ name: '', description: '' })
const filter = ref('')
const list = ref(false)
const starKey = 'rdg:favorites:' + useUserStore().userInfo?.user_id
const favorites = ref(JSON.parse(localStorage.getItem(starKey) || '[]'))
function pin(id) {
  favorites.value = favorites.value.includes(id)
    ? favorites.value.filter((x) => x !== id)
    : [...favorites.value, id]
  localStorage.setItem(starKey, JSON.stringify(favorites.value))
}
const results = computed(() =>
  projects.value
    .filter((p) =>
      [p.name, p.description, p.project_id]
        .join(' ')
        .toLowerCase()
        .includes(filter.value.trim().toLowerCase()),
    )
    .sort(
      (a, b) =>
        Number(favorites.value.includes(b.project_id)) - Number(favorites.value.includes(a.project_id)) ||
        b.project_id - a.project_id,
    ),
)
function total(key) {
  if (error.value || loading.value) return '—'
  if (!key) return projects.value.length
  return projects.value.some((p) => p[key] == null)
    ? '—'
    : projects.value.reduce((sum, p) => sum + Number(p[key]), 0)
}
const stamp = (value) => (value ? String(value).replace('T', ' ').slice(0, 16) : '—')
async function fetchProjects() {
  loading.value = true
  error.value = ''
  try {
    const optional = (url) =>
      api
        .get(url)
        .then((res) => res.data.data)
        .catch(() => null)
    const [res, summary, wb, experiments, datasets] = await Promise.all([
      api.get('/projects'),
      optional('/stats/project-overview'),
      optional('/stats/workbench'),
      optional('/experiments'),
      optional('/datasets'),
    ])
    const byId = new Map(summary?.map((p) => [p.project_id, p]))
    projects.value = res.data.data.map((p) => ({ ...byId.get(p.project_id), ...p }))
    const ids = new Set(projects.value.map((p) => p.project_id))
    const visible = (rows) => (rows || []).filter((row) => ids.has(row.project_id))
    const dataIds = new Set(visible(datasets).map((d) => d.dataset_id))
    const versions = new Map(wb?.score_trend?.map((v) => [v.version_id, v]))
    activity.value = [
      ...(wb?.recent_runs || [])
        .filter((r) => dataIds.has(r.dataset_id))
        .map((r) => {
          const v = versions.get(r.version_id)
          return {
            at: r.run_at,
            type: 'quality',
            title: '完成质检 · ' + (v ? v.dataset_name + ' ' + v.version_no : '版本 #' + r.version_id),
            path: '/versions/' + r.version_id + '/issues',
          }
        }),
      ...visible(experiments).map((e) => ({
        at: e.created_at,
        type: 'experiments',
        title: '创建实验 · ' + e.name,
        path: '/experiments',
      })),
      ...visible(datasets).map((d) => ({
        at: d.created_at,
        type: 'datasets',
        title: '创建数据集 · ' + d.name,
        path: '/datasets',
      })),
      ...projects.value.map((p) => ({
        at: p.created_at,
        type: 'projects',
        title: '创建项目 · ' + p.name,
        path: '/projects/' + p.project_id,
      })),
    ]
      .filter((item) => item.at)
      .sort((a, b) => new Date(b.at) - new Date(a.at))
  } catch {
    error.value = '项目加载失败，请检查连接后重试'
  } finally {
    loading.value = false
  }
}
async function createProject() {
  if (!form.value.name.trim() || creating.value) return
  creating.value = true
  try {
    const res = await api.post('/projects', form.value)
    if (res.data.code !== 0) throw new Error(res.data.message)
    showDialog.value = false
    filter.value = ''
    form.value = { name: '', description: '' }
    ElMessage.success('项目创建成功')
    await fetchProjects()
  } catch (e) {
    ElMessage.error(e.apiMessage || '创建失败')
  } finally {
    creating.value = false
  }
}
onMounted(fetchProjects)
</script>

<template>
  <div class="projects-home">
    <section class="landscape">
      <h1>项目总览</h1>
      <p>管理科研项目，追踪数据版本与实验进展。</p>
      <button class="action" @click="showDialog = true"><Glyph name="plus" :size="18" />新建项目</button>
    </section>
    <div class="totals">
      <router-link
        v-for="[type, label, key] in metrics"
        :key="type"
        class="paper total"
        :class="'tone-' + type"
        :to="'/' + type"
        @click="type === 'projects' && $refs.searchBox.focus()"
      >
        <div>
          <span>{{ label }}</span
          ><strong>{{ total(key) }}</strong>
        </div>
        <MetricArt :kind="type" />
      </router-link>
    </div>
    <div class="home-body">
      <section id="mine" class="paper collection">
        <header class="section-line">
          <h2>
            我的项目 <small>{{ projects.length }}</small>
          </h2>
          <label class="project-search"
            ><Glyph name="search" :size="16" /><input
              v-model="filter"
              ref="searchBox"
              placeholder="搜索项目"
              aria-label="搜索项目"
              type="search"
          /></label>
          <div class="switch">
            <button
              v-for="mode in ['grid', 'list']"
              :key="mode"
              :aria-pressed="list === (mode === 'list')"
              :aria-label="mode === 'list' ? '列表视图' : '卡片视图'"
              @click="list = mode === 'list'"
            >
              <Glyph :name="mode" :size="17" />
            </button>
          </div>
        </header>
        <div v-if="loading" class="placeholder"></div>
        <div v-else-if="error" class="vacant">
          {{ error }}<button @click="fetchProjects">重新加载</button>
        </div>
        <div v-else-if="!results.length" class="vacant">
          <Glyph name="projects" :size="32" />
          <span>{{ filter ? '未找到匹配的项目' : '还没有科研项目' }}</span>
          <button @click="filter ? (filter = '') : (showDialog = true)">
            {{ filter ? '清空搜索' : '创建第一个项目' }}
          </button>
        </div>
        <div v-else class="portfolio" :class="{ list }">
          <article class="project" v-for="p in results" :key="p.project_id">
            <div class="project-head">
              <span class="project-symbol"
                ><Glyph :name="/无人车|驾驶|汽车/.test(p.name) ? 'car' : 'projects'" :size="25"
              /></span>
              <div>
                <h3>
                  <router-link :to="'/projects/' + p.project_id">{{ p.name }}</router-link>
                </h3>
                <p>{{ p.description || '暂无项目描述' }}</p>
              </div>
              <button
                class="star"
                aria-label="星标置顶"
                :class="{ pinned: favorites.includes(p.project_id) }"
                :aria-pressed="favorites.includes(p.project_id)"
                :title="favorites.includes(p.project_id) ? '取消置顶' : '星标置顶'"
                @click="pin(p.project_id)"
              >
                <Glyph name="star" :size="20" />
              </button>
            </div>
            <div class="project-facts">
              <span v-for="[type, label, key] in metrics.slice(1)" :key="key"
                ><Glyph :name="type" :size="16" />{{ label }} <b>{{ p[key] ?? '—' }}</b></span
              >
            </div>
            <footer>
              <span v-if="list">ID {{ p.project_id }} · {{ stamp(p.created_at) }}</span>
              <span v-else :title="'项目 ID ' + p.project_id + ' · ' + stamp(p.created_at)"
                ><Glyph name="date" :size="15" />创建于 {{ stamp(p.created_at).slice(0, 10) }}</span
              >
              <router-link :to="'/projects/' + p.project_id"
                >进入项目 <Glyph name="arrow" :size="16"
              /></router-link>
            </footer>
          </article>
        </div>
      </section>
      <section class="paper recent">
        <header class="section-line">
          <h2>最近动态</h2>
          <button class="tool" title="刷新项目与动态" @click="fetchProjects" :disabled="loading">
            <Glyph name="refresh" :size="17" />
          </button>
        </header>
        <div class="placeholder" v-if="loading"></div>
        <div v-else-if="!activity.length" class="vacant">暂无动态</div>
        <div class="feed" v-else>
          <router-link
            v-for="(item, i) in activity.slice(0, 4)"
            :key="i"
            :to="item.path"
            :class="'tone-' + item.type"
          >
            <i><Glyph :name="item.type" :size="16" /></i>
            <div>
              <p :title="item.title">{{ item.title }}</p>
              <time>{{ stamp(item.at) }}</time>
            </div>
          </router-link>
        </div>
      </section>
    </div>
    <el-dialog v-model="showDialog" title="新建项目" width="480">
      <el-form label-position="top" :model="form" @submit.prevent="createProject">
        <el-form-item label="项目名称" required
          ><el-input v-model.trim="form.name" placeholder="输入项目名称" maxlength="100"
        /></el-form-item>
        <el-form-item label="项目描述"
          ><el-input
            v-model="form.description"
            type="textarea"
            :rows="4"
            placeholder="简要介绍研究方向或目标（选填）"
        /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showDialog = false">取消</el-button>
        <el-button type="primary" :disabled="!form.name" :loading="creating" @click="createProject"
          >创建项目</el-button
        >
      </template>
    </el-dialog>
  </div>
</template>
