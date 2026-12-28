<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import api, { errorMessage } from '../../api'
import { ElMessage } from '../../plugins/services'
import echarts from '../../utils/echarts'
import { downloadExperiment } from '../../utils/experimentPackage'

const props = defineProps({
  dataset: { type: Object, required: true },
  project: { type: Object, default: null },
  versions: { type: Array, default: () => [] },
  refreshSeq: { type: Number, default: 0 },
})

const loading = ref(false)
const experiments = ref([])

// 实验对比
const expA = ref(null)
const expB = ref(null)
const compareRows = ref([])
const comparing = ref(false)
const chartRef = ref(null)
let chart = null

// 新建实验弹窗
const createDialog = ref(false)
const creating = ref(false)
const createForm = ref({ name: '', description: '', version_id: null, purpose: 'train', random_seed: '42', environment: '' })

// 详情弹窗
const detailVisible = ref(false)
const detail = ref(null)
const detailLoading = ref(false)

const releasedVersions = computed(() => props.versions.filter((v) => v.status === 'released'))
const datasetVersionIds = computed(() => new Set(props.versions.map((v) => Number(v.version_id))))

/** 仅展示属于本项目且（主版本在本数据集内，或属于本项目）的实验 */
const scopedExperiments = computed(() =>
  experiments.value.filter(
    (e) =>
      Number(e.project_id) === Number(props.dataset.project_id) &&
      (datasetVersionIds.value.size === 0 || datasetVersionIds.value.has(Number(e.version_id))),
  ),
)

const versionNoOf = (vid) => {
  const v = props.versions.find((x) => Number(x.version_id) === Number(vid))
  return v ? v.version_no : `#${vid}`
}
const formatDate = (d) => (d ? new Date(String(d).replace(' ', 'T')).toLocaleString('zh-CN') : '-')

async function fetchExperiments() {
  loading.value = true
  try {
    const res = await api.get('/experiments', { params: { project_id: props.dataset.project_id } })
    experiments.value = res.data.data || []
    const list = scopedExperiments.value
    if (list.length >= 2) {
      if (!expA.value || !list.some((x) => x.experiment_id === expA.value)) expA.value = list[0].experiment_id
      if (!expB.value || !list.some((x) => x.experiment_id === expB.value)) expB.value = list[1].experiment_id
      await runCompare()
    } else {
      compareRows.value = []
    }
  } catch (e) {
    ElMessage.error(errorMessage(e, '加载关联实验失败'))
  } finally {
    loading.value = false
  }
}

async function runCompare() {
  if (!expA.value || !expB.value || expA.value === expB.value) return
  comparing.value = true
  try {
    const res = await api.get('/experiments/compare', { params: { a: expA.value, b: expB.value } })
    compareRows.value = res.data.data || []
    await nextTick()
    renderChart()
  } catch (e) {
    ElMessage.error(errorMessage(e, '实验对比失败'))
  } finally {
    comparing.value = false
  }
}

function renderChart() {
  if (!chartRef.value || !compareRows.value.length) return
  if (!chart) chart = echarts.init(chartRef.value)
  const nameA = scopedExperiments.value.find((e) => e.experiment_id === expA.value)?.name || `实验#${expA.value}`
  const nameB = scopedExperiments.value.find((e) => e.experiment_id === expB.value)?.name || `实验#${expB.value}`
  const labels = compareRows.value.map((r) => `${r.metric_name}(${r.split})`)
  chart.setOption({
    tooltip: { trigger: 'axis' },
    legend: { data: [nameA, nameB], bottom: 0 },
    grid: { top: 24, left: 48, right: 20, bottom: 42 },
    xAxis: { type: 'category', data: labels },
    yAxis: { type: 'value' },
    series: [
      { name: nameA, type: 'bar', data: compareRows.value.map((r) => r.value_a), itemStyle: { color: '#7ea8d8' } },
      { name: nameB, type: 'bar', data: compareRows.value.map((r) => r.value_b), itemStyle: { color: '#07816b' } },
    ],
  })
}

function openCreate() {
  createForm.value = {
    name: '',
    description: '',
    version_id: releasedVersions.value[0]?.version_id || null,
    purpose: 'train',
    random_seed: '42',
    environment: '',
  }
  createDialog.value = true
}

