<script setup>
import { onMounted, ref, watch } from 'vue'
import api, { errorMessage } from '../../api'
import { ElMessage, ElMessageBox } from '../../plugins/services'

const props = defineProps({
  dataset: { type: Object, required: true },
  refreshSeq: { type: Number, default: 0 },
})

const emit = defineEmits(['version-created'])

const RULE_TYPES = [
  { value: 'required', label: 'required 必填' },
  { value: 'unique', label: 'unique 唯一' },
  { value: 'range', label: 'range 数值范围' },
  { value: 'enum', label: 'enum 枚举' },
  { value: 'format', label: 'format 格式' },
  { value: 'json_format', label: 'json_format JSON格式' },
  { value: 'class_imbalance', label: 'class_imbalance 类别不平衡' },
  { value: 'referential_integrity', label: 'referential_integrity 引用完整性' },
]

// CSV 上传与建版
const uploading = ref(false)
const uploadError = ref('')
const precheckResult = ref(null)
const batchId = ref(null)
const versionNo = ref('')
const creating = ref(false)
const createError = ref('')
const downloading = ref(false)

// 字段与规则
const configTab = ref('rule')
const schemaList = ref([])
const ruleList = ref([])
const savingSchema = ref(false)
const savingRule = ref(false)
const schemaForm = ref({ field_name: '', field_type: 'string', allowed_values: '', requiredBool: false })
const ruleForm = ref({ rule_name: '', rule_type: 'required', field_name: '', params: '', threshold: '', severity: 'medium' })

// 规则编辑
const ruleEditVisible = ref(false)
const savingRuleEdit = ref(false)
const ruleEditForm = ref({
  rule_id: 0, rule_name: '', rule_type: 'required', field_name: '',
  params: '', severity: 'medium', enabled: 1, threshold: '',
})

// 批次追踪
const batches = ref([])
const batchLoading = ref(false)
const batchStatus = ref('')
const downloadingBatchId = ref(null)

const formatDate = (d) => (d ? new Date(String(d).replace(' ', 'T')).toLocaleString('zh-CN') : '-')
const statusTag = (s) => (s === 'imported' ? 'success' : s === 'checked' ? 'warning' : s === 'failed' ? 'danger' : 'info')

async function handleUpload({ file }) {
  uploading.value = true
  uploadError.value = ''
  createError.value = ''
  precheckResult.value = null
  batchId.value = null
  const fd = new FormData()
  fd.append('file', file)
  try {
    const res = await api.post(`/imports/${props.dataset.dataset_id}/upload`, fd, {
      headers: { 'Content-Type': 'multipart/form-data' },
    })
    const d = res.data.data
    precheckResult.value = d.precheck
    batchId.value = d.batch?.batch_id || null
    ElMessage.success(`CSV 预检完成：共 ${d.precheck.total_rows} 行，发现 ${d.precheck.issues.length} 条异常`)
    await fetchBatches()
  } catch (e) {
    uploadError.value = errorMessage(e, 'CSV 上传或预检失败')
  } finally {
    uploading.value = false
  }
}

async function createVersion() {
  if (!batchId.value) return
  if (!/^V\d+\.\d+$/.test(versionNo.value.trim())) {
    createError.value = '版本号格式应为 V1.3 这样的形式'
    return
  }
  creating.value = true
  createError.value = ''
  try {
    const res = await api.post(`/imports/${props.dataset.dataset_id}/create-version`, null, {
      params: { batch_id: batchId.value, version_no: versionNo.value.trim() },
    })
    const vid = res.data.data?.version_id
    ElMessage.success(`草稿版本 ${versionNo.value.trim()} 已创建，正在跳转体检`)
    versionNo.value = ''
    batchId.value = null
    precheckResult.value = null
    await fetchBatches()
    emit('version-created', vid)
  } catch (e) {
    createError.value = errorMessage(e, '创建版本失败')
  } finally {
    creating.value = false
  }
}

