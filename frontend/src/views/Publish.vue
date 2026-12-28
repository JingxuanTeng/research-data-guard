<template>
  <div>
    <div class="page-card" v-loading="loading">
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

      <el-alert v-if="loadError" :title="loadError" type="error" :closable="false" />
      <section v-if="gate" class="readiness">
        <div class="readiness-heading">
          <div>
            <h3>发布前检查</h3>
            <p v-if="gate.status === 'draft'">
              {{ gate.blocker ? blockerText[gate.blocker] : '检查通过，可以提交发布。' }}
            </p>
            <p v-else>当前版本{{ gate.status === 'released' ? '已发布' : '已归档' }}。</p>
          </div>
          <el-tag :type="gate.status !== 'draft' ? 'info' : gate.blocker ? 'warning' : 'success'">
            {{ gate.status !== 'draft' ? '快照只读' : gate.blocker ? '待处理' : '检查通过' }}
          </el-tag>
        </div>
        <dl class="gate-facts">
          <div><dt>样本与版本记录</dt><dd>{{ gate.sample_total }} / {{ gate.sample_count }}</dd></div>
          <div><dt>已启用规则</dt><dd>{{ gate.enabled_rules }} 条</dd></div>
          <div>
            <dt>最近质检</dt>
            <dd v-if="gate.run_id">#{{ gate.run_id }} · {{ gate.checked_samples }} 条样本</dd>
            <dd v-else>暂无质检记录</dd>
          </div>
          <div><dt>未解决异常</dt><dd>{{ Math.max(gate.open_issues, gate.issue_open_count) }} 条</dd></div>
          <div><dt>已豁免</dt><dd>{{ gate.waived_issues }} 条</dd></div>
          <div><dt>转至新版本修复</dt><dd>{{ gate.repaired_issues }} 条</dd></div>
        </dl>
        <p v-if="gate.run_at" class="gate-note">质检时间 {{ formatDate(gate.run_at) }} · 得分 {{ gate.checked_score ?? '暂无' }}</p>
        <el-alert v-if="gate.status === 'draft' && gate.waived_issues"
                  type="warning" :closable="false"
                  title="当前版本存在已豁免的异常。发布审计会记录豁免数量。" />
        <div class="readiness-actions">
          <el-button v-if="gate.status === 'draft' && gate.can_check" :loading="checking"
                     :disabled="busy || !gate.sample_total || !gate.enabled_rules" @click="runCheck">
            执行质检
          </el-button>
          <el-button v-if="gate.status === 'draft' && gate.can_publish" type="primary"
                     :disabled="busy || !!gate.blocker" :loading="publishing" @click="publish">
            发布 {{ version.version_no }}
          </el-button>
          <el-button @click="router.push(`/versions/${version.version_id}/issues`)">查看异常记录</el-button>
          <el-button v-if="gate.status === 'released'" type="primary" plain
                     @click="router.push({ path: '/reviews', query: { target: version.version_id } })">
            查看关联实验复核
          </el-button>
        </div>
      </section>

      <!-- 修复区域 -->
      <div v-if="version.status === 'draft' && openIssues.length > 0" style="margin-top:24px">
        <h3 style="margin-bottom:12px">修复异常</h3>
        <el-table :data="openIssues" stripe>
          <el-table-column prop="issue_id" label="ID" width="70" />
          <el-table-column prop="sample_no" label="样本编号" width="120" />
          <el-table-column prop="severity" label="严重度" width="100" />
          <el-table-column prop="detail" label="详情" />
          <el-table-column label="操作" width="100">
            <template #default="{ row }">
              <el-button size="small" :disabled="busy || !gate?.can_check || !row.sample_no"
                         @click="openRepairDialog(row)">修复</el-button>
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
import api, { errorMessage } from '../api'
import { ElMessage } from '../plugins/services'
import BboxPreview from '../components/BboxPreview.vue'

