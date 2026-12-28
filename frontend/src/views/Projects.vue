<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import api, { errorMessage } from '../api'
import { ElMessage } from '../plugins/services'
import Glyph from '../components/Glyph.vue'
import { useUserStore } from '../stores/user'
import '../styles/projects.css'

const router = useRouter()
const account = useUserStore()

const projects = ref([])
const datasets = ref([])
const dashboardRows = ref([])
const scoreRows = ref([])
const vectorOverview = ref({ totals: { images: 0, texts: 0, structured: 0, unstructured_open: 0 }, by_dataset: {} })
const loading = ref(true)
const error = ref('')
const filter = ref('')

// 新建项目
const projectDialog = ref(false)
const creatingProject = ref(false)
const projectForm = ref({ name: '', description: '' })

// 在指定项目下新建数据集
const datasetDialog = ref(false)
const creatingDataset = ref(false)
const targetProject = ref(null)
const datasetForm = ref({ name: '', description: '' })

const starKey = 'rdg:favorites:' + (account.userInfo?.user_id || 'guest')
const favorites = ref(JSON.parse(localStorage.getItem(starKey) || '[]'))

function pin(id) {
  favorites.value = favorites.value.includes(id)
    ? favorites.value.filter((x) => x !== id)
    : [...favorites.value, id]
  localStorage.setItem(starKey, JSON.stringify(favorites.value))
}

const stamp = (v) => (v ? String(v).replace('T', ' ').slice(0, 10) : '—')

/** 为每个数据集聚合版本数、最新质量分、未解决异常数与待检草稿版本 */
const datasetMetaMap = computed(() => {
  const map = new Map()
  for (const row of dashboardRows.value) {
    const id = Number(row.dataset_id)
    if (!map.has(id)) {
      map.set(id, {
        versionCount: 0,
        openIssues: 0,
        latestVersionNo: '',
        latestVersionId: null,
        latestStatus: '',
        draftVersionNo: '',
        draftVersionId: null,
        score: null,
      })
    }
    const m = map.get(id)
    m.versionCount += 1
    const openCnt = Number(row.open_high || 0) + Number(row.open_medium || 0) + Number(row.open_low || 0)
    m.openIssues += openCnt
    const vid = Number(row.version_id)
    if (m.latestVersionId == null || vid > m.latestVersionId) {
      m.latestVersionId = vid
      m.latestVersionNo = row.version_no
      m.latestStatus = row.version_status
    }
    if (row.version_status === 'draft' && (m.draftVersionId == null || vid > m.draftVersionId)) {
      m.draftVersionId = vid
      m.draftVersionNo = row.version_no
    }
  }
  // 回填最新草稿（或最新版本）的质量分
  for (const r of scoreRows.value) {
    const id = Number(r.dataset_id)
    const m = map.get(id)
    if (!m) continue
    const vid = Number(r.version_id)
    const targetVid = m.draftVersionId ?? m.latestVersionId
    if (vid === targetVid && r.current_score != null) {
      m.score = Number(r.current_score)
    } else if (m.score == null && r.current_score != null) {
      m.score = Number(r.current_score)
    }
  }
  return map
})

/** 按项目分组挂载旗下数据集，并支持按项目名或数据集名搜索 */
const groupedProjects = computed(() => {
  const q = filter.value.trim().toLowerCase()
  const byProject = new Map()
  for (const d of datasets.value) {
    const pid = Number(d.project_id)
    if (!byProject.has(pid)) byProject.set(pid, [])
    byProject.get(pid).push({
      ...d,
      meta: datasetMetaMap.value.get(Number(d.dataset_id)) || {
        versionCount: 0,
        openIssues: 0,
        latestVersionNo: '',
        latestVersionId: null,
        latestStatus: '',
        draftVersionNo: '',
        draftVersionId: null,
        score: null,
      },
      vec: vectorOverview.value.by_dataset?.[String(d.dataset_id)] || {
        images: 0,
        texts: 0,
        structured: 0,
        unstructured_open: 0,
      },
    })
  }
  return projects.value
    .map((p) => {
      const list = byProject.get(Number(p.project_id)) || []
      const projMatch =
        !q || [p.name, p.description, p.project_id].join(' ').toLowerCase().includes(q)
      const matchedDatasets = q && !projMatch
        ? list.filter((d) => [d.name, d.description, d.dataset_id].join(' ').toLowerCase().includes(q))
        : list
      const openIssues = list.reduce((n, d) => n + (d.meta.openIssues || 0), 0)
      return {
        ...p,
        datasets: matchedDatasets,
        totalDatasets: list.length,
        openIssues,
        visible: projMatch || matchedDatasets.length > 0,
      }
    })
    .filter((p) => p.visible)
    .sort(
      (a, b) =>
        Number(favorites.value.includes(b.project_id)) - Number(favorites.value.includes(a.project_id)) ||
        b.project_id - a.project_id,
    )
})

