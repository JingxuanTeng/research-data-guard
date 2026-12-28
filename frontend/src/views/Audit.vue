<template>
  <div>
    <div class="page-card">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:16px">
        <h2>审计日志</h2>
        <div style="display:flex;gap:8px;align-items:center">
          <el-select v-model="entityType" placeholder="对象类型" clearable style="width:140px" @change="fetchLogs">
            <el-option label="全部" value="" />
            <el-option label="version（版本）" value="version" />
            <el-option label="experiment（实验）" value="experiment" />
            <el-option label="issue（异常）" value="issue" />
            <el-option label="vector_asset（非结构化样本）" value="vector_asset" />
          </el-select>
          <el-input v-model.number="entityId" placeholder="对象ID" clearable style="width:120px" @keyup.enter="fetchLogs" />
          <el-select v-model="limit" style="width:110px" @change="fetchLogs">
            <el-option label="最近 20 条" :value="20" />
            <el-option label="最近 50 条" :value="50" />
            <el-option label="最近 200 条" :value="200" />
          </el-select>
          <el-button type="primary" @click="fetchLogs" :loading="loading">查询</el-button>
        </div>
      </div>

      <el-table :data="logs" v-loading="loading" stripe>
        <el-table-column prop="audit_id" label="ID" width="80" />
        <el-table-column prop="entity_type" label="对象类型" width="120">
          <template #default="{ row }">
            <el-tag size="small" effect="plain">{{ row.entity_type }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="entity_id" label="对象ID" width="100" />
        <el-table-column prop="action" label="动作" width="120">
          <template #default="{ row }">
            <el-tag size="small" :type="actionType(row.action)">{{ row.action }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="detail" label="详情" />
        <el-table-column prop="operator_id" label="操作人ID" width="110" />
        <el-table-column prop="created_at" label="时间" width="180">
          <template #default="{ row }">{{ formatDate(row.created_at) }}</template>
        </el-table-column>
      </el-table>
      <el-empty v-if="!loading && logs.length === 0" description="没有符合条件的审计记录" />
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import api from '../api'
import { ElMessage } from '../plugins/services'

const logs = ref([])
const loading = ref(false)
const entityType = ref('')
const entityId = ref(null)
const limit = ref(50)

const actionType = (action) => {
  if (['create', 'publish', 'repair', 'upload_image', 'upload_text'].includes(action)) return 'success'
  if (['archive', 'waive'].includes(action)) return 'warning'
  if (action === 'delete') return 'danger'
  return 'info'
}

const formatDate = (v) => (v ? String(v).replace('T', ' ').slice(0, 19) : '-')

const fetchLogs = async () => {
  loading.value = true
  try {
    const params = { limit: limit.value }
    if (entityType.value) params.entity_type = entityType.value
    if (entityId.value) params.entity_id = entityId.value
    const res = await api.get('/audit', { params })
    logs.value = res.data.data || []
  } catch (e) {
    ElMessage.error('加载审计日志失败')
  } finally {
    loading.value = false
  }
}

onMounted(fetchLogs)
</script>