async function downloadIssues(bid) {
  const id = bid || batchId.value
  if (!id) return
  downloading.value = !bid
  downloadingBatchId.value = bid || null
  try {
    const res = await api.get(`/imports/${props.dataset.dataset_id}/batches/${id}/issues-export`, {
      responseType: 'blob',
    })
    const url = URL.createObjectURL(res.data)
    const a = document.createElement('a')
    a.href = url
    a.download = `batch-${id}-issues.csv`
    a.click()
    URL.revokeObjectURL(url)
  } catch (e) {
    ElMessage.error(errorMessage(e, '导出预检异常失败'))
  } finally {
    downloading.value = false
    downloadingBatchId.value = null
  }
}

async function loadConfig() {
  try {
    const [sRes, rRes] = await Promise.all([
      api.get(`/datasets/${props.dataset.dataset_id}/schema`),
      api.get(`/datasets/${props.dataset.dataset_id}/rules`),
    ])
    schemaList.value = sRes.data.data || []
    ruleList.value = rRes.data.data || []
  } catch {
    /* 忽略 */
  }
}

async function fetchBatches() {
  batchLoading.value = true
  try {
    const params = batchStatus.value ? { status: batchStatus.value } : undefined
    const res = await api.get(`/imports/${props.dataset.dataset_id}/batches`, { params })
    batches.value = res.data.data || []
  } catch {
    batches.value = []
  } finally {
    batchLoading.value = false
  }
}

async function addSchema() {
  if (!schemaForm.value.field_name.trim()) return ElMessage.warning('请填写字段名')
  savingSchema.value = true
  try {
    await api.post(`/datasets/${props.dataset.dataset_id}/schema`, {
      field_name: schemaForm.value.field_name.trim(),
      field_type: schemaForm.value.field_type,
      required: schemaForm.value.requiredBool ? 1 : 0,
      allowed_values: schemaForm.value.allowed_values || null,
    })
    schemaForm.value = { field_name: '', field_type: 'string', allowed_values: '', requiredBool: false }
    ElMessage.success('字段已新增')
    await loadConfig()
  } catch (e) {
    ElMessage.error(errorMessage(e, '新增字段失败'))
  } finally {
    savingSchema.value = false
  }
}

async function removeSchema(row) {
  try {
    await ElMessageBox.confirm(`确认删除字段 ${row.field_name}？`, '确认删除', { type: 'warning' })
    await api.delete(`/datasets/${props.dataset.dataset_id}/schema/${row.schema_id}`)
    ElMessage.success('字段已删除')
    await loadConfig()
  } catch (e) {
    if (e !== 'cancel' && e !== 'close') ElMessage.error(errorMessage(e, '删除失败'))
  }
}

async function addRule() {
  if (!ruleForm.value.rule_name.trim() || !ruleForm.value.field_name.trim()) {
    return ElMessage.warning('请填写规则名与作用字段')
  }
  savingRule.value = true
  try {
    await api.post(`/datasets/${props.dataset.dataset_id}/rules`, {
      rule_name: ruleForm.value.rule_name.trim(),
      rule_type: ruleForm.value.rule_type,
      field_name: ruleForm.value.field_name.trim(),
      params: ruleForm.value.params || null,
      threshold: ruleForm.value.threshold || null,
      severity: ruleForm.value.severity,
    })
    ruleForm.value = { rule_name: '', rule_type: 'required', field_name: '', params: '', threshold: '', severity: 'medium' }
    ElMessage.success('质检规则已新增')
    await loadConfig()
  } catch (e) {
    ElMessage.error(errorMessage(e, '新增规则失败'))
  } finally {
    savingRule.value = false
  }
}

function openRuleEdit(row) {
  ruleEditForm.value = {
    rule_id: row.rule_id,
    rule_name: row.rule_name,
    rule_type: row.rule_type,
    field_name: row.field_name,
    params: row.params || '',
    severity: row.severity,
    enabled: Number(row.enabled ?? 1),
    threshold: row.threshold || '',
  }
  ruleEditVisible.value = true
}

