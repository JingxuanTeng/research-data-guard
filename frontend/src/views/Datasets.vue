<template>
  <div>
    <div class="asset-head">
      <h2>数据资产</h2>
      <el-input v-model="filter" placeholder="搜索数据集" clearable style="width:220px"/>
    </div>
    <section v-loading="loading" class="assets">
      <article class="paper asset" v-for="d in filtered" :key="d.dataset_id">
        <header>
          <div class="asset-icon"><Glyph name="datasets" :size="26"/></div>
          <div><h3>{{ d.name }}</h3><small>数据集 #{{ d.dataset_id }} · 项目 #{{d.project_id}}</small></div>
        </header>
        <p>{{ d.description || '暂无描述' }}</p>
        <footer>
          <router-link class="action" :to="'/datasets/'+d.dataset_id+'/import'"><Glyph name="upload" :size="16"/>导入数据</router-link>
          <router-link :to="'/datasets/'+d.dataset_id+'/versions'">版本时间线</router-link>
          <router-link :to="'/datasets/'+d.dataset_id+'/batches'">批次追踪</router-link>
          <button @click="openConfig(d)">字段与规则</button>
        </footer>
      </article>
      <el-empty class="paper" v-if="!loading && !filtered.length" :description="filter ? '没有匹配的数据集' : '暂无数据集'"/>
    </section>

    <el-dialog v-model="configVisible" :title="`字段与质检规则 · ${currentDataset?.name || ''}`" width="960px">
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
          <div style="display:flex;gap:8px;margin-bottom:12px;flex-wrap:wrap;align-items:center">
            <el-input v-model="ruleForm.rule_name" placeholder="规则名，如 label必填" style="width:170px" />
            <el-select v-model="ruleForm.rule_type" placeholder="规则类型" style="width:190px">
              <el-option v-for="rt in RULE_TYPES" :key="rt.value" :label="rt.label" :value="rt.value" />
            </el-select>
            <el-input v-model="ruleForm.field_name" placeholder="作用字段" style="width:130px" />
            <el-input v-model="ruleForm.params" placeholder='参数 JSON（如 {"min":0,"max":1}）' style="width:210px" />
            <el-input v-model="ruleForm.threshold" placeholder="阈值（如 5）" style="width:120px" />
            <el-select v-model="ruleForm.severity" style="width:110px">
              <el-option label="high" value="high" />
              <el-option label="medium" value="medium" />
              <el-option label="low" value="low" />
            </el-select>
            <el-button type="primary" :loading="savingRule" @click="addRule">新增规则</el-button>
          </div>
          <el-table :data="ruleList" size="small" stripe>
            <el-table-column prop="rule_id" label="ID" width="60" />
            <el-table-column prop="rule_name" label="规则名" width="140" show-overflow-tooltip />
            <el-table-column prop="rule_type" label="类型" width="160" />
            <el-table-column prop="field_name" label="字段" width="110" />
            <el-table-column prop="params" label="参数" min-width="160" show-overflow-tooltip>
              <template #default="{ row }">{{ row.params || '-' }}</template>
            </el-table-column>
            <el-table-column prop="threshold" label="阈值" width="80">
              <template #default="{ row }">{{ row.threshold || '-' }}</template>
            </el-table-column>
            <el-table-column prop="severity" label="严重度" width="90">
              <template #default="{ row }">
                <el-tag :type="row.severity === 'high' ? 'danger' : row.severity === 'medium' ? 'warning' : 'info'" size="small">
                  {{ row.severity }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="启用" width="90">
              <template #default="{ row }">
                <el-tag :type="Number(row.enabled) === 1 ? 'success' : 'info'" size="small" effect="plain">
                  {{ Number(row.enabled) === 1 ? '启用' : '停用' }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="190">
              <template #default="{ row }">
                <el-button size="small" type="primary" link @click="openRuleEdit(row)">编辑</el-button>
                <el-button size="small" :type="Number(row.enabled) === 1 ? 'warning' : 'success'" link @click="toggleRule(row)">
                  {{ Number(row.enabled) === 1 ? '停用' : '启用' }}
                </el-button>
                <el-button size="small" type="danger" link @click="removeRule(row)">删除</el-button>
              </template>
            </el-table-column>
          </el-table>
          <el-alert type="info" :closable="false" show-icon style="margin-top:12px"
            title="八类规则由存储过程 sp_run_quality_check 集合式执行（required/unique/range/enum/format/json_format/class_imbalance/referential_integrity）；enabled=0 的规则不参与质检，threshold 用于 class_imbalance 占比下限（默认 5%），params 为 JSON（如 range 的 {&quot;min&quot;:0,&quot;max&quot;:1}、json_format 的 [&quot;x&quot;,&quot;y&quot;,&quot;w&quot;,&quot;h&quot;]）。" />
        </el-tab-pane>
      </el-tabs>
    </el-dialog>

    <!-- 编辑规则弹窗：启用/停用/阈值/参数/类型统一 PUT 更新 -->
    <el-dialog v-model="ruleEditVisible" :title="`编辑规则 #${ruleEditForm.rule_id}`" width="620px">
      <el-form label-width="96px">
        <el-form-item label="规则名">
          <el-input v-model="ruleEditForm.rule_name" />
        </el-form-item>
        <el-form-item label="规则类型">
          <el-select v-model="ruleEditForm.rule_type" style="width:100%">
            <el-option v-for="rt in RULE_TYPES" :key="rt.value" :label="rt.label" :value="rt.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="作用字段">
          <el-input v-model="ruleEditForm.field_name" />
        </el-form-item>
        <el-form-item label="参数 JSON">
          <el-input v-model="ruleEditForm.params" placeholder='如 {"min":0,"max":1} 或 ["x","y","w","h"]' />
        </el-form-item>
        <el-form-item label="严重度">
          <el-select v-model="ruleEditForm.severity" style="width:160px">
            <el-option label="high" value="high" />
            <el-option label="medium" value="medium" />
            <el-option label="low" value="low" />
          </el-select>
        </el-form-item>
        <el-form-item label="启用状态">
          <el-select v-model="ruleEditForm.enabled" style="width:160px">
            <el-option label="启用 (1)" :value="1" />
            <el-option label="停用 (0)" :value="0" />
          </el-select>
        </el-form-item>
        <el-form-item label="阈值">
          <el-input v-model="ruleEditForm.threshold" placeholder="如 class_imbalance 占比下限 5" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="ruleEditVisible = false">取消</el-button>
        <el-button type="primary" :loading="savingRuleEdit" @click="saveRuleEdit">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import Glyph from '../components/Glyph.vue'
import { ref, computed, onMounted } from 'vue'
import api from '../api'
import { ElMessage, ElMessageBox } from '../plugins/services'

/** 八类质检规则枚举（与 quality_rule.rule_type 一致） */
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

const datasets = ref([])
const filter = ref('')
const filtered = computed(() => datasets.value.filter(d =>
  [d.name,d.description,d.dataset_id,d.project_id].join(' ').toLowerCase().includes(filter.value.trim().toLowerCase())
))
const loading = ref(false)

const configVisible = ref(false)
const configTab = ref('schema')
const currentDataset = ref(null)
const schemaList = ref([])
const ruleList = ref([])
const savingSchema = ref(false)
const savingRule = ref(false)

const emptyRuleForm = () => ({
  rule_name: '',
  rule_type: 'required',
  field_name: '',
  params: '',
  threshold: '',
  severity: 'medium',
})
const schemaForm = ref({ field_name: '', field_type: 'string', allowed_values: '', requiredBool: false })
const ruleForm = ref(emptyRuleForm())

// 规则编辑弹窗状态
const ruleEditVisible = ref(false)
const savingRuleEdit = ref(false)
const ruleEditForm = ref({
  rule_id: 0,
  rule_name: '',
  rule_type: 'required',
  field_name: '',
  params: '',
  severity: 'medium',
  enabled: 1,
  threshold: '',
})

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
  ruleForm.value = emptyRuleForm()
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
    ElMessage.error(e.apiMessage || '新增字段失败')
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
    ElMessage.error(e.apiMessage || '删除失败')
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
      params: ruleForm.value.params ? ruleForm.value.params.trim() : null,
      threshold: ruleForm.value.threshold ? ruleForm.value.threshold.trim() : null,
      severity: ruleForm.value.severity,
    })
    ElMessage.success('规则已新增')
    ruleForm.value = emptyRuleForm()
    await loadConfig()
  } catch (e) {
    ElMessage.error(e.apiMessage || '新增规则失败')
  } finally {
    savingRule.value = false
  }
}

