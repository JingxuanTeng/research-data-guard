<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import api, { errorMessage } from '../../api'
import { ElMessage } from '../../plugins/services'
import echarts from '../../utils/echarts'

const props = defineProps({
  dataset: { type: Object, required: true },
  versions: { type: Array, default: () => [] },
  versionId: { type: Number, default: null },
  issueId: { type: Number, default: null },
})

const emit = defineEmits(['clear-issue', 'select-version'])

const traceVersionId = ref(null)
const traceIssueId = ref(null)
const loading = ref(false)
const result = ref(null)

// 样本级血缘
const sampleNo = ref('S003')
const sampleFilter = ref('all')
const sampleLoading = ref(false)
const sampleResult = ref(null)

const chartRef = ref(null)
let chart = null

const states = { same: '未修改', changed: '已变更', absent: '未包含', unknown: '无样本' }
const experiments = computed(() => (result.value?.nodes || []).filter((n) => n.node_type === 'experiment'))
const sampleRows = computed(() => sampleResult.value?.impact_rows || [])

function pickSourceVersion() {
  if (props.issueId && props.versionId) return props.versionId
  // 血缘追踪通常从最早的根版本（如 V1.0）看完整演化链最清晰，若无则用当前选中版本
  const asc = props.versions.slice().sort((a, b) => Number(a.version_id) - Number(b.version_id))
  return asc[0]?.version_id ?? props.versionId ?? null
}

async function runTrace() {
  if (!traceVersionId.value) return
  loading.value = true
  try {
    const params = { version_id: traceVersionId.value }
    if (traceIssueId.value) params.issue_id = traceIssueId.value
    const res = await api.get('/lineage/impact', { params })
    result.value = res.data.data
    if (result.value?.sample_no) {
      sampleNo.value = result.value.sample_no
    }
    await nextTick()
    renderChart()
  } catch (e) {
    result.value = null
    ElMessage.error(errorMessage(e, '血缘追踪失败'))
  } finally {
    loading.value = false
  }
}

function renderChart() {
  if (!chartRef.value || !result.value) return
  if (chart) chart.dispose()
  chart = echarts.init(chartRef.value)

  const nodeMap = new Map()
  for (const n of result.value.nodes) {
    const id = `${n.node_type}_${n.node_id}`
    const prev = nodeMap.get(id)
    const isSame = n.sample_state === 'same'
    if (!prev || isSame) {
      nodeMap.set(id, {
        id,
        name: n.label,
        symbolSize: n.depth === 0 ? 56 : 40,
        itemStyle: {
          color: isSame ? '#dd8029' : n.node_type === 'version' ? '#07816b' : '#4d79cc',
        },
      })
    }
  }
  const nodes = Array.from(nodeMap.values())

  const edgeSet = new Set()
  const edges = []
  for (const n of result.value.nodes) {
    if (n.parent_id == null) continue
    const source = `version_${n.parent_id}`
    const target = `${n.node_type}_${n.node_id}`
    const key = `${source}->${target}`
    if (!edgeSet.has(key)) {
      edgeSet.add(key)
      edges.push({ source, target })
    }
  }

  chart.setOption({
    tooltip: {},
    series: [{
      type: 'graph',
      layout: 'force',
      data: nodes,
      links: edges,
      edgeSymbol: ['none', 'arrow'],
      roam: true,
      label: { show: true, position: 'right' },
      force: { repulsion: 360, edgeLength: 130 },
      lineStyle: { color: '#9bb3ad', curveness: 0.1 },
    }],
  })
}

async function querySample() {
  if (!sampleNo.value.trim()) return ElMessage.warning('请输入样本编号，如 S003')
  sampleLoading.value = true
  try {
    const res = await api.get(`/lineage/sample/${encodeURIComponent(sampleNo.value.trim())}`, {
      params: { filter: sampleFilter.value },
    })
    sampleResult.value = res.data.data
  } catch (e) {
    sampleResult.value = null
    ElMessage.error(errorMessage(e, '查询样本血缘失败'))
  } finally {
    sampleLoading.value = false
  }
}

function clearIssueAndTrace() {
  traceIssueId.value = null
  emit('clear-issue')
  runTrace()
}

function onResize() {
  chart?.resize()
}

watch(
  () => [props.dataset.dataset_id, props.issueId, props.versions.length],
  () => {
    traceIssueId.value = props.issueId ?? null
    traceVersionId.value = pickSourceVersion()
    if (traceVersionId.value) runTrace()
  },
)

onMounted(() => {
  traceIssueId.value = props.issueId ?? null
  traceVersionId.value = pickSourceVersion()
  if (traceVersionId.value) runTrace()
  querySample()
  window.addEventListener('resize', onResize)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', onResize)
  chart?.dispose()
})
</script>