async function saveRuleEdit() {
  savingRuleEdit.value = true
  try {
    await api.put(`/datasets/${props.dataset.dataset_id}/rules/${ruleEditForm.value.rule_id}`, {
      rule_name: ruleEditForm.value.rule_name,
      rule_type: ruleEditForm.value.rule_type,
      field_name: ruleEditForm.value.field_name,
      params: ruleEditForm.value.params || null,
      severity: ruleEditForm.value.severity,
      enabled: ruleEditForm.value.enabled,
      threshold: ruleEditForm.value.threshold || null,
    })
    ruleEditVisible.value = false
    ElMessage.success('规则已更新')
    await loadConfig()
  } catch (e) {
    ElMessage.error(errorMessage(e, '更新规则失败'))
  } finally {
    savingRuleEdit.value = false
  }
}

async function toggleRule(row) {
  const nextVal = Number(row.enabled) === 1 ? 0 : 1
  try {
    await api.put(`/datasets/${props.dataset.dataset_id}/rules/${row.rule_id}`, { enabled: nextVal })
    ElMessage.success(nextVal === 1 ? '规则已启用' : '规则已停用')
    await loadConfig()
  } catch (e) {
    ElMessage.error(errorMessage(e, '切换规则状态失败'))
  }
}

async function removeRule(row) {
  try {
    await ElMessageBox.confirm(`确认删除规则「${row.rule_name}」？`, '确认删除', { type: 'warning' })
    await api.delete(`/datasets/${props.dataset.dataset_id}/rules/${row.rule_id}`)
    ElMessage.success('规则已删除')
    await loadConfig()
  } catch (e) {
    if (e !== 'cancel' && e !== 'close') ElMessage.error(errorMessage(e, '删除失败'))
  }
}

watch(
  () => [props.dataset.dataset_id, props.refreshSeq],
  () => {
    loadConfig()
    fetchBatches()
  },
)

onMounted(() => {
  loadConfig()
  fetchBatches()
})
</script>

