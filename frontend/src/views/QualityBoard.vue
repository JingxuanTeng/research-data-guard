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
          <el-button type="warning" :disabled="selectedOpen.length === 0" @click="openBatchRepair">
            批量修复（{{ selectedOpen.length }}）
          </el-button>
          <el-button type="primary" @click="runQualityCheck" :loading="checking">执行质检</el-button>
        </div>
      </div>

      <el-table :data="filteredIssues" v-loading="loading" stripe @selection-change="onSelectionChange">
        <el-table-column type="selection" width="48" :selectable="(row) => row.status === 'open'" />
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
import { ref, computed, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import api from '../api'
import { ElMessage } from '../plugins/services'

const route = useRoute()
const issues = ref([])
const loading = ref(false)
const checking = ref(false)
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
  const nums = issues.value
    .map((i) => i.version_id)
  // 基于当前版本号推导次版本号
  api.get(`/versions/${route.params.id}`).then((res) => {
    const vn = res.data.data?.version_no || 'V1.0'
    const m = /^V(\d+)\.(\d+)$/.exec(vn)
    batchForm.value.new_version_no = m ? `V${m[1]}.${Number(m[2]) + 1}` : 'V1.1'
  }).catch(() => { batchForm.value.new_version_no = 'V1.1' })
}

const openBatchRepair = () => {
  batchForm.value = { new_version_no: '', field_name: 'label', new_value: '', repair_detail: '' }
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
