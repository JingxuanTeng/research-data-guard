<template>
  <div>
    <div class="page-card">
      <div class="vs-header">
        <div>
          <h2>版本管理</h2>
          <p class="vs-sub">
            按数据集查看全部版本快照（draft 草稿 / released 已发布 / archived 已归档）的样本数、
            未解决异常数与质量评分，并可直接进入版本时间线、异常明细与发布页。
          </p>
        </div>
        <div class="vs-toolbar">
          <el-select
            v-model="datasetId"
            placeholder="选择数据集"
            :loading="loadingDatasets"
            style="width: 240px"
            @change="fetchVersions"
          >
            <el-option
              v-for="d in datasets"
              :key="d.dataset_id"
              :label="d.name"
              :value="d.dataset_id"
            />
          </el-select>
          <el-button type="primary" :loading="loadingVersions" @click="fetchVersions">刷新</el-button>
        </div>
      </div>

      <el-alert
        v-if="errorMsg"
        :title="errorMsg"
        type="error"
        show-icon
        :closable="false"
        style="margin-bottom: 12px"
      />

      <el-empty
        v-if="!loadingDatasets && datasets.length === 0"
        description="暂无可管理的版本：请先在「项目管理」中创建数据集"
      />

      <template v-else>
        <div class="vs-summary">
          共 <b>{{ versions.length }}</b> 个版本快照（draft {{ statusCount.draft }} · released
          {{ statusCount.released }} · archived {{ statusCount.archived }}）
        </div>
        <el-table :data="versions" v-loading="loadingVersions" stripe empty-text="该数据集暂无版本快照">
          <el-table-column prop="version_id" label="版本ID" width="90" />
          <el-table-column prop="version_no" label="版本号" width="120" />
          <el-table-column prop="status" label="状态" width="120">
            <template #default="{ row }">
              <el-tag :type="statusTag(row.status)" size="small">{{ statusLabel(row.status) }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="sample_count" label="样本数" width="90" align="right" />
          <el-table-column prop="issue_open_count" label="未解决异常" width="110" align="right">
            <template #default="{ row }">
              <span :style="{ color: row.issue_open_count > 0 ? 'var(--rdg-danger)' : 'var(--rdg-success)', fontWeight: 600 }">
                {{ row.issue_open_count }}
              </span>
            </template>
          </el-table-column>
          <el-table-column label="质量分" width="100" align="right">
            <template #default="{ row }">
              <span :style="{ color: row.quality_score == null ? 'var(--rdg-text-muted)' : 'var(--rdg-text)', fontWeight: row.quality_score == null ? 400 : 600 }">
                {{ row.quality_score == null ? '—' : row.quality_score }}
              </span>
            </template>
          </el-table-column>
          <el-table-column label="创建时间" width="180">
            <template #default="{ row }">{{ formatDate(row.created_at) }}</template>
          </el-table-column>
          <el-table-column label="操作" width="300" fixed="right">
            <template #default="{ row }">
              <el-button size="small" plain @click="go(`/datasets/${datasetId}/versions`)">时间线</el-button>
              <el-button size="small" plain @click="go(`/versions/${row.version_id}/issues`)">异常明细</el-button>
              <el-button
                size="small"
                type="primary"
                plain
                :disabled="row.status !== 'draft'"
                :title="row.status === 'draft' ? '发布该草稿版本' : '仅 draft 版本可发布'"
                @click="go(`/versions/${row.version_id}/publish`)"
              >发布</el-button>
            </template>
          </el-table-column>
        </el-table>
      </template>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import api from '../api'
import { ElMessage } from '../plugins/services'

const router = useRouter()

/** 数据集下拉选项（GET /datasets） */
const datasets = ref([])
/** 当前选中的数据集 id */
const datasetId = ref(null)
/** 当前数据集的版本快照（GET /versions/dataset/{dataset_id}） */
const versions = ref([])
const loadingDatasets = ref(false)
const loadingVersions = ref(false)
const errorMsg = ref('')

const statusCount = computed(() => {
  const c = { draft: 0, released: 0, archived: 0 }
  for (const v of versions.value) {
    if (c[v.status] !== undefined) c[v.status] += 1
  }
  return c
})

const formatDate = (d) => (d ? new Date(String(d).replace(' ', 'T')).toLocaleString('zh-CN') : '-')

const statusTag = (s) => {
  if (s === 'draft') return 'info'
  if (s === 'released') return 'success'
  if (s === 'archived') return 'warning'
  return 'info'
}

const statusLabel = (s) => {
  if (s === 'draft') return 'draft 草稿'
  if (s === 'released') return 'released 已发布'
  if (s === 'archived') return 'archived 已归档'
  return s || '-'
}

const go = (path) => router.push(path)

/** 加载数据集下拉；默认选中第一个数据集 */
const fetchDatasets = async () => {
  loadingDatasets.value = true
  errorMsg.value = ''
  try {
    const res = await api.get('/datasets')
    datasets.value = res.data.data || []
    if (datasets.value.length && !datasetId.value) {
      datasetId.value = datasets.value[0].dataset_id
    }
  } catch (e) {
    datasets.value = []
    errorMsg.value = e.apiMessage || '加载数据集列表失败，请稍后重试'
    ElMessage.error(errorMsg.value)
  } finally {
    loadingDatasets.value = false
  }
}

/** 加载当前选中数据集的版本快照 */
const fetchVersions = async () => {
  if (!datasetId.value) {
    versions.value = []
    return
  }
  loadingVersions.value = true
  errorMsg.value = ''
  try {
    const res = await api.get(`/versions/dataset/${datasetId.value}`)
    versions.value = res.data.data || []
  } catch (e) {
    versions.value = []
    errorMsg.value = e.apiMessage || '加载版本列表失败，请稍后重试'
    ElMessage.error(errorMsg.value)
  } finally {
    loadingVersions.value = false
  }
}

onMounted(async () => {
  await fetchDatasets()
  await fetchVersions()
})
</script>

<style scoped>
.vs-header { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; flex-wrap: wrap; margin-bottom: 16px; }
.vs-sub { color: var(--rdg-text-muted); font-size: 13px; margin: 6px 0 0; max-width: 660px; line-height: 1.6; }
.vs-toolbar { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.vs-summary { font-size: 13px; color: var(--rdg-text-secondary); margin-bottom: 10px; }
</style>
