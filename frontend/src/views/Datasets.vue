<template>
  <div>
    <div class="page-card">
      <h2>数据集管理</h2>
      <el-table :data="datasets" v-loading="loading" stripe>
        <el-table-column prop="dataset_id" label="ID" width="80" />
        <el-table-column prop="name" label="名称" />
        <el-table-column prop="description" label="描述" />
        <el-table-column prop="project_id" label="项目ID" width="100" />
        <el-table-column label="操作" width="360">
          <template #default="{ row }">
            <el-button size="small" type="primary" @click="$router.push(`/datasets/${row.dataset_id}/import`)">导入数据</el-button>
            <el-button size="small" @click="$router.push(`/datasets/${row.dataset_id}/versions`)">版本时间线</el-button>
            <el-button size="small" @click="openConfig(row)">字段与规则</el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <el-dialog v-model="configVisible" :title="`字段与质检规则 · ${currentDataset?.name || ''}`" width="900px">
      <el-tabs v-model="configTab">
        <el-tab-pane label="字段字典" name="schema">
          <div style="display:flex;gap:8px;margin-bottom:12px;flex-wrap:wrap">
            <el-input v-model="schemaForm.field_name" placeholder="字段名，如 label" style="width:180px" />
            <el-select v-model="schemaForm.field_type" style="width:130px">
              <el-option label="string" value="string" />
              <el-option label="number" value="number" />
              <el-option label="json" value="json" />
              <el-option label="label" value="label" />
            </el-select>
            <el-input v-model="schemaForm.allowed_values" placeholder="合法值，逗号分隔（仅 label 用）" style="width:280px" />
            <el-checkbox v-model="schemaForm.requiredBool">必填</el-checkbox>
            <el-button type="primary" :loading="savingSchema" @click="addSchema">新增字段</el-button>
          </div>
          <el-table :data="schemaList" size="small" stripe>
            <el-table-column prop="field_name" label="字段名" width="140" />
            <el-table-column prop="field_type" label="类型" width="110" />
            <el-table-column label="必填" width="80">
              <template #default="{ row }">
                <el-tag v-if="row.required" type="danger" size="small">必填</el-tag>
                <span v-else style="color:#999">-</span>
              </template>
            </el-table-column>
            <el-table-column prop="allowed_values" label="合法值" />
            <el-table-column label="操作" width="90">
              <template #default="{ row }">
                <el-button size="small" type="danger" link @click="removeSchema(row)">删除</el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>

        <el-tab-pane label="质检规则" name="rule">
          <div style="display:flex;gap:8px;margin-bottom:12px;flex-wrap:wrap">
            <el-input v-model="ruleForm.rule_name" placeholder="规则名，如 label必填" style="width:180px" />
            <el-select v-model="ruleForm.rule_type" style="width:130px">
              <el-option label="required" value="required" />
              <el-option label="unique" value="unique" />
              <el-option label="enum" value="enum" />
              <el-option label="range" value="range" />
              <el-option label="format" value="format" />
            </el-select>
            <el-input v-model="ruleForm.field_name" placeholder="作用字段" style="width:140px" />
            <el-select v-model="ruleForm.severity" style="width:120px">
              <el-option label="high" value="high" />
              <el-option label="medium" value="medium" />
              <el-option label="low" value="low" />
            </el-select>
            <el-button type="primary" :loading="savingRule" @click="addRule">新增规则</el-button>
          </div>
          <el-table :data="ruleList" size="small" stripe>
            <el-table-column prop="rule_id" label="ID" width="70" />
            <el-table-column prop="rule_name" label="规则名" />
            <el-table-column prop="rule_type" label="类型" width="110" />
            <el-table-column prop="field_name" label="字段" width="120" />
            <el-table-column prop="severity" label="严重度" width="100">
              <template #default="{ row }">
                <el-tag :type="row.severity === 'high' ? 'danger' : row.severity === 'medium' ? 'warning' : 'info'" size="small">
                  {{ row.severity }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="90">
              <template #default="{ row }">
                <el-button size="small" type="danger" link @click="removeRule(row)">删除</el-button>
              </template>
            </el-table-column>
          </el-table>
          <el-alert type="info" :closable="false" show-icon style="margin-top:12px"
            title="format 规则支持检查 image_path 的图片后缀。上传 CSV 时也可用 format 规则检查 bbox_json，必需字段在参数 JSON 的 keys 中配置。" />
        </el-tab-pane>
      </el-tabs>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import api from '../api'
import { ElMessage, ElMessageBox } from 'element-plus'

const datasets = ref([])
const loading = ref(false)

const configVisible = ref(false)
const configTab = ref('schema')
const currentDataset = ref(null)
const schemaList = ref([])
const ruleList = ref([])
const savingSchema = ref(false)
const savingRule = ref(false)

const schemaForm = ref({ field_name: '', field_type: 'string', allowed_values: '', requiredBool: false })
const ruleForm = ref({ rule_name: '', rule_type: 'required', field_name: '', severity: 'medium' })

const fetch = async () => {
  loading.value = true
  try {
    const res = await api.get('/datasets')
    datasets.value = res.data.data || []
  } catch (e) {
    ElMessage.error('加载数据集失败')
  } finally {
    loading.value = false
  }
}

const loadConfig = async () => {
  const id = currentDataset.value.dataset_id
  try {
    const [s, r] = await Promise.all([
      api.get(`/datasets/${id}/schema`),
      api.get(`/datasets/${id}/rules`),
    ])
    schemaList.value = s.data.data || []
    ruleList.value = r.data.data || []
  } catch (e) {
    ElMessage.error('加载字段/规则失败')
  }
}

const openConfig = (row) => {
  currentDataset.value = row
  configTab.value = 'schema'
  schemaForm.value = { field_name: '', field_type: 'string', allowed_values: '', requiredBool: false }
  ruleForm.value = { rule_name: '', rule_type: 'required', field_name: '', severity: 'medium' }
  configVisible.value = true
  loadConfig()
}

const addSchema = async () => {
  if (!schemaForm.value.field_name.trim()) {
    ElMessage.warning('请填写字段名')
    return
  }
  savingSchema.value = true
  try {
    await api.post(`/datasets/${currentDataset.value.dataset_id}/schema`, {
      field_name: schemaForm.value.field_name.trim(),
      field_type: schemaForm.value.field_type,
      required: schemaForm.value.requiredBool ? 1 : 0,
      allowed_values: schemaForm.value.allowed_values || null,
    })
    ElMessage.success('字段已新增')
    schemaForm.value = { field_name: '', field_type: 'string', allowed_values: '', requiredBool: false }
    await loadConfig()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '新增字段失败')
  } finally {
    savingSchema.value = false
  }
}

