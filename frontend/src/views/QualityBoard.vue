<template>
  <div>
    <div class="page-card">
      <QualitySummary v-if="profile" :profile="profile" :status="statuses[statusFilter]" :severity="levels[severityFilter]" />
      <div class="toolbar">
        <h3>异常记录 · {{ filteredIssues.length }} / {{ issues.length }}</h3>
        <div>
          <el-select v-model="severityFilter" placeholder="严重度" clearable style="width:120px;margin-right:8px">
            <el-option label="全部" value="" />
            <el-option label="高" value="high" />
            <el-option label="中" value="medium" />
            <el-option label="低" value="low" />
          </el-select>
          <el-select v-model="statusFilter" placeholder="状态" clearable style="width:120px;margin-right:8px">
            <el-option label="全部" value="" />
            <el-option label="待处理" value="open" />
            <el-option label="已修复" value="repaired" />
            <el-option label="已豁免" value="waived" />
          </el-select>
          <el-button v-if="profile?.status === 'draft'" type="warning" :disabled="selectedOpen.length === 0" @click="openBatchRepair">
            批量修复（{{ selectedOpen.length }}）
          </el-button>
          <el-button v-if="profile?.status === 'draft'" type="primary" :disabled="loading" @click="runQualityCheck" :loading="checking">执行质检</el-button>
          <el-tag v-else-if="profile" type="info">{{ profile.status === 'released' ? '已发布' : '已归档' }} · 只读</el-tag>
        </div>
      </div>

      <table class="print-table">
        <thead><tr><th>编号</th><th>样本</th><th>严重度</th><th>状态</th><th>异常详情</th><th>检测时间</th></tr></thead>
        <tbody>
          <tr v-for="item in filteredIssues" :key="item.issue_id">
            <td>{{ item.issue_id }}</td><td>{{ item.sample_no }}</td><td>{{ levels[item.severity] }}</td>
            <td>{{ statuses[item.status] }}</td><td>{{ item.detail }}</td><td>{{ formatDate(item.detected_at) }}</td>
          </tr>
          <tr v-if="!filteredIssues.length"><td colspan="6">当前范围内没有异常记录</td></tr>
        </tbody>
      </table>
      <el-table :data="filteredIssues" v-loading="loading" stripe @selection-change="onSelectionChange">
        <el-table-column v-if="profile?.status === 'draft'" type="selection" width="48" :selectable="(row) => row.status === 'open'" />
        <el-table-column prop="issue_id" label="ID" width="70" />
        <el-table-column prop="sample_no" label="样本编号" width="120" />
        <el-table-column prop="severity" label="严重度" width="100">
          <template #default="{ row }">
            <el-tag :type="row.severity === 'high' ? 'danger' : row.severity === 'medium' ? 'warning' : 'info'">
              {{ levels[row.severity] }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="status" label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="row.status === 'open' ? 'danger' : row.status === 'repaired' ? 'success' : 'info'" effect="plain">
              {{ statuses[row.status] }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="detail" label="详情" min-width="180" />
        <el-table-column prop="detected_at" label="检测时间" width="180">
          <template #default="{ row }">{{ formatDate(row.detected_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="210">
          <template #default="{ row }">
            <el-button v-if="row.sample_no && sampleMap[row.sample_no]" link type="success"
              @click="openBboxPreview(row)">标注预览</el-button>
            <el-button v-if="row.sample_no" link type="primary"
              @click="$router.push({ path: '/lineage', query: { version_id: row.version_id, issue_id: row.issue_id } })">影响分析</el-button>
            <el-button v-if="profile?.status === 'draft' && row.status === 'open'" size="small" @click="$router.push(`/versions/${row.version_id}/publish`)">修复</el-button>
          </template>
        </el-table-column>
      </el-table>

      <el-dialog v-model="previewVisible" :title="`样本标注框预览 · ${previewIssue?.sample_no || ''}`" width="540px">
        <BboxPreview
          v-if="previewSample"
          :sample-no="previewSample.sample_no"
          :image-path="previewSample.image_path"
          :label="previewSample.label"
          :bbox="previewSample.bbox_json"
          :is-valid="previewSample.is_valid"
          :title="`版本 ${profile?.current?.version_no || ''} 快照`"
          :highlight="previewIssue?.status === 'open' ? 'danger' : ''"
        />
        <el-alert
          v-if="previewIssue"
          :type="previewIssue.status === 'open' ? 'error' : 'info'"
          show-icon
          :closable="false"
          style="margin-top:12px"
          :title="`异常详情：${previewIssue.detail}（状态：${statuses[previewIssue.status] || previewIssue.status}）`"
        />
        <template #footer>
          <el-button @click="previewVisible = false">关闭</el-button>
          <el-button
            v-if="profile?.status === 'draft' && previewIssue?.status === 'open'"
            type="primary"
            @click="previewVisible = false; $router.push(`/versions/${previewIssue.version_id}/publish`)"
          >去修复该样本</el-button>
        </template>
      </el-dialog>

      <el-dialog v-model="batchVisible" title="批量修复并生成新版本" width="620px">
        <el-alert type="info" :closable="false" show-icon style="margin-bottom:12px"
          :title="`已选 ${selectedOpen.length} 条 open 异常，将按所选字段统一赋值，并生成一个新版本（全量快照）`" />
        <el-form label-width="110px">
          <el-form-item label="新版本号">
            <el-input v-model="batchForm.new_version_no" placeholder="如 V1.2" style="width:200px" />
          </el-form-item>
          <el-form-item label="修复字段">
            <el-select v-model="batchForm.field_name" style="width:200px">
              <el-option label="label（标签）" value="label" />
              <el-option label="image_path（图片路径）" value="image_path" />
              <el-option label="bbox_json（标注框）" value="bbox_json" />
              <el-option label="数值（numeric_value）" value="numeric_value" />
            </el-select>
          </el-form-item>
          <el-form-item label="新值">
            <el-input v-model="batchForm.new_value" placeholder="如 car / /img/fixed.jpg / [1,2,3,4]" />
          </el-form-item>
          <el-form-item label="修复说明">
            <el-input v-model="batchForm.repair_detail" placeholder="可选" />
          </el-form-item>
        </el-form>
        <template #footer>
          <el-button @click="batchVisible = false">取消</el-button>
          <el-button type="primary" :loading="batchLoading" @click="submitBatchRepair">确认修复</el-button>
        </template>
      </el-dialog>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, watch } from 'vue'
import { useRoute } from 'vue-router'
import api from '../api'
import { ElMessage } from '../plugins/services'

import QualitySummary from './QualitySummary.vue'
import BboxPreview from '../components/BboxPreview.vue'

const profile = ref(null)
const route = useRoute()
const issues = ref([])
const sampleMap = ref({})
const previewVisible = ref(false)
const previewIssue = ref(null)
const previewSample = computed(() => (previewIssue.value ? sampleMap.value[previewIssue.value.sample_no] || null : null))

const openBboxPreview = (row) => {
  previewIssue.value = row
  previewVisible.value = true
}
const loading = ref(false)
const checking = ref(false)
const levels = { high: '高', medium: '中', low: '低' }
const statuses = { open: '待处理', repaired: '已修复', waived: '已豁免' }
const severityFilter = ref('')
const statusFilter = ref('')

// 批量修复
const selectedOpen = ref([])
const batchVisible = ref(false)
const batchLoading = ref(false)
const batchForm = ref({ new_version_no: '', field_name: 'label', new_value: '', repair_detail: '' })

const onSelectionChange = (rows) => {
  selectedOpen.value = rows.filter((r) => r.status === 'open')
}

const suggestVersionNo = () => {
  const match = /^V(\d+)\.(\d+)$/.exec(profile.value.current.version_no)
  batchForm.value.new_version_no = match ? `V${match[1]}.${Number(match[2]) + 1}` : 'V1.1'
}

const openBatchRepair = () => {
  batchForm.value = { new_version_no: '', field_name: selectedOpen.value.every(i => i.detail?.startsWith('numeric_value=')) ? 'numeric_value' : 'label', new_value: '', repair_detail: '' }
  suggestVersionNo()
  batchVisible.value = true
}

const submitBatchRepair = async () => {
  if (!/^V\d+\.\d+$/.test(batchForm.value.new_version_no)) {
    ElMessage.warning('版本号格式应为 V1.2 这样的形式')
    return
  }
  if (!batchForm.value.new_value) {
    ElMessage.warning('请填写修复后的新值')
    return
  }
  batchLoading.value = true
  try {
    const res = await api.post('/repairs/batch', {
      new_version_no: batchForm.value.new_version_no,
      repair_detail: batchForm.value.repair_detail || null,
      items: selectedOpen.value.map((i) => ({
        issue_id: i.issue_id,
        field_name: batchForm.value.field_name,
        new_value: batchForm.value.new_value,
      })),
    })
    const data = res.data.data
    ElMessage.success(`已修复 ${data.repaired_count} 条异常，生成版本 ${data.new_version.version_no}`)
    batchVisible.value = false
    selectedOpen.value = []
    await fetchIssues()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '批量修复失败')
  } finally {
    batchLoading.value = false
  }
}