const summaryStats = computed(() => {
  const totalVersions = dashboardRows.value.length
  const totalOpen = dashboardRows.value.reduce(
    (sum, r) => sum + Number(r.open_high || 0) + Number(r.open_medium || 0) + Number(r.open_low || 0),
    0,
  )
  const vt = vectorOverview.value.totals || { images: 0, texts: 0, unstructured_open: 0 }
  return [
    { key: 'projects', label: '科研项目', value: projects.value.length, sub: '', tone: '' },
    {
      key: 'datasets',
      label: '数据集',
      value: datasets.value.length,
      sub: vt.images + vt.texts > 0 ? `含 ${vt.images} 图 · ${vt.texts} 文` : '',
      tone: '',
    },
    { key: 'versions', label: '数据版本', value: totalVersions, sub: '', tone: '' },
    {
      key: 'issues',
      label: '待处理异常',
      value: totalOpen + Number(vt.unstructured_open || 0),
      sub: vt.unstructured_open > 0 ? `结构化 ${totalOpen} · 图像/文本 ${vt.unstructured_open}` : '',
      tone: totalOpen + Number(vt.unstructured_open || 0) > 0 ? 'warn' : 'good',
    },
  ]
})

function statusLabel(s) {
  return { draft: '待检草稿', released: '已发布', archived: '已归档' }[s] || s || '未导入'
}

function scoreTone(score, openIssues) {
  if (score == null) return openIssues > 0 ? 'warning' : 'info'
  if (score >= 95 && openIssues === 0) return 'success'
  if (score >= 80) return 'warning'
  return 'danger'
}

async function fetchAll() {
  loading.value = true
  error.value = ''
  try {
    const opt = (url, fallback = []) => api.get(url).then((r) => r.data.data ?? fallback).catch(() => fallback)
    const [pRes, dList, dashList, scList, ovList, vecOv] = await Promise.all([
      api.get('/projects'),
      opt('/datasets'),
      opt('/stats/quality-dashboard'),
      opt('/stats/quality-score'),
      opt('/stats/project-overview'),
      opt('/vectors/overview', { totals: { images: 0, texts: 0, structured: 0, unstructured_open: 0 }, by_dataset: {} }),
    ])
    const ovMap = new Map(ovList.map((o) => [Number(o.project_id), o]))
    projects.value = (pRes.data.data || []).map((p) => ({ ...ovMap.get(Number(p.project_id)), ...p }))
    datasets.value = dList
    dashboardRows.value = dashList
    scoreRows.value = scList
    vectorOverview.value = vecOv || { totals: { images: 0, texts: 0, structured: 0, unstructured_open: 0 }, by_dataset: {} }
  } catch (e) {
    error.value = errorMessage(e, '加载项目与数据集失败，请检查后端连接')
  } finally {
    loading.value = false
  }
}

async function createProject() {
  if (!projectForm.value.name.trim() || creatingProject.value) return
  creatingProject.value = true
  try {
    const res = await api.post('/projects', {
      name: projectForm.value.name.trim(),
      description: projectForm.value.description?.trim() || null,
    })
    if (res.data.code !== 0) throw new Error(res.data.message)
    const created = res.data.data
    projectDialog.value = false
    projectForm.value = { name: '', description: '' }
    filter.value = ''
    ElMessage.success('项目创建成功，现在可以在该项目下新建数据集')
    await fetchAll()
    if (created?.project_id) {
      openCreateDataset(created)
    }
  } catch (e) {
    ElMessage.error(errorMessage(e, '创建项目失败'))
  } finally {
    creatingProject.value = false
  }
}

function openCreateDataset(project) {
  targetProject.value = project
  datasetForm.value = { name: '', description: '' }
  datasetDialog.value = true
}