const removeSchema = async (row) => {
  try {
    await ElMessageBox.confirm(`确认删除字段 ${row.field_name}？`, '提示', { type: 'warning' })
  } catch (e) { return }
  try {
    await api.delete(`/datasets/${currentDataset.value.dataset_id}/schema/${row.schema_id}`)
    ElMessage.success('已删除')
    await loadConfig()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '删除失败')
  }
}

const addRule = async () => {
  if (!ruleForm.value.rule_name.trim() || !ruleForm.value.field_name.trim()) {
    ElMessage.warning('请填写规则名与作用字段')
    return
  }
  savingRule.value = true
  try {
    await api.post(`/datasets/${currentDataset.value.dataset_id}/rules`, {
      dataset_id: currentDataset.value.dataset_id,
      rule_name: ruleForm.value.rule_name.trim(),
      rule_type: ruleForm.value.rule_type,
      field_name: ruleForm.value.field_name.trim(),
      severity: ruleForm.value.severity,
    })
    ElMessage.success('规则已新增')
    ruleForm.value = { rule_name: '', rule_type: 'required', field_name: '', severity: 'medium' }
    await loadConfig()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '新增规则失败')
  } finally {
    savingRule.value = false
  }
}

const removeRule = async (row) => {
  try {
    await ElMessageBox.confirm(`确认删除规则 ${row.rule_name}？`, '提示', { type: 'warning' })
  } catch (e) { return }
  try {
    await api.delete(`/datasets/${currentDataset.value.dataset_id}/rules/${row.rule_id}`)
    ElMessage.success('已删除')
    await loadConfig()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '删除失败')
  }
}

onMounted(fetch)
</script>