async function submitCreate() {
  if (!createForm.value.name.trim()) return ElMessage.warning('请填写实验名称')
  if (!createForm.value.version_id) return ElMessage.warning('请选择一个已发布的数据版本')
  creating.value = true
  try {
    await api.post('/experiments', {
      project_id: props.dataset.project_id,
      name: createForm.value.name.trim(),
      description: createForm.value.description || null,
      versions: [{ version_id: createForm.value.version_id, purpose: createForm.value.purpose }],
      config: {
        random_seed: createForm.value.random_seed ? Number(createForm.value.random_seed) : null,
        environment: createForm.value.environment || null,
      },
    })
    createDialog.value = false
    ElMessage.success('实验已创建')
    await fetchExperiments()
  } catch (e) {
    ElMessage.error(errorMessage(e, '创建实验失败'))
  } finally {
    creating.value = false
  }
}

async function openDetail(row) {
  detailVisible.value = true
  detailLoading.value = true
  try {
    const res = await api.get(`/experiments/${row.experiment_id}`)
    detail.value = res.data.data
  } catch (e) {
    ElMessage.error(errorMessage(e, '加载实验详情失败'))
  } finally {
    detailLoading.value = false
  }
}

function onResize() {
  chart?.resize()
}

watch(
  () => [props.dataset.dataset_id, props.refreshSeq],
  () => fetchExperiments(),
)

onMounted(() => {
  fetchExperiments()
  window.addEventListener('resize', onResize)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', onResize)
  chart?.dispose()
})
</script>