/** 打开规则编辑弹窗（回填当前规则字段） */
const openRuleEdit = (row) => {
  ruleEditForm.value = {
    rule_id: row.rule_id,
    rule_name: row.rule_name || '',
    rule_type: row.rule_type || 'required',
    field_name: row.field_name || '',
    params: row.params || '',
    severity: row.severity || 'medium',
    enabled: Number(row.enabled) === 1 ? 1 : 0,
    threshold: row.threshold || '',
  }
  ruleEditVisible.value = true
}

/** 保存规则编辑（PUT /datasets/{id}/rules/{rule_id}） */
const saveRuleEdit = async () => {
  const f = ruleEditForm.value
  if (!f.rule_name.trim() || !f.field_name.trim()) {
    ElMessage.warning('请填写规则名与作用字段')
    return
  }
  savingRuleEdit.value = true
  try {
    await api.put(`/datasets/${currentDataset.value.dataset_id}/rules/${f.rule_id}`, {
      rule_name: f.rule_name.trim(),
      rule_type: f.rule_type,
      field_name: f.field_name.trim(),
      params: f.params ? f.params.trim() : null,
      severity: f.severity,
      enabled: Number(f.enabled),
      threshold: f.threshold ? f.threshold.trim() : null,
    })
    ElMessage.success('规则已更新')
    ruleEditVisible.value = false
    await loadConfig()
  } catch (e) {
    ElMessage.error(e.apiMessage || '更新规则失败')
  } finally {
    savingRuleEdit.value = false
  }
}

