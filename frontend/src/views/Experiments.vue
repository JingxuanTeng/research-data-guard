<template>
  <div>
    <div class="page-card">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:16px">
        <div>
          <h2>实验管理</h2>
          <p class="exp-sub">关联数据版本，记录实验参数与运行环境，对比关键指标。</p>
        </div>
        <div>
          <el-button @click="$router.push('/reviews')">实验复核</el-button>
          <el-button @click="$router.push('/experiments/compare')">实验对比</el-button>
          <el-button type="primary" @click="openCreate">新建实验</el-button>
        </div>
      </div>
      <el-table :data="experiments" v-loading="loading" stripe>
        <el-table-column prop="experiment_id" label="ID" width="70" />
        <el-table-column prop="name" label="实验名称" min-width="140" show-overflow-tooltip />
        <el-table-column prop="description" label="描述" min-width="160" show-overflow-tooltip />
        <el-table-column prop="version_id" label="主版本 ID" width="100" />
        <el-table-column prop="status" label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="row.status === 'completed' ? 'success' : row.status === 'running' ? 'warning' : 'danger'">
              {{ ({completed:'已完成', running:'进行中', failed:'失败'})[row.status] || row.status }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="created_at" label="创建时间" width="180">
          <template #default="{ row }">{{ formatDate(row.created_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="200">
          <template #default="{ row }">
            <el-button size="small" type="primary" plain @click="openDetail(row)">详情</el-button>
            <el-button size="small" @click="addMetrics(row)" v-if="row.status === 'running'">录入指标</el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <!-- 新建实验：多版本绑定 + 复现信息 -->
    <el-dialog v-model="showDialog" title="新建实验" width="760px">
      <el-form :model="form" label-width="100px">
        <el-form-item label="所属项目">
          <el-select v-model="form.project_id" placeholder="选择项目" style="width:260px">
            <el-option
              v-for="p in projects"
              :key="p.project_id"
              :label="`${p.name}（#${p.project_id}）`"
              :value="p.project_id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="实验名称">
          <el-input v-model="form.name" placeholder="如 RF-基线对照" />
        </el-form-item>
        <el-form-item label="描述">
          <el-input v-model="form.description" type="textarea" :rows="2" />
        </el-form-item>

        <el-form-item label="版本绑定">
          <div class="exp-bind-list">
            <div v-for="(row, idx) in form.versions" :key="idx" class="exp-bind-row">
              <el-select
                v-model="row.version_id"
                placeholder="选择数据版本（仅已发布可引用）"
                filterable
                style="flex:1"
              >
                <el-option
                  v-for="v in versionOptions"
                  :key="v.version_id"
                  :label="`${v.dataset_name} / ${v.version_no}（${v.status}）`"
                  :value="v.version_id"
                  :disabled="v.status !== 'released'"
                />
              </el-select>
              <el-select v-model="row.purpose" style="width:130px">
                <el-option label="train 训练" value="train" />
                <el-option label="val 验证" value="val" />
                <el-option label="test 测试" value="test" />
                <el-option label="baseline 基线" value="baseline" />
              </el-select>
              <el-button
                type="danger"
                plain
                circle
                size="small"
                :disabled="form.versions.length === 1"
                @click="form.versions.splice(idx, 1)"
              ><el-icon><Delete /></el-icon></el-button>
            </div>
            <el-button size="small" @click="form.versions.push({ version_id: null, purpose: 'train' })">
              添加版本绑定
            </el-button>
            <div class="exp-tip">仅 released 状态的版本可被实验引用，第一个绑定版本作为主版本。</div>
          </div>
        </el-form-item>

        <el-form-item label="超参 JSON">
          <el-input
            v-model="form.hyperparams"
            type="textarea"
            :rows="2"
            placeholder='{"n_estimators":100,"max_depth":5}'
          />
        </el-form-item>
        <el-row :gutter="12">
          <el-col :span="8">
            <el-form-item label="随机种子" label-width="86px">
              <el-input v-model="form.random_seed" type="number" placeholder="42" />
            </el-form-item>
          </el-col>
          <el-col :span="16">
            <el-form-item label="代码版本" label-width="86px">
              <el-input v-model="form.code_version" placeholder="如 git commit / tag" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-form-item label="运行环境">
          <el-input v-model="form.environment" placeholder="如 Python 3.12 / scikit-learn 1.10 / Windows" />
        </el-form-item>
      </el-form>
      <el-alert
        v-if="createError"
        :title="createError"
        type="error"
        show-icon
        :closable="false"
        style="margin-bottom:8px"
      />
      <template #footer>
        <el-button @click="showDialog = false">取消</el-button>
        <el-button type="primary" :loading="creating" @click="create">创建</el-button>
      </template>
    </el-dialog>

    <!-- 实验详情：多版本绑定 + 复现配置 + 指标 -->
    <el-dialog v-model="detailVisible" title="实验详情" width="760px">
      <div v-loading="detailLoading">
        <el-descriptions v-if="detail" :column="2" border style="margin-bottom:14px">
          <el-descriptions-item label="实验ID">{{ detail.experiment_id }}</el-descriptions-item>
          <el-descriptions-item label="状态">
            <el-tag :type="detail.status === 'completed' ? 'success' : detail.status === 'running' ? 'warning' : 'danger'" size="small">
              {{ detail.status }}
            </el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="名称">{{ detail.name }}</el-descriptions-item>
          <el-descriptions-item label="项目ID">{{ detail.project_id }}</el-descriptions-item>
          <el-descriptions-item label="主版本 ID">{{ detail.version_id }}</el-descriptions-item>
          <el-descriptions-item label="创建时间">{{ formatDate(detail.created_at) }}</el-descriptions-item>
          <el-descriptions-item label="描述" :span="2">{{ detail.description || '-' }}</el-descriptions-item>
        </el-descriptions>

        <template v-if="detail">
          <h4 class="exp-detail-title">关联版本</h4>
          <el-table :data="detail.versions || []" size="small" stripe style="margin-bottom:14px">
            <el-table-column prop="version_id" label="版本ID" width="100" />
            <el-table-column label="版本" min-width="180">
              <template #default="{ row }">{{ versionLabel(row.version_id) }}</template>
            </el-table-column>
            <el-table-column prop="purpose" label="用途" width="120">
              <template #default="{ row }">
                <el-tag size="small" :type="row.purpose === 'train' ? 'primary' : row.purpose === 'test' ? 'warning' : row.purpose === 'baseline' ? 'info' : 'success'">
                  {{ row.purpose }}
                </el-tag>
              </template>
            </el-table-column>
          </el-table>

          <h4 class="exp-detail-title">复现信息（experiment_config）</h4>
          <el-descriptions v-if="detail.config" :column="2" border size="small" style="margin-bottom:14px">
            <el-descriptions-item label="随机种子">{{ detail.config.random_seed ?? '-' }}</el-descriptions-item>
            <el-descriptions-item label="代码版本">{{ detail.config.code_version || '-' }}</el-descriptions-item>
            <el-descriptions-item label="运行环境" :span="2">{{ detail.config.environment || '-' }}</el-descriptions-item>
            <el-descriptions-item label="超参 JSON" :span="2">
              <code style="word-break:break-all">{{ formatHyperparams(detail.config.hyperparams) }}</code>
            </el-descriptions-item>
          </el-descriptions>
          <el-alert v-else type="info" :closable="false" show-icon title="该实验未填写复现信息（experiment_config 无记录）" style="margin-bottom:14px" />

          <h4 class="exp-detail-title">评测指标</h4>
          <el-table :data="detailMetrics" size="small" stripe>
            <el-table-column prop="metric_name" label="指标" />
            <el-table-column prop="split" label="划分" width="100" />
            <el-table-column prop="metric_value" label="值" width="120" align="right" />
            <template #empty>
              <div style="color:var(--rdg-text-muted);padding:8px 0">暂无指标（running 状态可通过「录入指标」提交）</div>
            </template>
          </el-table>
        </template>
      </div>
      <template #footer>
        <el-button v-if="detail" type="primary" @click="downloadExperiment(detail.experiment_id)">导出复现包 ZIP</el-button>
        <el-button @click="detailVisible = false">关闭</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="metricsDialog" title="录入实验指标" width="600">
      <div v-for="(m, i) in metricsForm.metrics" :key="i" style="display:flex;gap:8px;margin-bottom:8px">
        <el-input v-model="m.metric_name" placeholder="指标名 (precision)" />
        <el-select v-model="m.split" style="width:120px">
          <el-option label="train" value="train" />
          <el-option label="val" value="val" />
          <el-option label="test" value="test" />
        </el-select>
        <el-input v-model="m.metric_value" placeholder="值 (0.85)" type="number" />
        <el-button @click="metricsForm.metrics.splice(i, 1)" type="danger" circle size="small"><el-icon><Delete /></el-icon></el-button>
      </div>
      <el-button @click="metricsForm.metrics.push({metric_name:'',split:'val',metric_value:0})">添加指标</el-button>
      <template #footer>
        <el-button @click="metricsDialog = false">取消</el-button>
        <el-button type="primary" @click="saveMetrics">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import api from '../api'
import { useRoute } from 'vue-router'
import { downloadExperiment } from '../utils/experimentPackage'

const route = useRoute()
import { ElMessage } from '../plugins/services'

const experiments = ref([])
const loading = ref(false)
const showDialog = ref(false)
const creating = ref(false)
const createError = ref('')
const metricsDialog = ref(false)

const projects = ref([])
/** 可选版本列表：[{version_id, version_no, status, dataset_name}] */
const versionOptions = ref([])

const emptyForm = () => ({
  project_id: null,
  name: '',
  description: '',
  versions: [{ version_id: null, purpose: 'train' }],
  hyperparams: '',
  random_seed: '',
  environment: '',
  code_version: '',
})
const form = ref(emptyForm())
const metricsForm = ref({ experiment_id: 0, metrics: [{metric_name:'',split:'val',metric_value:0}] })

// 实验详情
const detailVisible = ref(false)
const detailLoading = ref(false)
const detail = ref(null)
const detailMetrics = ref([])

const formatDate = (d) => d ? new Date(d).toLocaleString('zh-CN') : '-'

/** 复现信息里的超参 JSON 展示 */
const formatHyperparams = (hp) => {
  if (hp === null || hp === undefined) return '-'
  if (typeof hp === 'string') return hp || '-'
  try {
    return JSON.stringify(hp)
  } catch (e) {
    return String(hp)
  }
}

/** version_id → 可读版本名（列表与详情共用） */
const versionLabel = (id) => {
  const v = versionOptions.value.find((x) => x.version_id === id)
  return v ? `${v.dataset_name} / ${v.version_no}（${v.status}）` : `版本#${id}`
}

const fetch = async () => {
  loading.value = true
  try {
    const res = await api.get('/experiments')
    experiments.value = res.data.data || []
  } catch (e) {
    ElMessage.error('加载实验列表失败')
  } finally {
    loading.value = false
  }
}

/** 加载项目下拉与全部版本选项（数据集 → 版本） */
const loadOptions = async () => {
  try {
    const [pRes, dsRes] = await Promise.all([api.get('/projects'), api.get('/datasets')])
    projects.value = pRes.data.data || []
    const dsList = dsRes.data.data || []
    const groups = await Promise.all(
      dsList.map(async (ds) => {
        try {
          const vRes = await api.get(`/versions/dataset/${ds.dataset_id}`)
          return (vRes.data.data || []).map((v) => ({
            version_id: v.version_id,
            version_no: v.version_no,
            status: v.status,
            dataset_id: ds.dataset_id,
            dataset_name: ds.name,
          }))
        } catch (e) {
          return []
        }
      })
    )
    versionOptions.value = groups.flat()
  } catch (e) {
    projects.value = []
    versionOptions.value = []
  }
}

const openCreate = async () => {
  createError.value = ''
  form.value = emptyForm()
  if (projects.value.length > 0) form.value.project_id = projects.value[0].project_id
  showDialog.value = true
  if (versionOptions.value.length === 0) await loadOptions()
  if (form.value.project_id === null && projects.value.length > 0) {
    form.value.project_id = projects.value[0].project_id
  }
}

const create = async () => {
  const f = form.value
  createError.value = ''
  if (!f.project_id) {
    createError.value = '请选择所属项目'
    return
  }
  if (!f.name.trim()) {
    createError.value = '请填写实验名称'
    return
  }
  const bindings = f.versions.filter((v) => v.version_id !== null && v.version_id !== undefined && v.version_id !== '')
  if (bindings.length === 0) {
    createError.value = '至少绑定一个已发布的数据版本'
    return
  }
  const ids = bindings.map((v) => Number(v.version_id))
  if (new Set(ids).size !== ids.length) {
    createError.value = '存在重复绑定的版本，请去重'
    return
  }

  // 超参 JSON 校验
  let hyperparams = null
  if (f.hyperparams && f.hyperparams.trim()) {
    try {
      const parsed = JSON.parse(f.hyperparams)
      if (parsed === null || typeof parsed !== 'object' || Array.isArray(parsed)) {
        createError.value = '超参需为 JSON 对象，如 {"max_depth":5}'
        return
      }
      hyperparams = parsed
    } catch (e) {
      createError.value = '超参 JSON 解析失败，请检查格式'
      return
    }
  }

  let randomSeed = null
  if (f.random_seed !== '' && f.random_seed !== null && f.random_seed !== undefined) {
    const n = Number(f.random_seed)
    if (!Number.isInteger(n)) {
      createError.value = '随机种子需为整数'
      return
    }
    randomSeed = n
  }

  const payload = {
    project_id: Number(f.project_id),
    name: f.name.trim(),
    description: f.description ? f.description.trim() : null,
    versions: bindings.map((v) => ({ version_id: Number(v.version_id), purpose: v.purpose })),
    config: {
      hyperparams,
      random_seed: randomSeed,
      environment: f.environment ? f.environment.trim() : null,
      code_version: f.code_version ? f.code_version.trim() : null,
    },
  }

  creating.value = true
  try {
    const res = await api.post('/experiments', payload)
    const data = res.data.data || {}
    ElMessage.success(`实验「${data.name || payload.name}」创建成功`)
    showDialog.value = false
    await fetch()
  } catch (e) {
    createError.value = e.apiMessage || e.response?.data?.detail || '创建失败'
    ElMessage.error(createError.value)
  } finally {
    creating.value = false
  }
}

/** 打开实验详情：GET /experiments/{id} + 指标列表 */
const openDetail = async (row) => {
  detailVisible.value = true
  detailLoading.value = true
  detail.value = null
  detailMetrics.value = []
  try {
    if (versionOptions.value.length === 0) await loadOptions()
    const [dRes, mRes] = await Promise.all([
      api.get(`/experiments/${row.experiment_id}`),
      api.get(`/experiments/${row.experiment_id}/metrics`),
    ])
    detail.value = dRes.data.data || null
    detailMetrics.value = mRes.data.data || []
  } catch (e) {
    ElMessage.error(e.apiMessage || '加载实验详情失败')
  } finally {
    detailLoading.value = false
  }
}

const addMetrics = (exp) => {
  metricsForm.value = { experiment_id: exp.experiment_id, metrics: [{metric_name:'',split:'val',metric_value:0}] }
  metricsDialog.value = true
}

const saveMetrics = async () => {
  try {
    const res = await api.post('/experiments/metrics', metricsForm.value)
    if (res.data.code === 0) {
      ElMessage.success('指标已保存')
      metricsDialog.value = false
      fetch()
    }
  } catch (e) {
    ElMessage.error(e.apiMessage || '保存失败')
  }
}

onMounted(async () => {
  await loadOptions()
  await fetch()
  const selected = experiments.value.find(e => e.experiment_id === Number(route.query.id))
  if (selected && route.query.metrics && selected.status === 'running') addMetrics(selected)
  else if (selected) await openDetail(selected)
})
</script>

<style scoped>
.exp-sub { color: var(--rdg-text-muted); font-size: 13px; margin: 6px 0 0; }
.exp-bind-list { width: 100%; display: flex; flex-direction: column; gap: 8px; }
.exp-bind-row { display: flex; gap: 8px; align-items: center; }
.exp-tip { color: var(--rdg-text-muted); font-size: 12px; line-height: 1.6; }
.exp-detail-title { margin: 4px 0 8px; font-size: 14px; color: var(--rdg-text); }
</style>