async function createDataset() {
  if (!targetProject.value || !datasetForm.value.name.trim() || creatingDataset.value) return
  creatingDataset.value = true
  try {
    const res = await api.post('/datasets', {
      project_id: targetProject.value.project_id,
      name: datasetForm.value.name.trim(),
      description: datasetForm.value.description?.trim() || null,
    })
    const created = res.data.data
    datasetDialog.value = false
    ElMessage.success(`数据集「${created.name}」已创建，正在进入上传与体检`)
    router.push({ path: `/datasets/${created.dataset_id}`, query: { tab: 'import' } })
  } catch (e) {
    ElMessage.error(errorMessage(e, '创建数据集失败'))
  } finally {
    creatingDataset.value = false
  }
}

function openWorkspace(datasetId, tab = 'quality') {
  const query = tab && tab !== 'quality' ? { tab } : undefined
  router.push({ path: `/datasets/${datasetId}`, query })
}

onMounted(fetchAll)
</script>

<template>
  <div class="projects-home">
    <section class="landscape">
      <h1>项目与数据</h1>
      <p>所有数据集归属科研项目。先创建或选择项目，再点开数据集开始一站式体检。</p>
      <button class="action" data-tour="btn-new-project" @click="projectDialog = true">
        <Glyph name="plus" :size="18" />新建项目
      </button>
    </section>

    <div class="ph-kpis">
      <div v-for="s in summaryStats" :key="s.key" class="paper ph-kpi" :class="s.tone">
        <div class="ph-kpi-meta">
          <span>{{ s.label }}</span>
          <small v-if="!loading && s.sub" class="ph-kpi-sub">{{ s.sub }}</small>
        </div>
        <strong>{{ loading ? '—' : s.value }}</strong>
      </div>
    </div>

    <div class="ph-bar">
      <label class="project-search ph-search">
        <Glyph name="search" :size="16" />
        <input
          v-model="filter"
          placeholder="搜索项目或数据集名称"
          aria-label="搜索项目或数据集名称"
          type="search"
        />
      </label>
      <el-button size="small" :loading="loading" @click="fetchAll">
        <Glyph name="refresh" :size="14" />&nbsp;刷新
      </el-button>
    </div>

    <div v-if="loading" class="paper ph-loading">正在加载项目与数据集…</div>
    <el-alert v-else-if="error" :title="error" type="error" show-icon :closable="false" />
    <div v-else-if="!groupedProjects.length" class="paper ph-empty">
      <Glyph name="projects" :size="36" />
      <p>{{ filter ? '未找到匹配的项目或数据集' : '还没有科研项目，先创建一个项目来承载数据集' }}</p>
      <el-button type="primary" @click="filter ? (filter = '') : (projectDialog = true)">
        {{ filter ? '清空搜索' : '新建第一个项目' }}
      </el-button>
    </div>

    <div v-else class="ph-groups">
      <section v-for="p in groupedProjects" :key="p.project_id" class="paper ph-group">
        <header class="ph-group-head">
          <div class="ph-group-title">
            <span class="project-symbol">
              <Glyph :name="/无人车|驾驶|汽车/.test(p.name) ? 'car' : 'projects'" :size="24" />
            </span>
            <div>
              <div class="ph-title-row">
                <h2>{{ p.name }}</h2>
                <button
                  class="star"
                  aria-label="星标置顶"
                  :class="{ pinned: favorites.includes(p.project_id) }"
                  :title="favorites.includes(p.project_id) ? '取消置顶' : '星标置顶'"
                  @click="pin(p.project_id)"
                >
                  <Glyph name="star" :size="18" />
                </button>
                <el-tag size="small" effect="plain" type="info">{{ p.totalDatasets }} 个数据集</el-tag>
                <el-tag v-if="p.openIssues > 0" size="small" type="danger" effect="light">
                  {{ p.openIssues }} 条待处理异常
                </el-tag>
              </div>
              <p class="ph-group-desc">
                {{ p.description || '暂无项目描述' }}
                <span class="ph-date">· 创建于 {{ stamp(p.created_at) }}</span>
              </p>
            </div>
          </div>

          <div class="ph-group-actions">
            <el-button size="small" type="primary" plain @click="openCreateDataset(p)">
              + 新建数据集
            </el-button>
            <el-button size="small" @click="router.push(`/projects/${p.project_id}`)">
              成员与权限
            </el-button>
            <el-button size="small" link type="primary" @click="router.push(`/projects/${p.project_id}/permissions`)">
              权限矩阵
            </el-button>
          </div>
        </header>

        <!-- 项目下暂无数据集：强引导先在本项目下建数据 -->
        <div v-if="!p.datasets.length" class="ph-ds-empty">
          <span>该项目下暂无数据集</span>
          <el-button size="small" type="primary" plain @click="openCreateDataset(p)">
            在本项目下新建第一个数据集
          </el-button>
        </div>

        <!-- 项目下数据集卡片网格 -->
        <div v-else class="ph-ds-grid">
          <article v-for="d in p.datasets" :key="d.dataset_id" class="ph-ds-card">
            <div class="ph-ds-top">
              <span class="ph-ds-icon"><Glyph name="datasets" :size="20" /></span>
              <div class="ph-ds-info">
                <h3>
                  <button class="ph-ds-link" @click="openWorkspace(d.dataset_id)">{{ d.name }}</button>
                </h3>
                <p>{{ d.description || '点击进入体检、版本、实验与血缘一站式工作区' }}</p>
              </div>
            </div>

            <div class="ph-ds-badges">
              <el-tag size="small" :type="scoreTone(d.meta.score, d.meta.openIssues)" effect="light">
                {{ d.meta.score != null ? `质量分 ${d.meta.score.toFixed(0)}` : d.meta.versionCount ? '已建版本' : '未导入数据' }}
              </el-tag>
              <el-tag v-if="d.meta.draftVersionNo" size="small" type="warning" effect="plain">
                {{ d.meta.draftVersionNo }} · {{ statusLabel('draft') }}
              </el-tag>
              <el-tag v-else-if="d.meta.latestVersionNo" size="small" type="success" effect="plain">
                {{ d.meta.latestVersionNo }} · {{ statusLabel(d.meta.latestStatus) }}
              </el-tag>
              <el-tag size="small" :type="d.meta.openIssues > 0 ? 'danger' : 'success'" effect="plain">
                {{ d.meta.openIssues > 0 ? `结构化待修 ${d.meta.openIssues}` : '结构化 0 异常' }}
              </el-tag>
              <el-tag v-if="d.vec.images + d.vec.texts > 0" size="small" type="info" effect="plain">
                {{ d.vec.images }} 图 · {{ d.vec.texts }} 文
              </el-tag>
              <el-tag v-if="d.vec.unstructured_open > 0" size="small" type="warning" effect="plain">
                非结构化告警 {{ d.vec.unstructured_open }}
              </el-tag>
              <span class="ph-ds-ver">{{ d.meta.versionCount }} 个版本</span>
            </div>

            <footer class="ph-ds-foot">
              <el-button
                type="primary"
                size="small"
                data-tour="btn-start-check"
                @click="openWorkspace(d.dataset_id, 'quality')"
              >
                开始体检
              </el-button>
              <el-button size="small" type="success" plain @click="openWorkspace(d.dataset_id, 'samples')">
                样本与向量
              </el-button>
              <el-button size="small" plain @click="openWorkspace(d.dataset_id, 'import')">
                上传 CSV
              </el-button>
              <el-button size="small" link @click="openWorkspace(d.dataset_id, 'versions')">
                版本
              </el-button>
              <el-button size="small" link @click="openWorkspace(d.dataset_id, 'lineage')">
                血缘
              </el-button>
            </footer>
          </article>
        </div>
      </section>
    </div>

    <!-- 新建项目弹窗 -->
    <el-dialog v-model="projectDialog" title="新建科研项目" width="480px">
      <el-form label-position="top" :model="projectForm" @submit.prevent="createProject">
        <el-form-item label="项目名称" required>
          <el-input v-model.trim="projectForm.name" placeholder="例如：自动驾驶多模态感知数据集" maxlength="100" />
        </el-form-item>
        <el-form-item label="项目描述">
          <el-input
            v-model="projectForm.description"
            type="textarea"
            :rows="3"
            placeholder="简要说明研究方向或数据治理目标（选填）"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="projectDialog = false">取消</el-button>
        <el-button type="primary" :disabled="!projectForm.name" :loading="creatingProject" @click="createProject">
          创建并下一步建数据集
        </el-button>
      </template>
    </el-dialog>

    <!-- 在指定项目下新建数据集弹窗 -->
    <el-dialog
      v-model="datasetDialog"
      :title="`新建数据集 · 归属项目「${targetProject?.name || ''}」`"
      width="480px"
    >
      <el-alert
        type="info"
        :closable="false"
        show-icon
        style="margin-bottom:14px"
        title="数据集归属于当前项目并继承该项目的成员权限；创建后将直接进入 CSV 上传与质检。"
      />
      <el-form label-position="top" :model="datasetForm" @submit.prevent="createDataset">
        <el-form-item label="数据集名称" required>
          <el-input v-model.trim="datasetForm.name" placeholder="例如：夜间道路障碍物标注集" maxlength="100" />
        </el-form-item>
        <el-form-item label="数据集描述">
          <el-input
            v-model="datasetForm.description"
            type="textarea"
            :rows="3"
            placeholder="说明数据来源、标注格式或样本说明（选填）"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="datasetDialog = false">取消</el-button>
        <el-button type="primary" :disabled="!datasetForm.name" :loading="creatingDataset" @click="createDataset">
          创建并上传数据
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.ph-kpis {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
  margin-bottom: 18px;
}
.ph-kpi {
  padding: 15px 18px;
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}
.ph-kpi span {
  font-size: 13px;
  color: var(--muted);
}
.ph-kpi-meta {
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.ph-kpi-sub {
  font-size: 11px;
  color: #5b7870;
}
.ph-kpi strong {
  font-size: 24px;
  font-weight: 700;
  color: var(--ink);
}
.ph-kpi.warn strong {
  color: #cf564f;
}
.ph-kpi.good strong {
  color: var(--green);
}
.ph-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 16px;
  flex-wrap: wrap;
}
.ph-search {
  min-width: min(320px, 100%);
}
.ph-loading,
.ph-empty {
  padding: 46px 24px;
  text-align: center;
  color: var(--muted);
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
}
.ph-groups {
  display: flex;
  flex-direction: column;
  gap: 18px;
}
.ph-group {
  padding: 20px 22px;
}
.ph-group-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 14px;
  flex-wrap: wrap;
  padding-bottom: 14px;
  border-bottom: 1px solid var(--line);
}
.ph-group-title {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  flex: 1;
  min-width: 240px;
}
.ph-title-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.ph-title-row h2 {
  margin: 0;
  font-size: 19px;
}
.ph-group-desc {
  margin: 5px 0 0;
  font-size: 13px;
  color: var(--muted);
}
.ph-date {
  margin-left: 4px;
  opacity: 0.85;
}
.ph-group-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.ph-ds-empty {
  margin-top: 14px;
  padding: 22px 16px;
  border-radius: 12px;
  border: 1.5px dashed #cbe0d8;
  background: #f7fbf9;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  color: var(--muted);
  font-size: 13.5px;
}
.ph-ds-grid {
  margin-top: 16px;
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(320px, 1fr));
  gap: 14px;
}
.ph-ds-card {
  border: 1px solid var(--line);
  border-radius: 14px;
  padding: 16px;
  background: #fbfefd;
  display: flex;
  flex-direction: column;
  gap: 12px;
  transition:
    border-color 0.18s,
    box-shadow 0.18s,
    transform 0.18s;
}
.ph-ds-card:hover {
  border-color: #93cfbe;
  box-shadow: 0 8px 22px rgba(7, 129, 107, 0.08);
  transform: translateY(-1px);
}
.ph-ds-top {
  display: flex;
  align-items: flex-start;
  gap: 11px;
}
.ph-ds-icon {
  width: 38px;
  height: 38px;
  border-radius: 10px;
  background: #e8f6f0;
  color: var(--green);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.ph-ds-info {
  min-width: 0;
  flex: 1;
}
.ph-ds-info h3 {
  margin: 0;
  font-size: 16px;
}
.ph-ds-link {
  color: var(--ink);
  font-weight: 650;
  text-align: left;
}
.ph-ds-link:hover {
  color: var(--green);
}
.ph-ds-info p {
  margin: 4px 0 0;
  font-size: 12.5px;
  color: var(--muted);
  line-height: 1.5;
}
.ph-ds-badges {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.ph-ds-ver {
  margin-left: auto;
  font-size: 12px;
  color: var(--muted);
}
.ph-ds-foot {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  padding-top: 10px;
  border-top: 1px solid #edf3f0;
}
@media (max-width: 840px) {
  .ph-kpis {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .ph-ds-grid {
    grid-template-columns: 1fr;
  }
}
</style>