/** 快速启用/停用规则 */
const toggleRule = async (row) => {
  const next = Number(row.enabled) === 1 ? 0 : 1
  try {
    await api.put(`/datasets/${currentDataset.value.dataset_id}/rules/${row.rule_id}`, { enabled: next })
    ElMessage.success(next === 1 ? '规则已启用' : '规则已停用')
    await loadConfig()
  } catch (e) {
    ElMessage.error(e.apiMessage || '更新启用状态失败')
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
    ElMessage.error(e.apiMessage || '删除失败')
  }
}

onMounted(fetch)
</script>
<style scoped>
.asset-head,.asset header,.asset footer { display:flex; gap:16px; align-items:center }
.asset-head { margin:0 0 22px; justify-content:space-between; flex-wrap:wrap }
.assets { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(500px,100%),1fr)); gap:20px; min-height:200px }
.asset { padding:26px; overflow-wrap:anywhere }
.asset-icon { width:52px; height:52px; background:#e5f2fe; color:#4182c8; display:grid; place-items:center; border-radius:14px; flex:none }
.asset h3 { font-size:19px }
.asset small,.asset p { color:var(--muted) }
.asset p { margin:20px 0 }
.asset footer { border-top:1px solid var(--line); padding-top:20px; gap:18px; flex-wrap:wrap }
.asset footer :is(a,button):not(.action):hover { color:var(--green) }
.asset .action { padding:8px 14px }
@media(max-width:600px) { .asset { padding:18px } .asset footer { gap:14px; font-size:13px } }
</style>