<template>
  <div class="wl-wrap">
    <!-- 1. 版本与实验递归影响图 -->
    <div class="wl-panel">
      <div class="wl-head">
        <div>
          <h4>版本演化与实验影响图</h4>
          <p class="wl-sub">选择起始版本，自动递归追踪后续衍生版本与引用实验。</p>
        </div>
        <div class="wl-bar">
          <el-select v-model="traceVersionId" size="small" style="width:190px" @change="clearIssueAndTrace">
            <el-option
              v-for="v in versions"
              :key="v.version_id"
              :label="`${v.version_no}（${v.status}）`"
              :value="v.version_id"
            />
          </el-select>
          <el-tag v-if="traceIssueId" closable type="warning" @close="clearIssueAndTrace">
            按异常 #{{ traceIssueId }} 追踪
          </el-tag>
          <el-button size="small" type="primary" :loading="loading" @click="runTrace">刷新图谱</el-button>
        </div>
      </div>

      <template v-if="result">
        <div class="wl-summary">
          <span>源版本 <b>{{ result.source_version.version_no }}</b></span>
          <span>衍生版本 <b>{{ result.nodes.length - experiments.length - 1 }}</b></span>
          <span>关联实验 <b>{{ experiments.length }}</b></span>
          <span v-if="result.sample_no">追踪样本 <b>{{ result.sample_no }}</b>（橙色表示仍保留原内容）</span>
        </div>

        <div ref="chartRef" class="wl-chart"></div>

        <el-table :data="result.nodes" size="small" stripe>
          <el-table-column prop="depth" label="层级" width="70" />
          <el-table-column label="类型" width="90">
            <template #default="{ row }">
              <el-tag :type="row.node_type === 'version' ? 'success' : 'info'" size="small" effect="plain">
                {{ row.node_type === 'version' ? '版本' : '实验' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="label" label="节点" min-width="150" />
          <el-table-column v-if="result.sample_no" label="样本状态" width="110">
            <template #default="{ row }">
              <el-tag :type="row.sample_state === 'same' ? 'warning' : 'info'" size="small">
                {{ row.depth ? states[row.sample_state] : '源样本' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="path" label="传播路径" min-width="220" />
        </el-table>
      </template>
      <el-empty v-else-if="!loading" description="当前数据集暂无可追踪的版本" :image-size="64" />
    </div>

    <!-- 2. 样本级全链路追踪 -->
    <div class="wl-panel">
      <div class="wl-head">
        <div>
          <h4>样本级影响追踪</h4>
          <p class="wl-sub">输入样本编号（如 S003），查看它在各版本中的修复状态与需复核的实验。</p>
        </div>
        <div class="wl-bar">
          <el-input v-model="sampleNo" size="small" placeholder="样本编号，如 S003" style="width:160px" @keyup.enter="querySample" />
          <el-select v-model="sampleFilter" size="small" style="width:120px" @change="querySample">
            <el-option label="全部" value="all" />
            <el-option label="未解决" value="open" />
            <el-option label="已修复" value="resolved" />
          </el-select>
          <el-button size="small" type="primary" :loading="sampleLoading" @click="querySample">追踪样本</el-button>
        </div>
      </div>

      <el-table v-if="sampleResult" :data="sampleRows" size="small" stripe empty-text="当前筛选条件下无受影响记录">
        <el-table-column prop="version_no" label="版本" width="90" />
        <el-table-column prop="version_status" label="版本状态" width="100" />
        <el-table-column prop="experiment_name" label="关联实验" min-width="140">
          <template #default="{ row }">{{ row.experiment_name || '—' }}</template>
        </el-table-column>
        <el-table-column prop="issue_status" label="异常状态" width="100" />
        <el-table-column label="风险" width="76">
          <template #default="{ row }">
            <el-tag :type="row.risk === '高' ? 'danger' : row.risk === '中' ? 'warning' : 'success'" size="small">
              {{ row.risk }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="suggestion" label="处置建议" min-width="200" />
      </el-table>
    </div>
  </div>
</template>

<style scoped>
.wl-wrap {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.wl-panel {
  border: 1px solid var(--line);
  border-radius: 12px;
  padding: 16px;
  background: #ffffff;
}
.wl-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 10px;
}
.wl-head h4 {
  margin: 0;
  font-size: 15px;
}
.wl-sub {
  margin: 4px 0 0;
  font-size: 12.5px;
  color: var(--muted);
}
.wl-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.wl-summary {
  display: flex;
  gap: 16px;
  flex-wrap: wrap;
  font-size: 13px;
  color: var(--muted);
  padding: 8px 12px;
  border-radius: 8px;
  background: #f6faf8;
  margin-bottom: 12px;
}
.wl-summary b {
  color: var(--ink);
}
.wl-chart {
  width: 100%;
  height: 300px;
  margin-bottom: 14px;
}
</style>
