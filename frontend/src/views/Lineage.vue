<template>
  <div>
    <!-- ==================== 版本级血缘 ==================== -->
    <div class="page-card">
      <h2>数据血缘追踪</h2>
      <p class="ln-sub">
        版本级：输入版本ID（或从质检看板带 <code>version_id</code>/<code>issue_id</code> 跳转），追踪最多 32 层后续版本及其引用实验。
        样本级：输入样本编号（如 S003），查看其出现过的版本链与受影响实验结果。
      </p>
      <div class="ln-toolbar">
        <el-input v-model="versionId" :disabled="loading" @input="clearSelection" placeholder="版本ID (如 1)" type="number" style="width:200px" />
        <el-button type="primary" @click="trace" :loading="loading">追踪影响</el-button>
      </div>

      <div v-if="result">
        <div class="metrics">
          <span>后续版本 <b>{{ result.nodes.length - experiments.length - 1 }}</b></span>
          <span>引用实验 <b>{{ experiments.length }}</b></span>
          <span v-if="result.sample_no">保留原样本的实验 <b>{{ experiments.filter(n => n.sample_state === 'same').length }}</b></span>
          <el-button link type="primary" @click="$router.push(`/versions/${result.source_version.version_id}/issues`)">查看源版本质检</el-button>
        </div>
        <p v-if="result.sample_no" class="explain">
          异常 #{{ result.issue_id }} · 样本 {{ result.sample_no }}　对比标签、路径、标注框和有效性。橙色节点仍保留相同内容，建议先复核相关实验。引用关系不能证明实验结果已受影响。
        </p>
        <el-alert
          :title="`源版本: ${result.source_version.version_no} (${result.source_version.status})`"
          type="info"
          show-icon
          :closable="false"
          style="margin-bottom:16px"
        />

        <div class="ln-graph-stage">
          <div ref="chartRef" style="width:100%;height:440px"></div>
        </div>

        <el-table :data="result.nodes" stripe>
          <el-table-column prop="depth" label="层级" width="80">
            <template #default="{ row }">
              <el-tag :type="row.depth === 0 ? 'primary' : row.depth === 1 ? 'success' : 'warning'">
                {{ row.depth }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="node_type" label="类型" width="140">
            <template #default="{ row }">
              <el-icon v-if="row.node_type === 'version'"><Document /></el-icon>
              <el-icon v-else-if="row.node_type === 'experiment'"><DataAnalysis /></el-icon>
              <el-icon v-else><Warning /></el-icon>
              {{ row.node_type === 'version' ? '版本' : '实验' }}
            </template>
          </el-table-column>
          <el-table-column prop="node_id" label="ID" width="80" />
          <el-table-column prop="label" label="标签" min-width="160" />
          <el-table-column v-if="result.sample_no" label="样本对比" width="140">
            <template #default="{ row }">
              <el-tag :type="row.sample_state === 'same' ? 'warning' : 'info'">{{ row.depth ? states[row.sample_state] : '源样本' }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="path" label="路径" min-width="220" />
        </el-table>
      </div>
    </div>

    <!-- ==================== 样本级异常影响追踪 ==================== -->
    <div class="page-card">
      <div class="ln-sample-head">
        <div>
          <h3>样本级异常影响追踪</h3>
          <p class="ln-sub">
            调用 <code>GET /api/v1/lineage/sample/{sample_no}?filter=</code>：版本链由递归 CTE 上下行（depth≤6），
            事实来自视图 <code>v_impact_sample</code>（实验引用 / 异常状态 / 修复去向 / 风险与建议）。
          </p>
        </div>
        <div class="ln-toolbar">
          <el-input
            v-model="sampleNo"
            placeholder="样本编号，如 S003"
            style="width:180px"
            @keyup.enter="querySample"
          />
          <el-select v-model="sampleFilter" style="width:140px" @change="querySample">
            <el-option label="全部 all" value="all" />
            <el-option label="未解决 open" value="open" />
            <el-option label="已修复 resolved" value="resolved" />
          </el-select>
          <el-button type="primary" :loading="sampleLoading" @click="querySample">追踪样本</el-button>
          <el-button :disabled="!sampleResult || sampleRows.length === 0" @click="exportSampleCsv">导出CSV</el-button>
        </div>
      </div>

      <template v-if="sampleResult">
        <el-descriptions :column="3" border size="small" style="margin-bottom:16px">
          <el-descriptions-item label="样本编号">{{ sampleResult.sample?.sample_no || '-' }}</el-descriptions-item>
          <el-descriptions-item label="标签 label">{{ sampleResult.sample?.label || '（空）' }}</el-descriptions-item>
          <el-descriptions-item label="出现版本ID">
            {{ (sampleResult.sample?.version_ids || []).join(', ') || '-' }}
          </el-descriptions-item>
          <el-descriptions-item label="图片路径" :span="3">{{ sampleResult.sample?.image_path || '-' }}</el-descriptions-item>
        </el-descriptions>

        <h4 class="ln-section-title">版本链（parent_version_id 上下行，depth ≤ 6）</h4>
        <el-table :data="sampleResult.versions || []" size="small" stripe style="margin-bottom:16px">
          <el-table-column prop="version_id" label="版本ID" width="90" />
          <el-table-column prop="version_no" label="版本号" width="110" />
          <el-table-column prop="status" label="状态" width="110">
            <template #default="{ row }">
              <el-tag :type="row.status === 'released' ? 'success' : row.status === 'draft' ? 'warning' : 'info'" size="small">
                {{ row.status }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="parent_version_id" label="父版本ID" width="110">
            <template #default="{ row }">{{ row.parent_version_id ?? '-' }}</template>
          </el-table-column>
        </el-table>

        <h4 class="ln-section-title">
          影响分析结果表
          <span class="ln-count">共 {{ sampleRows.length }} 行（filter={{ sampleFilter }}）</span>
        </h4>
        <el-table :data="sampleRows" v-loading="sampleLoading" size="small" stripe>
          <el-table-column prop="experiment_name" label="实验名称" min-width="170">
            <template #default="{ row }">
              {{ row.experiment_name || (row.experiment_id ? `实验#${row.experiment_id}` : '—（未被实验引用）') }}
            </template>
          </el-table-column>
          <el-table-column prop="version_no" label="数据版本" width="110" />
          <el-table-column prop="issue_status" label="样本状态" width="110">
            <template #default="{ row }">
              <el-tag v-if="row.issue_status" :type="issueStatusTag(row.issue_status)" size="small" effect="plain">
                {{ row.issue_status }}
              </el-tag>
              <span v-else style="color:#909399">无异常</span>
            </template>
          </el-table-column>
          <el-table-column prop="severity" label="严重度" width="90">
            <template #default="{ row }">
              <el-tag v-if="row.severity" :type="row.severity === 'high' ? 'danger' : row.severity === 'medium' ? 'warning' : 'info'" size="small">
                {{ row.severity }}
              </el-tag>
              <span v-else style="color:#909399">-</span>
            </template>
          </el-table-column>
          <el-table-column prop="risk" label="风险色标" width="100">
            <template #default="{ row }">
              <el-tag :type="riskTagType(row.risk)" size="small" effect="dark">{{ row.risk }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="suggestion" label="建议操作" min-width="220" show-overflow-tooltip />
          <el-table-column label="修复去向" width="120">
            <template #default="{ row }">
              {{ row.repaired_to_version_id ? `→ 版本#${row.repaired_to_version_id}` : '-' }}
            </template>
          </el-table-column>
        </el-table>
        <el-empty
          v-if="!sampleLoading && sampleRows.length === 0"
          description="当前过滤条件下无影响记录"
          :image-size="60"
        />
      </template>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, nextTick, watch, onMounted, onBeforeUnmount } from 'vue'
import { useRoute } from 'vue-router'
import api from '../api'
import { ElMessage } from '../plugins/services'
import echarts, { getChartTokens } from '../utils/echarts'
import { currentTheme } from '../utils/theme'

const route = useRoute()
const versionId = ref('1')
const issueId = ref(null)
const result = ref(null)
const loading = ref(false)
const chartRef = ref(null)
const states = {same:'与源一致', changed:'内容已变', absent:'无此编号', unknown:'无法核对'}
const experiments = computed(() => result.value?.nodes.filter(n => n.node_type === 'experiment') || [])
let chart = null
let request = 0

function clearSelection() {
  issueId.value = null
  result.value = null
  chart?.dispose()
  chart = null
}

// ---------------- 样本级影响追踪 ----------------
const sampleNo = ref('S003')
const sampleFilter = ref('all')
const sampleLoading = ref(false)
const sampleResult = ref(null)

/** 影响分析行（后端已按 filter 过滤 impact_rows） */
const sampleRows = computed(() => sampleResult.value?.impact_rows || [])

const riskTagType = (risk) => {
  if (risk === '高') return 'danger'
  if (risk === '中') return 'warning'
  if (risk === '低') return 'success'
  return 'info'
}

const issueStatusTag = (s) => (s === 'open' ? 'danger' : s === 'repaired' ? 'success' : 'info')

// ---------------- 版本级：递归影响图 ----------------
const trace = async () => {
  if (!/^[1-9][0-9]*$/.test(String(versionId.value))) return ElMessage.warning('请输入正整数版本 ID')
  const id = ++request
  loading.value = true
  try {
    const res = await api.get('/lineage/impact', { params: { version_id: versionId.value, issue_id: issueId.value } })
    if (id !== request) return
    result.value = res.data.data
    await nextTick()
    if (id === request) renderChart()
  } catch (e) {
    if (id !== request) return
    result.value = null
    ElMessage.error(e.apiMessage || '追踪失败')
  } finally {
    if (id === request) loading.value = false
  }
}

const renderChart = () => {
  if (!chartRef.value || !result.value) return
  if (chart) chart.dispose()
  chart = echarts.init(chartRef.value)

  const tk = getChartTokens()
  const nodes = result.value.nodes.map(n => ({
    id: `${n.node_type}_${n.node_id}`,
    name: n.label,
    symbolSize: n.depth === 0 ? 58 : 42,
    itemStyle: {
      color: n.sample_state === 'same' ? tk.amber : n.node_type === 'version' ? tk.cobalt : tk.primary,
      borderColor: tk.isDark ? '#0f172a' : '#ffffff',
      borderWidth: 2,
    },
  }))

  const edges = result.value.nodes.filter(n => n.parent_id != null).map(n => ({
    source: `version_${n.parent_id}`,
    target: `${n.node_type}_${n.node_id}`,
  }))

  chart.setOption({
    title: { text: '异常影响追踪图', left: 'center', top: 10, textStyle: { color: tk.text, fontSize: 15 } },
    tooltip: {
      renderMode: 'richText',
      backgroundColor: tk.tooltipBg,
      borderColor: tk.tooltipBorder,
      textStyle: { color: tk.tooltipText },
    },
    series: [{
      type: 'graph',
      layout: 'force',
      data: nodes,
      links: edges,
      edgeSymbol: ['none', 'arrow'],
      edgeSymbolSize: [4, 10],
      roam: true,
      label: { show: true, position: 'right', color: tk.text, fontSize: 12 },
      force: { repulsion: 380, edgeLength: 135 },
      lineStyle: { color: tk.muted, width: 2, curveness: 0.12 },
    }],
  })
}

// ---------------- 样本级：影响追踪 ----------------
const querySample = async () => {
  if (!sampleNo.value.trim()) {
    ElMessage.warning('请输入样本编号')
    return
  }
  sampleLoading.value = true
  try {
    const res = await api.get(`/lineage/sample/${encodeURIComponent(sampleNo.value.trim())}`, {
      params: { filter: sampleFilter.value },
    })
    sampleResult.value = res.data.data || null
  } catch (e) {
    sampleResult.value = null
    ElMessage.error(e.apiMessage || '样本级追踪失败（请确认样本编号存在）')
  } finally {
    sampleLoading.value = false
  }
}

/** 前端导出样本影响结果 CSV（UTF-8 BOM） */
const exportSampleCsv = () => {
  if (!sampleResult.value) return
  const esc = (val) => {
    const s = val === null || val === undefined ? '' : String(val)
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s
  }
  const header = ['样本编号', '数据版本', '实验名称', '严重度', '异常状态', '风险等级', '建议操作', '修复版本ID']
  const lines = [header.join(',')]
  sampleRows.value.forEach((r) => {
    lines.push([
      sampleResult.value.sample?.sample_no || sampleNo.value,
      r.version_no,
      // 与页面表格口径一致：无实验引用（experiment_id 为 null）时不拼「实验#null」
      r.experiment_name || (r.experiment_id ? `实验#${r.experiment_id}` : '—（未被实验引用）'),
      r.severity,
      r.issue_status,
      r.risk,
      r.suggestion,
      r.repaired_to_version_id ?? '',
    ].map(esc).join(','))
  })
  const content = '\ufeff' + lines.join('\r\n') + '\r\n'
  const blob = new Blob([content], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `sample-${sampleResult.value.sample?.sample_no || sampleNo.value}-impact.csv`
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  URL.revokeObjectURL(url)
  ElMessage.success('样本影响结果已导出')
}

const handleResize = () => {
  if (chart) chart.resize()
}

onMounted(() => {
  window.addEventListener('resize', handleResize)
  querySample()
})

watch(currentTheme, () => {
  if (result.value) renderChart()
})

watch(() => route.query, (query) => {
  request++
  loading.value = false
  clearSelection()
  versionId.value = String(query.version_id || '1')
  issueId.value = query.issue_id || null
  trace()
}, { immediate: true })

onBeforeUnmount(() => {
  request++
  window.removeEventListener('resize', handleResize)
  if (chart) { chart.dispose(); chart = null }
})

</script>

<style scoped>
.ln-sub { color: var(--rdg-text-muted); font-size: 13px; margin: 6px 0 0; line-height: 1.7; }
.ln-toolbar { display: flex; gap: 8px; align-items: center; margin: 16px 0; flex-wrap: wrap; }
.ln-sample-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; flex-wrap: wrap; }
.ln-section-title { margin: 0 0 8px; font-size: 14px; color: var(--rdg-text); }
.ln-count { font-weight: 400; font-size: 12px; color: var(--rdg-text-muted); margin-left: 8px; }
.ln-graph-stage {
  background-color: var(--rdg-surface-muted);
  background-image: radial-gradient(var(--rdg-canvas-dot) 1.4px, transparent 1.4px);
  background-size: 18px 18px;
  border: 1px solid var(--rdg-border);
  border-radius: var(--rdg-radius-md);
  padding: 8px;
  margin-bottom: 20px;
}
.metrics {
  display: flex;
  align-items: center;
  gap: 24px;
  flex-wrap: wrap;
  font-size: 13.5px;
  color: var(--rdg-text-secondary);
  padding: 12px 16px;
  border-radius: 8px;
  background: var(--rdg-surface-muted);
  border: 1px solid var(--rdg-border);
}
.metrics b { margin-left: 6px; font-size: 20px; color: var(--rdg-primary); font-variant-numeric: tabular-nums; }
.explain {
  line-height: 1.7;
  color: var(--rdg-amber);
  background: var(--rdg-surface-amber);
  border: 1px solid rgba(217, 119, 6, 0.25);
  padding: 12px 14px;
  border-radius: 8px;
}
.metrics, .explain { margin-bottom: 16px; }
</style>