const formatDate = (d) => d ? new Date(d).toLocaleString('zh-CN') : '-'

const filteredIssues = computed(() => {
  return issues.value.filter(i => {
    if (severityFilter.value && i.severity !== severityFilter.value) return false
    if (statusFilter.value && i.status !== statusFilter.value) return false
    return true
  })
})

let requestId = 0
const fetchIssues = async () => {
  const id = ++requestId
  const vid = route.params.id
  loading.value = true
  selectedOpen.value = []
  try {
    const [summary, list, samplesRes] = await Promise.all([
      api.get(`/versions/${vid}/quality-profile`),
      api.get(`/issues/version/${vid}`),
      api.get(`/versions/${vid}/samples?page=1&size=200`).catch(() => ({ data: { data: { items: [] } } })),
    ])
    if (id !== requestId) return
    profile.value = summary.data.data
    issues.value = list.data.data || []
    const items = samplesRes.data?.data?.items || []
    const map = {}
    items.forEach((s) => { map[s.sample_no] = s })
    sampleMap.value = map
  } catch (e) {
    if (id !== requestId) return
    profile.value = null
    issues.value = []
    ElMessage.error(e.apiMessage || '加载质检数据失败')
  } finally {
    if (id === requestId) loading.value = false
  }
}

const runQualityCheck = async () => {
  if (!profile.value) return
  checking.value = true
  try {
    const res = await api.post(`/imports/${profile.value.dataset_id}/quality-check/${route.params.id}`)
    ElMessage.success(`质检完成，发现 ${res.data.data?.length || 0} 个未解决异常`)
    await fetchIssues()
  } catch (e) {
    ElMessage.error(e.apiMessage || '质检执行失败')
  } finally {
    checking.value = false
  }
}

watch(() => route.params.id, () => {
  profile.value = null
  issues.value = []
  batchVisible.value = false
  severityFilter.value = statusFilter.value = ''
  fetchIssues()
}, { immediate: true })
</script>

<style scoped>
.toolbar, .toolbar > div { display:flex; align-items:center; flex-wrap:wrap; gap:8px }
.toolbar { justify-content:space-between; margin-bottom:16px }
.toolbar :deep(.el-button) { margin-left:0 }
.print-table { display:none }
@media print {
  :global(.app-header), :global(.app-aside), .toolbar > div, :deep(.el-table) { display:none !important }
  :global(.app-container), :global(.app-main), :global(.el-container) { display:block !important; height:auto !important; overflow:visible !important; padding:0 !important }
  .page-card { padding:0; box-shadow:none }
  .print-table { display:table; width:100%; border-collapse:collapse; font-size:12px }
  th, td { border:1px solid #cad1db; text-align:left; padding:6px; overflow-wrap:anywhere }
  tr { break-inside:avoid }
}
</style>
