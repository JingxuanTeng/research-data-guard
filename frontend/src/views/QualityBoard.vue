<template>
  <div>
    <div class="page-card">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:16px">
        <h2>质检看板</h2>
        <div>
          <el-select v-model="severityFilter" placeholder="严重度" clearable style="width:120px;margin-right:8px">
            <el-option label="全部" value="" />
            <el-option label="High" value="high" />
            <el-option label="Medium" value="medium" />
            <el-option label="Low" value="low" />
          </el-select>
          <el-select v-model="statusFilter" placeholder="状态" clearable style="width:120px;margin-right:8px">
            <el-option label="全部" value="" />
            <el-option label="Open" value="open" />
            <el-option label="Repaired" value="repaired" />
            <el-option label="Waived" value="waived" />
          </el-select>
          <el-button type="primary" @click="runQualityCheck" :loading="checking">执行质检</el-button>
        </div>
      </div>

      <el-table :data="filteredIssues" v-loading="loading" stripe>
        <el-table-column prop="issue_id" label="ID" width="70" />
        <el-table-column prop="sample_no" label="样本编号" width="120" />
        <el-table-column prop="severity" label="严重度" width="100">
          <template #default="{ row }">
            <el-tag :type="row.severity === 'high' ? 'danger' : row.severity === 'medium' ? 'warning' : 'info'">
              {{ row.severity }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="status" label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="row.status === 'open' ? 'danger' : row.status === 'repaired' ? 'success' : 'info'" effect="plain">
              {{ row.status }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="detail" label="详情" />
        <el-table-column prop="detected_at" label="检测时间" width="180">
          <template #default="{ row }">{{ formatDate(row.detected_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="120">
          <template #default="{ row }">
            <el-button v-if="row.status === 'open'" size="small" @click="$router.push(`/versions/${row.version_id}/publish`)">修复</el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import api from '../api'
import { ElMessage } from 'element-plus'

const route = useRoute()
const issues = ref([])
const loading = ref(false)
const checking = ref(false)
const severityFilter = ref('')
const statusFilter = ref('')

const formatDate = (d) => d ? new Date(d).toLocaleString('zh-CN') : '-'

const filteredIssues = computed(() => {
  return issues.value.filter(i => {
    if (severityFilter.value && i.severity !== severityFilter.value) return false
    if (statusFilter.value && i.status !== statusFilter.value) return false
    return true
  })
})

const fetchIssues = async () => {
  loading.value = true
  try {
    const res = await api.get(`/issues/version/${route.params.id}`)
    issues.value = res.data.data || []
  } catch (e) {
    ElMessage.error('加载异常列表失败')
  } finally {
    loading.value = false
  }
}

const runQualityCheck = async () => {
  checking.value = true
  try {
    const version = issues.value[0]?.version_id || route.params.id
    const datasetRes = await api.get('/datasets')
    const ds = datasetRes.data.data?.[0]
    if (ds) {
      const res = await api.post(`/imports/${ds.dataset_id}/quality-check/${route.params.id}`)
      ElMessage.success(`质检完成，发现${res.data.data?.length || 0}个异常`)
      fetchIssues()
    }
  } catch (e) {
    ElMessage.error('质检执行失败')
  } finally {
    checking.value = false
  }
}

onMounted(fetchIssues)
</script>
