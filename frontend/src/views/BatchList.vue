<template>
  <div>
    <div class="page-card">
      <div class="bl-header">
        <div>
          <h2>批次追踪{{ datasetName ? ` · ${datasetName}` : '' }}</h2>
          <p class="bl-sub">
            展示该数据集全部导入批次的处理状态、记录数、预检异常数与操作人（脱敏名），
            可按状态过滤，并下载该批次的预检异常 CSV（UTF-8 BOM）。
          </p>
        </div>
        <div class="bl-toolbar">
          <el-select v-model="status" placeholder="按状态过滤" clearable style="width:170px" @change="fetchBatches">
            <el-option label="全部状态" value="" />
            <el-option label="已导入 imported" value="imported" />
            <el-option label="已校验 checked" value="checked" />
            <el-option label="待处理 pending" value="pending" />
            <el-option label="解析中 parsing" value="parsing" />
            <el-option label="失败 failed" value="failed" />
          </el-select>
          <el-button type="primary" :loading="loading" @click="fetchBatches">刷新</el-button>
          <el-button @click="$router.push(`/datasets/${datasetId}/import`)">导入数据</el-button>
          <el-button @click="$router.push(`/datasets/${datasetId}/versions`)">版本时间线</el-button>
        </div>
      </div>

      <el-table :data="batches" v-loading="loading" stripe>
        <el-table-column prop="batch_id" label="批次ID" width="90" />
        <el-table-column prop="status" label="状态" width="130">
          <template #default="{ row }">
            <el-tag :type="statusTag(row.status)" size="small">{{ row.status }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="file_count" label="文件数" width="90" align="right" />
        <el-table-column prop="record_count" label="记录数" width="100" align="right" />
        <el-table-column label="预检异常数" width="120" align="right">
          <template #default="{ row }">
            <span :style="{ color: row.issue_count > 0 ? '#f56c6c' : '#67c23a' }">{{ row.issue_count }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="operator_name" label="操作人" width="140">
          <template #default="{ row }">{{ row.operator_name || `用户#${row.operator_id}` }}</template>
        </el-table-column>
        <el-table-column label="创建时间" width="190">
          <template #default="{ row }">{{ formatDate(row.created_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="180">
          <template #default="{ row }">
            <el-button
              size="small"
              type="primary"
              plain
              :loading="downloadingId === row.batch_id"
              @click="downloadIssues(row)"
            >下载异常CSV</el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import api from '../api'
import { ElMessage } from '../plugins/services'

const route = useRoute()
const datasetId = ref(route.params.id)

const datasetName = ref('')
const status = ref('')
const batches = ref([])
const loading = ref(false)
const downloadingId = ref(null)

const formatDate = (d) => (d ? new Date(String(d).replace(' ', 'T')).toLocaleString('zh-CN') : '-')
const statusTag = (s) => {
  if (s === 'imported') return 'success'
  if (s === 'checked') return 'warning'
  if (s === 'failed') return 'danger'
  return 'info'
}

const fetchDataset = async () => {
  try {
    const res = await api.get(`/datasets/${datasetId.value}`)
    datasetName.value = res.data.data?.name || ''
  } catch (e) {
    datasetName.value = ''
  }
}

const fetchBatches = async () => {
  loading.value = true
  try {
    const params = {}
    if (status.value) params.status = status.value
    const res = await api.get(`/imports/${datasetId.value}/batches`, { params })
    batches.value = res.data.data || []
  } catch (e) {
    batches.value = []
    ElMessage.error(e.apiMessage || '加载批次列表失败')
  } finally {
    loading.value = false
  }
}

/** 下载该批次预检异常 CSV（带 token，responseType=blob；后端已写入 UTF-8 BOM） */
const downloadIssues = async (row) => {
  downloadingId.value = row.batch_id
  try {
    const res = await api.get(`/imports/${datasetId.value}/batches/${row.batch_id}/issues-export`, {
      responseType: 'blob',
    })
    const url = URL.createObjectURL(new Blob([res.data], { type: 'text/csv;charset=utf-8' }))
    const a = document.createElement('a')
    a.href = url
    a.download = `batch-${row.batch_id}-issues.csv`
    document.body.appendChild(a)
    a.click()
    document.body.removeChild(a)
    URL.revokeObjectURL(url)
    ElMessage.success(`批次 ${row.batch_id} 异常清单已下载`)
  } catch (e) {
    ElMessage.error(e.apiMessage || '下载异常CSV失败')
  } finally {
    downloadingId.value = null
  }
}

onMounted(async () => {
  await fetchDataset()
  await fetchBatches()
})
</script>

<style scoped>
.bl-header { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; flex-wrap: wrap; margin-bottom: 16px; }
.bl-sub { color: var(--rdg-text-muted); font-size: 13px; margin: 6px 0 0; max-width: 640px; line-height: 1.6; }
.bl-toolbar { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
</style>