<template>
  <div class="wi-wrap">
    <!-- 1. CSV 上传与快速建版 -->
    <div class="wi-panel">
      <h4>上传 CSV 数据并自动预检</h4>
      <p class="wi-sub">
        必需表头：<code>sample_no, image_path, label, bbox_json</code>，可选数值列：<code>numeric_value</code>（UTF-8 编码）。
      </p>
      <el-upload
        drag
        :auto-upload="true"
        :show-file-list="false"
        accept=".csv"
        :http-request="handleUpload"
        :disabled="uploading || creating"
      >
        <el-icon class="el-icon--upload"><UploadFilled /></el-icon>
        <div class="el-upload__text">将 CSV 文件拖到这里，或 <em>点击选择文件</em></div>
      </el-upload>
      <div v-if="uploading" class="wi-sub" style="margin-top:8px">正在上传并按当前规则预检…</div>
      <el-alert v-if="uploadError" :title="uploadError" type="error" show-icon :closable="false" style="margin-top:10px" />

      <div v-if="precheckResult" class="wi-precheck">
        <div class="wi-pre-head">
          <div>
            <strong>预检结果：共 {{ precheckResult.total_rows }} 行，检出 {{ precheckResult.issues.length }} 条异常</strong>
            <el-tag :type="precheckResult.valid ? 'success' : 'warning'" size="small" style="margin-left:8px">
              {{ precheckResult.valid ? '全部通过' : '存在预检异常' }}
            </el-tag>
          </div>
          <el-button size="small" plain :loading="downloading" @click="downloadIssues()">下载异常 CSV</el-button>
        </div>

        <el-table v-if="precheckResult.issues.length" :data="precheckResult.issues" size="small" stripe style="margin:10px 0">
          <el-table-column prop="sample_no" label="样本编号" width="110" />
          <el-table-column prop="severity" label="严重度" width="90" />
          <el-table-column prop="detail" label="预检详情" />
        </el-table>

        <div v-if="batchId" class="wi-create-ver">
          <span>固化为草稿版本并进入体检：</span>
          <el-input v-model="versionNo" placeholder="版本号，如 V1.3" size="small" style="width:160px" />
          <el-button size="small" type="primary" :loading="creating" @click="createVersion">生成草稿版本</el-button>
        </div>
        <el-alert v-if="createError" :title="createError" type="error" show-icon :closable="false" style="margin-top:8px" />
      </div>
    </div>

    <!-- 2. 字段字典与 8 类质检规则 -->
    <div class="wi-panel">
      <h4>字段字典与质检规则</h4>
      <el-tabs v-model="configTab">
        <el-tab-pane :label="`质检规则（${ruleList.length}）`" name="rule">
          <div class="wi-inline-form">
            <el-input v-model="ruleForm.rule_name" placeholder="规则名" size="small" style="width:150px" />
            <el-select v-model="ruleForm.rule_type" size="small" style="width:170px">
              <el-option v-for="rt in RULE_TYPES" :key="rt.value" :label="rt.label" :value="rt.value" />
            </el-select>
            <el-input v-model="ruleForm.field_name" placeholder="作用字段" size="small" style="width:120px" />
            <el-input v-model="ruleForm.params" placeholder='参数 JSON' size="small" style="width:180px" />
            <el-input v-model="ruleForm.threshold" placeholder="阈值" size="small" style="width:90px" />
            <el-select v-model="ruleForm.severity" size="small" style="width:96px">
              <el-option label="high" value="high" />
              <el-option label="medium" value="medium" />
              <el-option label="low" value="low" />
            </el-select>
            <el-button size="small" type="primary" :loading="savingRule" @click="addRule">新增规则</el-button>
          </div>
          <el-table :data="ruleList" size="small" stripe>
            <el-table-column prop="rule_name" label="规则名" min-width="130" />
            <el-table-column prop="rule_type" label="类型" width="150" />
            <el-table-column prop="field_name" label="字段" width="110" />
            <el-table-column prop="params" label="参数" min-width="140" show-overflow-tooltip>
              <template #default="{ row }">{{ row.params || '-' }}</template>
            </el-table-column>
            <el-table-column prop="threshold" label="阈值" width="76">
              <template #default="{ row }">{{ row.threshold || '-' }}</template>
            </el-table-column>
            <el-table-column label="启用" width="78">
              <template #default="{ row }">
                <el-tag :type="Number(row.enabled) === 1 ? 'success' : 'info'" size="small" effect="plain">
                  {{ Number(row.enabled) === 1 ? '启用' : '停用' }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="170">
              <template #default="{ row }">
                <el-button size="small" link type="primary" @click="openRuleEdit(row)">编辑</el-button>
                <el-button size="small" link :type="Number(row.enabled) === 1 ? 'warning' : 'success'" @click="toggleRule(row)">
                  {{ Number(row.enabled) === 1 ? '停用' : '启用' }}
                </el-button>
                <el-button size="small" link type="danger" @click="removeRule(row)">删除</el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>

        <el-tab-pane :label="`字段字典（${schemaList.length}）`" name="schema">
          <div class="wi-inline-form">
            <el-input v-model="schemaForm.field_name" placeholder="字段名，如 label" size="small" style="width:160px" />
            <el-select v-model="schemaForm.field_type" size="small" style="width:120px">
              <el-option label="string" value="string" />
              <el-option label="number" value="number" />
              <el-option label="json" value="json" />
              <el-option label="label" value="label" />
            </el-select>
            <el-input v-model="schemaForm.allowed_values" placeholder="合法值，逗号分隔" size="small" style="width:240px" />
            <el-checkbox v-model="schemaForm.requiredBool">必填</el-checkbox>
            <el-button size="small" type="primary" :loading="savingSchema" @click="addSchema">新增字段</el-button>
          </div>
          <el-table :data="schemaList" size="small" stripe>
            <el-table-column prop="field_name" label="字段名" width="140" />
            <el-table-column prop="field_type" label="类型" width="100" />
            <el-table-column label="必填" width="76">
              <template #default="{ row }">
                <el-tag v-if="row.required" type="danger" size="small">必填</el-tag>
                <span v-else>-</span>
              </template>
            </el-table-column>
            <el-table-column prop="allowed_values" label="合法值字典" />
            <el-table-column label="操作" width="80">
              <template #default="{ row }">
                <el-button size="small" link type="danger" @click="removeSchema(row)">删除</el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>
      </el-tabs>
    </div>

    <!-- 3. 历史导入批次 -->
    <div class="wi-panel">
      <div class="wi-pre-head" style="margin-bottom:10px">
        <h4 style="margin:0">历史导入批次（{{ batches.length }}）</h4>
        <div style="display:flex;gap:8px;align-items:center">
          <el-select v-model="batchStatus" placeholder="状态过滤" clearable size="small" style="width:140px" @change="fetchBatches">
            <el-option label="全部" value="" />
            <el-option label="imported" value="imported" />
            <el-option label="checked" value="checked" />
            <el-option label="failed" value="failed" />
          </el-select>
          <el-button size="small" :loading="batchLoading" @click="fetchBatches">刷新</el-button>
        </div>
      </div>
      <el-table :data="batches" v-loading="batchLoading" size="small" stripe>
        <el-table-column prop="batch_id" label="批次ID" width="80" />
        <el-table-column label="状态" width="110">
          <template #default="{ row }">
            <el-tag :type="statusTag(row.status)" size="small">{{ row.status }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="record_count" label="行数" width="80" align="right" />
        <el-table-column prop="issue_count" label="预检异常" width="90" align="right" />
        <el-table-column prop="operator_name" label="操作人" width="120" />
        <el-table-column label="时间" min-width="160">
          <template #default="{ row }">{{ formatDate(row.created_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="130">
          <template #default="{ row }">
            <el-button
              size="small"
              link
              type="primary"
              :loading="downloadingBatchId === row.batch_id"
              @click="downloadIssues(row.batch_id)"
            >
              下载异常 CSV
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <!-- 编辑规则弹窗 -->
    <el-dialog v-model="ruleEditVisible" :title="`编辑规则 #${ruleEditForm.rule_id}`" width="540px">
      <el-form label-width="90px">
        <el-form-item label="规则名"><el-input v-model="ruleEditForm.rule_name" /></el-form-item>
        <el-form-item label="规则类型">
          <el-select v-model="ruleEditForm.rule_type" style="width:100%">
            <el-option v-for="rt in RULE_TYPES" :key="rt.value" :label="rt.label" :value="rt.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="作用字段"><el-input v-model="ruleEditForm.field_name" /></el-form-item>
        <el-form-item label="参数 JSON"><el-input v-model="ruleEditForm.params" /></el-form-item>
        <el-form-item label="阈值"><el-input v-model="ruleEditForm.threshold" /></el-form-item>
        <el-form-item label="严重度">
          <el-select v-model="ruleEditForm.severity" style="width:100%">
            <el-option label="high" value="high" />
            <el-option label="medium" value="medium" />
            <el-option label="low" value="low" />
          </el-select>
        </el-form-item>
        <el-form-item label="状态">
          <el-select v-model="ruleEditForm.enabled" style="width:100%">
            <el-option label="启用 (1)" :value="1" />
            <el-option label="停用 (0)" :value="0" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="ruleEditVisible = false">取消</el-button>
        <el-button type="primary" :loading="savingRuleEdit" @click="saveRuleEdit">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.wi-wrap {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.wi-panel {
  border: 1px solid var(--line);
  border-radius: 12px;
  padding: 16px;
  background: #ffffff;
}
.wi-panel h4 {
  margin: 0 0 8px;
  font-size: 15px;
}
.wi-sub {
  margin: 0 0 12px;
  font-size: 12.5px;
  color: var(--muted);
}
.wi-precheck {
  margin-top: 14px;
  padding-top: 12px;
  border-top: 1px solid var(--line);
}
.wi-pre-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}
.wi-create-ver {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin-top: 10px;
  font-size: 13px;
}
.wi-inline-form {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  align-items: center;
  margin-bottom: 12px;
}
</style>
