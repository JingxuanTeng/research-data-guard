<template>
  <div>
    <div class="page-card">
      <h2>修复与发布</h2>
      <el-descriptions :column="2" border style="margin-bottom:24px">
        <el-descriptions-item label="版本号">{{ version.version_no }}</el-descriptions-item>
        <el-descriptions-item label="状态">
          <el-tag :type="version.status === 'released' ? 'success' : 'warning'">{{ version.status }}</el-tag>
        </el-descriptions-item>
        <el-descriptions-item label="样本数">{{ version.sample_count }}</el-descriptions-item>
        <el-descriptions-item label="Open异常">
          <span :style="{ color: version.issue_open_count > 0 ? 'var(--rdg-danger)' : 'var(--rdg-success)', fontWeight: 600 }">
            {{ version.issue_open_count }}
          </span>
        </el-descriptions-item>
      </el-descriptions>

      <!-- 发布前检查清单 -->
      <div v-if="version.status === 'draft'">
        <h3 style="margin-bottom:12px">发布前检查清单</h3>
        <el-alert
          v-if="version.issue_open_count > 0"
          title="存在未解决的open异常，无法发布"
          type="error"
          show-icon
          :closable="false"
          style="margin-bottom:12px"
        />
        <el-alert
          v-if="version.issue_open_count === 0"
          title="当前没有未解决的异常。请确认已执行质检后再发布。"
          type="success"
          show-icon
          :closable="false"
          style="margin-bottom:12px"
        />
        <el-button
          type="success"
          size="large"
          :disabled="version.issue_open_count > 0"
          :loading="publishing"
          @click="publish"
        >
          发布版本 {{ version.version_no }}
        </el-button>
      </div>

      <!-- 修复区域 -->
      <div v-if="openIssues.length > 0" style="margin-top:24px">
        <h3 style="margin-bottom:12px">修复异常</h3>
        <el-table :data="openIssues" stripe>
          <el-table-column prop="issue_id" label="ID" width="70" />
          <el-table-column prop="sample_no" label="样本编号" width="120" />
          <el-table-column prop="severity" label="严重度" width="100" />
          <el-table-column prop="detail" label="详情" />
          <el-table-column label="操作" width="100">
            <template #default="{ row }">
              <el-button size="small" @click="openRepairDialog(row)">修复</el-button>
            </template>
          </el-table-column>
        </el-table>
      </div>
    </div>

    <!-- 修复对话框（含修复前后实时标注框预览） -->
    <el-dialog v-model="repairDialog" title="修复异常并派生新版本" width="min(720px, 94vw)">
      <el-form :model="repairForm" label-width="100px">
        <el-form-item label="新版本号">
          <el-input v-model="repairForm.new_version_no" placeholder="如 V1.3" />
        </el-form-item>
        <el-form-item label="字段">
          <el-select v-model="repairForm.field_name" style="width:100%">
            <el-option label="label" value="label" />
            <el-option label="sample_no" value="sample_no" />
            <el-option label="image_path" value="image_path" />
            <el-option label="bbox_json" value="bbox_json" />
            <el-option label="数值（numeric_value）" value="numeric_value" />
          </el-select>
        </el-form-item>
        <el-form-item label="新值">
          <el-input v-model="repairForm.new_value" placeholder="修复后的值（输入时下方标注框将实时联动预览）" />
        </el-form-item>
        <el-form-item label="修复说明">
          <el-input v-model="repairForm.repair_detail" type="textarea" placeholder="修复说明" />
        </el-form-item>
      </el-form>

      <div v-if="currentRepairSample" class="repair-preview-grid">
        <BboxPreview
          :sample-no="currentRepairSample.sample_no"
          :image-path="currentRepairSample.image_path"
          :label="currentRepairSample.label"
          :bbox="currentRepairSample.bbox_json"
          :is-valid="currentRepairSample.is_valid"
          title="修复前（当前草稿）"
          highlight="danger"
        />
        <BboxPreview
          :sample-no="previewAfterSample.sample_no"
          :image-path="previewAfterSample.image_path"
          :label="previewAfterSample.label"
          :bbox="previewAfterSample.bbox_json"
          :is-valid="1"
          title="修复后实时预览"
          highlight="success"
        />
      </div>

      <template #footer>
        <el-button @click="repairDialog = false">取消</el-button>
        <el-button type="primary" @click="doRepair" :loading="repairing">执行修复</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, computed, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api from '../api'
import { ElMessage } from '../plugins/services'
import BboxPreview from '../components/BboxPreview.vue'

const route = useRoute()
const router = useRouter()
const version = ref({})
const openIssues = ref([])
const sampleMap = ref({})
const publishing = ref(false)
const repairDialog = ref(false)
const repairing = ref(false)
const repairForm = ref({
  issue_id: 0, new_version_no: '', sample_no: '',
  field_name: 'label', new_value: '', repair_detail: '',
})

const currentRepairSample = computed(() => sampleMap.value[repairForm.value.sample_no] || null)
const previewAfterSample = computed(() => {
  const base = currentRepairSample.value || {}
  const next = { ...base }
  if (repairForm.value.new_value) {
    next[repairForm.value.field_name] = repairForm.value.new_value
  }
  return next
})

const formatDate = (d) => d ? new Date(d).toLocaleString('zh-CN') : '-'

const fetchData = async () => {
  const vid = route.params.id
  try {
    const [vRes, iRes, sRes] = await Promise.all([
      api.get(`/versions/${vid}`),
      api.get(`/issues/version/${vid}?status_filter=open`),
      api.get(`/versions/${vid}/samples?page=1&size=200`).catch(() => ({ data: { data: { items: [] } } })),
    ])
    version.value = vRes.data.data || {}
    openIssues.value = iRes.data.data || []
    const items = sRes.data?.data?.items || []
    const map = {}
    items.forEach((s) => { map[s.sample_no] = s })
    sampleMap.value = map
  } catch (e) {
    ElMessage.error('加载版本信息失败')
  }
}

const publish = async () => {
  publishing.value = true
  try {
    const res = await api.post(`/versions/${route.params.id}/publish`)
    if (res.data.code === 0) {
      ElMessage.success(res.data.data.message)
      fetchData()
    } else {
      ElMessage.error(res.data.message)
    }
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '发布失败')
  } finally {
    publishing.value = false
  }
}

const openRepairDialog = (issue) => {
  repairForm.value = {
    issue_id: issue.issue_id,
    new_version_no: '',
    sample_no: issue.sample_no,
    field_name: issue.detail?.startsWith('numeric_value=') ? 'numeric_value' : 'label',
    new_value: '',
    repair_detail: '',
  }
  repairDialog.value = true
}

const doRepair = async () => {
  if (!/^V\d+\.\d+$/.test(repairForm.value.new_version_no)) {
    return ElMessage.warning('版本号格式应为 V1.2 这样的形式')
  }
  repairing.value = true
  try {
    const res = await api.post('/repairs', repairForm.value)
    if (res.data.code === 0) {
      ElMessage.success('修复成功，已创建新版本')
      repairDialog.value = false
      router.push(`/versions/${res.data.data.new_version.version_id}/publish`)
    }
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '修复失败')
  } finally {
    repairing.value = false
  }
}

watch(() => route.params.id, () => {
  version.value = {}
  openIssues.value = []
  fetchData()
}, { immediate:true })
</script>

<style scoped>
.repair-preview-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  margin-top: 8px;
}

@media (max-width: 680px) {
  .repair-preview-grid {
    grid-template-columns: 1fr;
  }
}
</style>
