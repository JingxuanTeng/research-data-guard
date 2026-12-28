<script setup>
import { computed, defineAsyncComponent, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api, { errorMessage } from '../api'
import Glyph from '../components/Glyph.vue'

// 6 个工作区标签页按需异步加载，避免首次进入数据工作区时加载全部重型图表与画廊代码
const WorkspaceQualityTab = defineAsyncComponent(() => import('./workspace/WorkspaceQualityTab.vue'))
const WorkspaceSamplesTab = defineAsyncComponent(() => import('./workspace/WorkspaceSamplesTab.vue'))
const WorkspaceImportTab = defineAsyncComponent(() => import('./workspace/WorkspaceImportTab.vue'))
const WorkspaceVersionsTab = defineAsyncComponent(() => import('./workspace/WorkspaceVersionsTab.vue'))
const WorkspaceExperimentsTab = defineAsyncComponent(() => import('./workspace/WorkspaceExperimentsTab.vue'))
const WorkspaceLineageTab = defineAsyncComponent(() => import('./workspace/WorkspaceLineageTab.vue'))

const VALID_TABS = new Set(['quality', 'samples', 'import', 'versions', 'experiments', 'lineage'])

const route = useRoute()
const router = useRouter()

const loading = ref(true)
const loadError = ref('')
const dataset = ref(null)
const project = ref(null)
const siblingDatasets = ref([])
const versions = ref([])
const selectedVersionId = ref(null)
const activeTab = ref('quality')
const traceIssueId = ref(null)
const focusSample = ref(null)
const refreshSeq = ref(0)

const datasetId = computed(() => Number(route.params.id))

const selectedVersion = computed(
  () => versions.value.find((v) => Number(v.version_id) === Number(selectedVersionId.value)) || null,
)

const statusLabel = (s) => ({ draft: '待检草稿', released: '已发布', archived: '已归档' })[s] || s || '-'
const statusTag = (s) => (s === 'released' ? 'success' : s === 'draft' ? 'warning' : 'info')

function pickDefaultVersion(list, preferredId = null) {
  if (!list.length) return null
  if (preferredId != null && list.some((v) => Number(v.version_id) === Number(preferredId))) {
    return Number(preferredId)
  }
  const drafts = list
    .filter((v) => v.status === 'draft')
    .sort((a, b) => Number(b.version_id) - Number(a.version_id))
  if (drafts.length) return Number(drafts[0].version_id)
  const sorted = list.slice().sort((a, b) => Number(b.version_id) - Number(a.version_id))
  return Number(sorted[0].version_id)
}

async function loadWorkspace(preferredVersionId = null) {
  if (!datasetId.value) return
  loading.value = true
  loadError.value = ''
  try {
    const [dRes, vRes] = await Promise.all([
      api.get(`/datasets/${datasetId.value}`),
      api.get(`/versions/dataset/${datasetId.value}`),
    ])
    dataset.value = dRes.data.data
    versions.value = (vRes.data.data || []).slice().sort((a, b) => Number(b.version_id) - Number(a.version_id))

    const queryVid = route.query.version_id ? Number(route.query.version_id) : null
    selectedVersionId.value = pickDefaultVersion(versions.value, preferredVersionId ?? queryVid ?? selectedVersionId.value)

    if (dataset.value?.project_id) {
      const [pRes, sibRes] = await Promise.all([
        api.get(`/projects/${dataset.value.project_id}`).catch(() => ({ data: { data: null } })),
        api.get(`/datasets?project_id=${dataset.value.project_id}`).catch(() => ({ data: { data: [] } })),
      ])
      project.value = pRes.data.data
      siblingDatasets.value = sibRes.data.data || []
    }
    refreshSeq.value += 1
  } catch (e) {
    loadError.value = errorMessage(e, '加载数据集工作区失败')
  } finally {
    loading.value = false
  }
}

async function refreshVersions(selectVid = null, targetTab = null) {
  try {
    const vRes = await api.get(`/versions/dataset/${datasetId.value}`)
    versions.value = (vRes.data.data || []).slice().sort((a, b) => Number(b.version_id) - Number(a.version_id))
    selectedVersionId.value = pickDefaultVersion(versions.value, selectVid ?? selectedVersionId.value)
    refreshSeq.value += 1
    if (targetTab && VALID_TABS.has(targetTab)) {
      switchTab(targetTab)
    }
  } catch {
    /* 保留原状态 */
  }
}

function switchTab(tabName) {
  if (!VALID_TABS.has(tabName)) return
  activeTab.value = tabName
  const nextQuery = { ...route.query }
  if (tabName === 'quality') delete nextQuery.tab
  else nextQuery.tab = tabName
  router.replace({ query: nextQuery })
}

function onTabChange(tabName) {
  switchTab(String(tabName))
}

function switchDataset(newId) {
  if (!newId || Number(newId) === datasetId.value) return
  router.push({ path: `/datasets/${newId}` })
}

function onSelectVersion(vid, targetTab = null) {
  if (vid != null) selectedVersionId.value = Number(vid)
  if (targetTab) switchTab(targetTab)
}

function onTraceIssue({ versionId, issueId }) {
  if (versionId != null) selectedVersionId.value = Number(versionId)
  traceIssueId.value = issueId ?? null
  switchTab('lineage')
}

function onInspectSample(payload) {
  focusSample.value = { ...(payload || {}), seq: Date.now() }
  switchTab('samples')
}

function syncTabFromQuery() {
  const qTab = String(route.query.tab || 'quality')
  activeTab.value = VALID_TABS.has(qTab) ? qTab : 'quality'
  if (route.query.issue_id) {
    traceIssueId.value = Number(route.query.issue_id)
  }
}

watch(() => route.query.tab, syncTabFromQuery, { immediate: true })

watch(
  () => route.params.id,
  () => {
    selectedVersionId.value = null
    traceIssueId.value = null
    focusSample.value = null
    syncTabFromQuery()
    loadWorkspace()
  },
)

onMounted(loadWorkspace)
</script>

<template>
  <div class="dw-page">
    <div class="page-card dw-header-card" v-loading="loading">
      <div v-if="loadError">
        <el-alert :title="loadError" type="error" show-icon :closable="false" />
        <el-button style="margin-top:12px" @click="router.push('/projects')">返回项目与数据</el-button>
      </div>

      <template v-else-if="dataset">
        <div class="dw-top-row">
          <div class="dw-context">
            <div class="dw-crumb">
              <button class="dw-back" @click="router.push('/projects')">
                <Glyph name="projects" :size="15" />
                <span>{{ project?.name || `项目 #${dataset.project_id}` }}</span>
              </button>
              <Glyph name="next" :size="14" />
              <el-select
                v-if="siblingDatasets.length > 1"
                :model-value="dataset.dataset_id"
                size="small"
                style="width:210px"
                @change="switchDataset"
              >
                <el-option
                  v-for="d in siblingDatasets"
                  :key="d.dataset_id"
                  :label="d.name"
                  :value="d.dataset_id"
                />
              </el-select>
              <strong v-else class="dw-ds-name">{{ dataset.name }}</strong>
            </div>
            <p class="dw-desc">{{ dataset.description || '围绕当前数据集完成体检、导入规则、版本发布、实验对比与血缘追踪。' }}</p>
          </div>

          <div class="dw-controls">
            <div class="dw-ver-pick">
              <span class="dw-ver-label">当前版本</span>
              <el-select
                v-model="selectedVersionId"
                placeholder="暂无版本"
                style="width:210px"
                :disabled="!versions.length"
              >
                <el-option
                  v-for="v in versions"
                  :key="v.version_id"
                  :label="`${v.version_no}（${statusLabel(v.status)}）`"
                  :value="v.version_id"
                />
              </el-select>
            </div>
            <el-button plain @click="router.push({ path: '/ai', query: { project_id: dataset.project_id } })">
              <Glyph name="ai" :size="15" />&nbsp;问 AI
            </el-button>
            <el-button @click="loadWorkspace()">
              <Glyph name="refresh" :size="14" />&nbsp;刷新
            </el-button>
          </div>
        </div>

        <div class="dw-status-strip">
          <template v-if="selectedVersion">
            <el-tag :type="statusTag(selectedVersion.status)" effect="light">
              {{ selectedVersion.version_no }} · {{ statusLabel(selectedVersion.status) }}
            </el-tag>
            <el-tag
              :type="selectedVersion.quality_score == null ? 'info' : Number(selectedVersion.quality_score) >= 95 ? 'success' : 'warning'"
              effect="plain"
            >
              质量分：{{ selectedVersion.quality_score == null ? '未评分' : `${Number(selectedVersion.quality_score).toFixed(2)} 分` }}
            </el-tag>
            <el-tag type="info" effect="plain">样本：{{ selectedVersion.sample_count ?? 0 }} 条</el-tag>
            <el-tag
              :type="Number(selectedVersion.issue_open_count || 0) > 0 ? 'danger' : 'success'"
              effect="plain"
            >
              待处理异常：{{ selectedVersion.issue_open_count ?? 0 }} 条
            </el-tag>
            <span class="dw-meta-note">共 {{ versions.length }} 个版本 · 所有下方标签页自动锁定本数据集</span>
          </template>
          <template v-else>
            <el-tag type="info" effect="plain">尚未导入数据版本</el-tag>
            <el-button size="small" type="primary" plain @click="switchTab('import')">
              去上传 CSV 创建首个版本
            </el-button>
          </template>
        </div>
      </template>
    </div>

    <div v-if="dataset" class="page-card dw-tabs-card">
      <el-tabs v-model="activeTab" @tab-change="onTabChange">
        <el-tab-pane label="质检体检" name="quality" lazy>
          <WorkspaceQualityTab
            :dataset="dataset"
            :versions="versions"
            :version-id="selectedVersionId"
            :refresh-seq="refreshSeq"
            @refresh-versions="refreshVersions"
            @switch-tab="switchTab"
            @trace-issue="onTraceIssue"
            @inspect-sample="onInspectSample"
          />
        </el-tab-pane>

        <el-tab-pane label="样本与向量" name="samples" lazy>
          <WorkspaceSamplesTab
            :dataset="dataset"
            :versions="versions"
            :version-id="selectedVersionId"
            :refresh-seq="refreshSeq"
            :focus-sample="focusSample"
          />
        </el-tab-pane>

        <el-tab-pane label="导入与规则" name="import" lazy>
          <WorkspaceImportTab
            :dataset="dataset"
            :refresh-seq="refreshSeq"
            @version-created="(vid) => refreshVersions(vid, 'quality')"
          />
        </el-tab-pane>

        <el-tab-pane label="版本管理" name="versions" lazy>
          <WorkspaceVersionsTab
            :dataset="dataset"
            :versions="versions"
            :selected-version-id="selectedVersionId"
            @refresh-versions="refreshVersions"
            @select-version="onSelectVersion"
          />
        </el-tab-pane>

        <el-tab-pane label="关联实验" name="experiments" lazy>
          <WorkspaceExperimentsTab
            :dataset="dataset"
            :project="project"
            :versions="versions"
            :refresh-seq="refreshSeq"
          />
        </el-tab-pane>

        <el-tab-pane label="血缘追踪" name="lineage" lazy>
          <WorkspaceLineageTab
            :dataset="dataset"
            :versions="versions"
            :version-id="selectedVersionId"
            :issue-id="traceIssueId"
            @clear-issue="traceIssueId = null"
            @select-version="onSelectVersion"
          />
        </el-tab-pane>
      </el-tabs>
    </div>
  </div>
</template>

<style scoped>
.dw-header-card {
  margin-bottom: 16px;
}
.dw-top-row {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
}
.dw-context {
  flex: 1;
  min-width: 240px;
}
.dw-crumb {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  color: var(--muted);
}
.dw-back {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  border-radius: 8px;
  background: #f2f7f5;
  color: #36504a;
  font-size: 13px;
  font-weight: 550;
}
.dw-back:hover {
  background: #e2f3ec;
  color: var(--green);
}
.dw-ds-name {
  font-size: 20px;
  color: var(--ink);
  font-weight: 700;
}
.dw-desc {
  margin: 8px 0 0;
  font-size: 13px;
  color: var(--muted);
}
.dw-controls {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.dw-ver-pick {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}
.dw-ver-label {
  font-size: 12.5px;
  color: var(--muted);
  white-space: nowrap;
}
.dw-status-strip {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-top: 14px;
  padding-top: 12px;
  border-top: 1px solid var(--line);
}
.dw-meta-note {
  margin-left: auto;
  font-size: 12px;
  color: var(--muted);
}
.dw-tabs-card {
  padding-top: 10px;
}
</style>