<template>
  <div class="we-wrap">
    <!-- 1. 关联实验列表 -->
    <div class="we-panel">
      <div class="we-head">
        <div>
          <h4>本数据集关联实验（{{ scopedExperiments.length }}）</h4>
          <p class="we-sub">仅已发布（released）的数据版本可被实验引用，保障实验结果可复现。</p>
        </div>
        <el-button type="primary" size="small" :disabled="!releasedVersions.length" @click="openCreate">
          + 新建实验
        </el-button>
      </div>

      <el-table :data="scopedExperiments" v-loading="loading" size="small" stripe empty-text="当前数据集尚未关联实验">
        <el-table-column prop="experiment_id" label="ID" width="68" />
        <el-table-column prop="name" label="实验名称" min-width="150" />
        <el-table-column label="引用版本" width="110">
          <template #default="{ row }">
            <el-tag size="small" type="success" effect="plain">{{ versionNoOf(row.version_id) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="94">
          <template #default="{ row }">
            <el-tag :type="row.status === 'completed' ? 'success' : row.status === 'running' ? 'warning' : 'danger'" size="small">
              {{ ({ completed: '已完成', running: '进行中', failed: '失败' })[row.status] || row.status }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="description" label="描述" min-width="180" show-overflow-tooltip />
        <el-table-column label="创建时间" width="165">
          <template #default="{ row }">{{ formatDate(row.created_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="90">
          <template #default="{ row }">
            <el-button size="small" link type="primary" @click="openDetail(row)">详情</el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <!-- 2. 同页实验指标对比 -->
    <div v-if="scopedExperiments.length >= 2" class="we-panel">
      <div class="we-head" style="margin-bottom:12px">
        <h4>实验指标对比（量化数据清洗收益）</h4>
        <div class="we-cmp-bar">
          <el-select v-model="expA" size="small" style="width:180px">
            <el-option v-for="e in scopedExperiments" :key="e.experiment_id" :label="e.name" :value="e.experiment_id" />
          </el-select>
          <span>VS</span>
          <el-select v-model="expB" size="small" style="width:180px">
            <el-option v-for="e in scopedExperiments" :key="e.experiment_id" :label="e.name" :value="e.experiment_id" />
          </el-select>
          <el-button size="small" type="primary" :loading="comparing" @click="runCompare">对比指标</el-button>
        </div>
      </div>

      <el-table v-if="compareRows.length" :data="compareRows" size="small" stripe>
        <el-table-column prop="metric_name" label="指标" width="120" />
        <el-table-column prop="split" label="数据集切分" width="110" />
        <el-table-column label="实验 A" width="110" align="right">
          <template #default="{ row }">{{ Number(row.value_a).toFixed(4) }}</template>
        </el-table-column>
        <el-table-column label="实验 B" width="110" align="right">
          <template #default="{ row }">{{ Number(row.value_b).toFixed(4) }}</template>
        </el-table-column>
        <el-table-column label="差值" width="110" align="right">
          <template #default="{ row }">
            <span :style="{ color: row.diff >= 0 ? '#169e80' : '#df6560', fontWeight: 600 }">
              {{ row.diff >= 0 ? '+' : '' }}{{ Number(row.diff).toFixed(4) }}
            </span>
          </template>
        </el-table-column>
        <el-table-column label="变化幅度" align="right">
          <template #default="{ row }">
            <span :style="{ color: row.pct_change >= 0 ? '#169e80' : '#df6560', fontWeight: 600 }">
              {{ row.pct_change >= 0 ? '+' : '' }}{{ Number(row.pct_change || 0).toFixed(2) }}%
            </span>
          </template>
        </el-table-column>
      </el-table>

      <div v-if="compareRows.length" ref="chartRef" class="we-chart"></div>
    </div>

    <!-- 新建实验弹窗 -->
    <el-dialog v-model="createDialog" :title="`新建实验 · 项目「${project?.name || ''}」`" width="520px">
      <el-form :model="createForm" label-width="92px">
        <el-form-item label="实验名称" required>
          <el-input v-model="createForm.name" placeholder="如 E3-清洗后复测" />
        </el-form-item>
        <el-form-item label="引用版本" required>
          <el-select v-model="createForm.version_id" style="width:100%">
            <el-option
              v-for="v in releasedVersions"
              :key="v.version_id"
              :label="`${v.version_no}（已发布 · ${v.sample_count} 样本）`"
              :value="v.version_id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="用途">
          <el-select v-model="createForm.purpose" style="width:100%">
            <el-option label="train 训练" value="train" />
            <el-option label="val 验证" value="val" />
            <el-option label="test 测试" value="test" />
            <el-option label="baseline 基线" value="baseline" />
          </el-select>
        </el-form-item>
        <el-form-item label="随机种子"><el-input v-model="createForm.random_seed" /></el-form-item>
        <el-form-item label="运行环境"><el-input v-model="createForm.environment" placeholder="选填，如 Python 3.12" /></el-form-item>
        <el-form-item label="说明"><el-input v-model="createForm.description" type="textarea" :rows="2" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="createDialog = false">取消</el-button>
        <el-button type="primary" :loading="creating" @click="submitCreate">创建实验</el-button>
      </template>
    </el-dialog>

    <!-- 实验详情弹窗 -->
    <el-dialog v-model="detailVisible" title="实验详情与复现信息" width="640px">
      <div v-loading="detailLoading">
        <el-descriptions v-if="detail" :column="2" border size="small">
          <el-descriptions-item label="实验 ID">{{ detail.experiment_id }}</el-descriptions-item>
          <el-descriptions-item label="名称">{{ detail.name }}</el-descriptions-item>
          <el-descriptions-item label="状态">{{ detail.status }}</el-descriptions-item>
          <el-descriptions-item label="主版本">{{ versionNoOf(detail.version_id) }}</el-descriptions-item>
          <el-descriptions-item label="随机种子">{{ detail.config?.random_seed ?? '-' }}</el-descriptions-item>
          <el-descriptions-item label="运行环境">{{ detail.config?.environment || '-' }}</el-descriptions-item>
          <el-descriptions-item label="描述" :span="2">{{ detail.description || '-' }}</el-descriptions-item>
        </el-descriptions>
      </div>
      <template #footer>
        <el-button v-if="detail" type="primary" @click="downloadExperiment(detail.experiment_id)">导出复现包 ZIP</el-button>
        <el-button @click="detailVisible = false">关闭</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.we-wrap {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.we-panel {
  border: 1px solid var(--line);
  border-radius: 12px;
  padding: 16px;
  background: #ffffff;
}
.we-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 10px;
}
.we-head h4 {
  margin: 0;
  font-size: 15px;
}
.we-sub {
  margin: 4px 0 0;
  font-size: 12.5px;
  color: var(--muted);
}
.we-cmp-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.we-chart {
  width: 100%;
  height: 280px;
  margin-top: 16px;
}
</style>