const route = useRoute()
const router = useRouter()
const version = ref({})
const openIssues = ref([])
const sampleMap = ref({})
const publishing = ref(false)
const checking = ref(false)
const loading = ref(false)
const loadError = ref('')
const gate = ref(null)
const blockerText = {
  empty_version: '当前版本没有样本。',
  sample_count_mismatch: '实际样本数与版本记录不一致，请核查导入或恢复结果。',
  no_enabled_rules: '请先在质量治理中启用质检规则。',
  no_quality_run: '该草稿还没有质检记录。',
  sample_coverage_mismatch: '最新质检记录的样本数与当前版本不符，请重新质检。',
  open_issues: '仍有未解决异常，请修复或审核豁免。',
  source_of_repair: '当前版本仍保留修复前的样本，请审核对应的新版本。',
}

const repairDialog = ref(false)
const repairing = ref(false)
const busy = computed(() => loading.value || checking.value || publishing.value || repairing.value)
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

let request = 0
const fetchData = async () => {
  const vid = route.params.id
  const generation = ++request
  loading.value = true
  loadError.value = ''
  try {
    const [vRes, gateRes, iRes, sRes] = await Promise.all([
      api.get(`/versions/${vid}`),
      api.get(`/versions/${vid}/publish-readiness`),
      api.get(`/issues/version/${vid}?status_filter=open`),
      api.get(`/versions/${vid}/samples?page=1&size=200`).catch(() => ({ data: { data: { items: [] } } })),
    ])
    if (generation !== request) return
    version.value = vRes.data.data
    gate.value = gateRes.data.data
    openIssues.value = iRes.data.data || []
    sampleMap.value = Object.fromEntries(
      (sRes.data?.data?.items || []).map(sample => [sample.sample_no, sample])
    )
  } catch (error) {
    if (generation !== request) return
    gate.value = null
    loadError.value = errorMessage(error, '加载发布检查失败')
  } finally {
    if (generation === request) loading.value = false
  }
}

const runCheck = async () => {
  if (busy.value || !gate.value?.can_check) return
  const vid = version.value.version_id
  checking.value = true
  try {
    const { data } = await api.post(`/imports/${version.value.dataset_id}/quality-check/${vid}`)
    ElMessage.success(`质检完成，发现 ${data.data.issues.length} 条未解决异常`)
  } catch (error) {
    ElMessage.error(errorMessage(error, '质检失败'))
  } finally {
    checking.value = false
    if (Number(route.params.id) === vid) await fetchData()
  }
}

const publish = async () => {
  if (busy.value || !gate.value?.can_publish || gate.value.blocker) return
  const vid = version.value.version_id
  publishing.value = true
  try {
    const { data } = await api.post(`/versions/${vid}/publish`)
    ElMessage.success(data.data.message)
  } catch (error) {
    ElMessage.error(errorMessage(error, '发布失败'))
  } finally {
    publishing.value = false
    if (Number(route.params.id) === vid) await fetchData()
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
  gate.value = null
  sampleMap.value = {}
  openIssues.value = []
  fetchData()
}, { immediate:true })
</script>

<style scoped>
.readiness {
  border: 1px solid var(--rdg-border);
  border-radius: 12px;
  padding: 18px 20px;
}
.readiness-heading { display: flex; justify-content: space-between; gap: 10px; align-items: flex-start; }
.readiness-heading p, .gate-note { color: var(--rdg-text-muted); margin-top: 5px; }
.gate-facts {
  margin: 16px 0 10px;
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
  gap: 8px;
}
.gate-facts div { padding: 10px 12px; background: var(--rdg-surface-muted); border-radius: 8px; }
.gate-facts dt { color: var(--rdg-text-muted); font-size: 12px; }
.gate-facts dd { margin: 3px 0 0; font-weight: 600; }
.readiness :deep(.el-alert) { margin-top: 10px; }
.readiness-actions { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 16px; }
.readiness-actions .el-button { margin: 0; }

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
