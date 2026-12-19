<template>
  <div>
    <div class="page-card">
      <div class="qr-header">
        <div>
          <h2>质量体检报告</h2>
          <p class="qr-sub">查看版本评分、规则命中情况和待处理的异常。</p>
        </div>
        <div class="qr-toolbar">
          <el-select v-model="datasetId" placeholder="选择数据集" style="width:200px" @change="onDatasetChange">
            <el-option v-for="d in datasets" :key="d.dataset_id" :label="d.name" :value="d.dataset_id" />
          </el-select>
          <el-select v-model="versionId" placeholder="选择版本" style="width:200px" @change="loadVersionDetail">
            <el-option
              v-for="v in versions"
              :key="v.version_id"
              :label="`${v.version_no}（${versionLabel(v.status)}）`"
              :value="v.version_id"
            />
          </el-select>
          <el-button type="primary" :loading="loading" @click="reloadAll">刷新</el-button>
          <el-button :loading="checking" :disabled="!canRunCheck" @click="runCheck">重新质检</el-button>
          <el-button type="success" :loading="aiLoading" :disabled="!versionId" @click="generateAi">
            生成 AI 建议
          </el-button>
        </div>
      </div>

      <el-alert
        v-if="selectedVersion && selectedVersion.status !== 'draft'"
        type="warning"
        show-icon
        :closable="false"
        style="margin-bottom:12px"
        :title="`版本 ${selectedVersion.version_no} 已锁定。如需修改，请在新草稿中修复并重新质检。`"
      />

      <el-empty v-if="!datasets.length && !loading" description="暂无可体检的数据集" :image-size="80" />

      <template v-else>
        <el-row :gutter="16" class="qr-stats">
          <el-col :span="6">
            <div class="qr-stat">
              <div class="qr-stat-value" :style="{ color: scoreColor }">{{ formatScore(scoreInfo.score) }}</div>
              <div class="qr-stat-label">质量总分</div>
            </div>
          </el-col>
          <el-col :span="6">
            <div class="qr-stat">
              <div class="qr-stat-value">{{ scoreInfo.sample_total ?? '-' }}</div>
              <div class="qr-stat-label">样本总数</div>
            </div>
          </el-col>
          <el-col :span="6">
            <div class="qr-stat">
              <div class="qr-stat-value" style="color:#de8b31">{{ scoreInfo.distinct_issue_samples ?? '-' }}</div>
              <div class="qr-stat-label">异常样本数</div>
            </div>
          </el-col>
          <el-col :span="6">
            <div class="qr-stat">
              <div class="qr-stat-value" style="color:#df6560">{{ scoreInfo.issue_count ?? '-' }}</div>
              <div class="qr-stat-label">待处理异常</div>
            </div>
          </el-col>
        </el-row>

        <el-row :gutter="16">
          <el-col :span="10">
            <div class="qr-chart-card">
              <h3>版本质量分</h3>
              <div ref="gaugeRef" class="qr-chart qr-chart-gauge"></div>
            </div>
          </el-col>
          <el-col :span="14">
            <div class="qr-chart-card">
              <h3>规则命中分布 <span class="qr-hint">{{latestBreakdown ? "最近一次质检" : "暂无质检记录"}}</span></h3>
              <div ref="radarRef" class="qr-chart"></div>
            </div>
          </el-col>
        </el-row>

        <div class="qr-chart-card">
          <h3>版本质量对比 <span class="qr-hint">未评分版本按 100 分显示</span></h3>
          <div v-loading="trendLoading" class="qr-chart-wrap">
            <div v-show="trendRows.length > 0" ref="trendRef" class="qr-chart"></div>
            <el-empty v-if="!trendLoading && trendRows.length === 0" description="暂无版本质量分记录" :image-size="60" />
          </div>
        </div>

        <div class="page-card qr-block">
          <h3>AI 治理建议</h3>
          <div v-if="aiResult" class="qr-ai">
            <el-alert :title="aiResult.summary" type="info" show-icon :closable="false" style="margin-bottom:12px" />
            <div class="qr-ai-label">
              处置建议
              <el-tag size="small" :type="aiResult.mode === 'deepseek' ? 'success' : 'info'" style="margin-left:8px">
                {{ aiResult.mode === 'deepseek' ? 'DeepSeek 生成' : '本地规则兜底' }}
              </el-tag>
            </div>
            <ul v-if="aiResult.recommendations && aiResult.recommendations.length" class="qr-ai-list">
              <li v-for="(rec, idx) in aiResult.recommendations" :key="idx">{{ rec }}</li>
            </ul>
            <div v-else class="qr-empty-tip">当前版本暂无额外建议。</div>
          </div>
          <div v-else class="qr-empty-tip">点击右上角「生成 AI 建议」，基于该版本的标签分布与质检汇总生成处置建议。</div>
        </div>

        <div class="page-card qr-block">
          <div class="qr-block-head">
            <h3>全部异常</h3>
            <span class="qr-count">共 {{ issues.length }} 条</span>
          </div>
          <el-table :data="issues" v-loading="loading" stripe>
            <el-table-column prop="issue_id" label="ID" width="80" />
            <el-table-column prop="sample_no" label="样本编号" width="130" />
            <el-table-column prop="severity" label="严重度" width="100">
              <template #default="{ row }">
                <el-tag :type="severityTag(row.severity)" size="small">{{ ({high:'高', medium:'中', low:'低'})[row.severity] || row.severity }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="status" label="状态" width="110">
              <template #default="{ row }">
                <el-tag :type="statusTag(row.status)" size="small" effect="plain">{{ ({open:'待处理', repaired:'已修复', waived:'已豁免'})[row.status] || row.status }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="detail" label="异常详情" min-width="260" show-overflow-tooltip />
            <el-table-column label="检测时间" width="180">
              <template #default="{ row }">{{ formatDate(row.detected_at) }}</template>
            </el-table-column>
          </el-table>
        </div>
      </template>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, nextTick, onMounted, onBeforeUnmount } from 'vue'
import api from '../api'
import { ElMessage } from '../plugins/services'
import echarts from '../utils/echarts'

/** 八类质检规则（与 quality_rule.rule_type 枚举一致） */
const RULE_TYPES = [
  { key: 'required', label: '必填' },
  { key: 'unique', label: '唯一' },
  { key: 'range', label: '数值范围' },
  { key: 'enum', label: '枚举' },
  { key: 'format', label: '格式' },
  { key: 'json_format', label: 'JSON格式' },
  { key: 'class_imbalance', label: '类别不平衡' },
  { key: 'referential_integrity', label: '引用完整性' },
]

const datasets = ref([])
const datasetId = ref(null)
const versions = ref([])
const versionId = ref(null)

const loading = ref(false)
const checking = ref(false)
const trendLoading = ref(false)
const aiLoading = ref(false)

/** GET /versions/{id}/quality-score 的返回 */
const scoreInfo = ref({ score: null, sample_total: null, distinct_issue_samples: null, issue_count: null })
const issues = ref([])
/** GET /stats/quality-score?version_id= 的返回（含最近一次运行 rule_breakdown） */
const versionScoreRows = ref([])
/** GET /stats/quality-score?dataset_id= 的返回（各版本当前分，折线/柱对比用） */
const trendRows = ref([])
const aiResult = ref(null)

const gaugeRef = ref(null)
const radarRef = ref(null)
const trendRef = ref(null)
let gaugeChart = null
let radarChart = null
let trendChart = null

const formatDate = (d) => (d ? new Date(d).toLocaleString('zh-CN') : '-')
const formatScore = (v) => (v === null || v === undefined ? '-' : Number(v).toFixed(2))
const versionLabel = status => ({draft:'草稿',released:'已发布',archived:'已归档'})[status] || status
const severityTag = (s) => (s === 'high' ? 'danger' : s === 'medium' ? 'warning' : 'info')
const statusTag = (s) => (s === 'open' ? 'danger' : s === 'repaired' ? 'success' : 'info')

const scoreColor = computed(() => {
  const n = Number(scoreInfo.value.score)
  if (!Number.isFinite(n)) return '#19342e'
  if (n >= 95) return '#169e80'
  if (n >= 80) return '#de8b31'
  return '#df6560'
})

/** 当前选中的版本对象（用于判断状态是否允许质检） */
const selectedVersion = computed(
  () => versions.value.find((v) => v.version_id === versionId.value) || null
)

/**
 * 是否可执行质检：仅 draft 版本可重算。
 * released/archived 版本的异常快照受 trg_issue_before_insert/delete 防篡改保护，
 * sp_run_quality_check 会在事务内回滚并返回 409。
 */
const canRunCheck = computed(
  () => Boolean(versionId.value && datasetId.value && selectedVersion.value?.status === 'draft')
)

/** 取最近一次质检运行的 rule_breakdown（无运行记录时返回 null） */
const latestBreakdown = computed(() => {
  const rows = versionScoreRows.value.filter((r) => r.run_id !== null && r.run_id !== undefined)
  if (rows.length === 0) return null
  const sorted = rows.slice().sort((a, b) => Number(b.run_id) - Number(a.run_id))
  let bd = sorted[0].rule_breakdown
  if (typeof bd === 'string') {
    try { bd = JSON.parse(bd) } catch { return null }
  }
  return bd && typeof bd === 'object' ? bd : null
})

/** 雷达图 8 类命中数（缺失按 0） */
const radarValues = computed(() => {
  const bd = latestBreakdown.value || {}
  return RULE_TYPES.map((r) => Number(bd[r.key] || 0))
})

const fetchDatasets = async () => {
  try {
    const res = await api.get('/datasets')
    datasets.value = res.data.data || []
  } catch (e) {
    datasets.value = []
    ElMessage.error('加载数据集失败')
  }
}

const fetchVersions = async () => {
  if (!datasetId.value) {
    versions.value = []
    versionId.value = null
    return
  }
  try {
    const res = await api.get(`/versions/dataset/${datasetId.value}`)
    versions.value = res.data.data || []
    if (versions.value.length > 0) {
      // 默认选中版本号最大的版本
      const sorted = versions.value.slice().sort((a, b) => Number(b.version_id) - Number(a.version_id))
      versionId.value = sorted[0].version_id
    } else {
      versionId.value = null
    }
  } catch (e) {
    versions.value = []
    versionId.value = null
    ElMessage.error('加载版本列表失败')
  }
}

const loadVersionDetail = async () => {
  aiResult.value = null
  if (!versionId.value) {
    scoreInfo.value = { score: null, sample_total: null, distinct_issue_samples: null, issue_count: null }
    issues.value = []
    versionScoreRows.value = []
    aiResult.value = null
    await renderGauge()
    await renderRadar()
    return
  }
  loading.value = true
  try {
    const [scoreRes, issueRes, scoreRowsRes] = await Promise.all([
      api.get(`/versions/${versionId.value}/quality-score`),
      api.get(`/issues/version/${versionId.value}`),
      api.get('/stats/quality-score', { params: { version_id: versionId.value } }),
    ])
    scoreInfo.value = scoreRes.data.data || {}
    issues.value = issueRes.data.data || []
    versionScoreRows.value = scoreRowsRes.data.data || []
    await nextTick()
    await renderGauge()
    await renderRadar()
  } catch (e) {
    ElMessage.error(e.apiMessage || '加载版本体检数据失败')
  } finally {
    loading.value = false
  }
}

const fetchTrend = async () => {
  if (!datasetId.value) {
    trendRows.value = []
    return
  }
  trendLoading.value = true
  try {
    const res = await api.get('/stats/quality-score', { params: { dataset_id: datasetId.value } })
    trendRows.value = res.data.data || []
    await nextTick()
    await renderTrend()
  } catch (e) {
    trendRows.value = []
    ElMessage.error('加载版本质量分对比失败')
  } finally {
    trendLoading.value = false
  }
}

const onDatasetChange = async () => {
  aiResult.value = null
  await fetchVersions()
  await Promise.all([loadVersionDetail(), fetchTrend()])
}

const reloadAll = async () => {
  await fetchDatasets()
  if (datasets.value.length > 0 && !datasets.value.some((d) => d.dataset_id === datasetId.value)) {
    datasetId.value = datasets.value[0].dataset_id
  }
  await fetchVersions()
  await Promise.all([loadVersionDetail(), fetchTrend()])
}

/** 渲染总分仪表盘（GaugeChart） */
const renderGauge = async () => {
  await nextTick()
  if (!gaugeRef.value) return
  if (!gaugeChart) gaugeChart = echarts.init(gaugeRef.value)
  const value = scoreInfo.value.score === null || scoreInfo.value.score === undefined
    ? 0
    : Number(scoreInfo.value.score)
  gaugeChart.setOption({
    series: [{
      type: 'gauge',
      startAngle: 210,
      endAngle: -30,
      min: 0,
      max: 100,
      splitNumber: 5,
      radius: '88%',
      progress: { roundCap:true, show: true, width: 16, itemStyle: { color: scoreColor.value } },
      axisLine: { roundCap:true, lineStyle: { width: 16, color: [[1, '#e9f1ee']] } },
      axisTick: { show: false },
      splitLine: { show:false },
      axisLabel: { distance: 18, fontSize: 10, color: '#738681' },
      pointer: { show: false },
      title: { offsetCenter: [0, '34%'], fontSize: 13, color: '#606266' },
      detail: {
        valueAnimation: true,
        fontSize: 38, fontWeight:600, color:'#163c34',
        offsetCenter: [0, '0%'],
        formatter: scoreInfo.value.score === null || scoreInfo.value.score === undefined ? '-' : '{value}',
      },
      data: [{ value, name: '质量总分' }],
    }],
  }, true)
  gaugeChart.resize()
}

/** 渲染八类规则雷达（RadarChart） */
const renderRadar = async () => {
  await nextTick()
  if (!radarRef.value) return
  if (!radarChart) radarChart = echarts.init(radarRef.value)
  const values = radarValues.value
  const maxVal = Math.max(1, ...values.map((v) => v))
  radarChart.setOption({
    tooltip: { trigger: 'item' },
    radar: {
      radius: '60%',
      axisLine: {lineStyle:{color:'#cde0da'}},
      splitLine: {lineStyle:{color:'#d3e6df'}},
      indicator: RULE_TYPES.map((r) => ({ name: r.label, max: maxVal })),
      axisName: { color: '#606266', fontSize: 11 },
      splitArea: { areaStyle: { color: ['#ecf8f3', '#f8fcfa'] } },
    },
    series: [{
      name: '规则命中异常数',
      type: 'radar',
      symbolSize: 5,
      areaStyle: { opacity: 0.28, color: '#07816b' },
      lineStyle: { color: '#07816b', width: 2 },
      itemStyle: { color: '#07816b' },
      data: [{ value: values, name: '命中异常数' }],
    }],
  }, true)
  radarChart.resize()
}

/** 渲染版本质量分对比柱状图（BarChart） */
const renderTrend = async () => {
  await nextTick()
  if (!trendRef.value || trendRows.value.length === 0) return
  if (!trendChart) trendChart = echarts.init(trendRef.value)

  // 同一版本多次运行只取当前值（current_score 是当前分数，与 run 行重复）
  const seen = new Map()
  trendRows.value.forEach((r) => {
    const key = r.version_id
    if (!seen.has(key)) {
      seen.set(key, {
        label: `${r.version_no}（${versionLabel(r.version_status)}）`,
        score: r.current_score == null ? null : Number(r.current_score),
      })
    }
  })
  const items = Array.from(seen.values())

  trendChart.setOption({
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' }, valueFormatter: (v) => `${Number(v).toFixed(2)} 分` },
    grid: { left: 56, right: 24, top: 30, bottom: 40 },
    xAxis: { type: 'category', data: items.map((i) => i.label), axisLabel: { interval: 0, rotate: items.length > 5 ? 20 : 0 } },
    yAxis: { type: 'value', name: '质量分', min: 0, max: 100 },
    series: [{
      name: '质量分',
      type: 'bar',
      barMaxWidth: 52,
      itemStyle: {borderRadius:[7,7,0,0]},
      data: items.map((i) => ({
        value: i.score,
        itemStyle: { color: i.score >= 95 ? '#169e80' : i.score >= 80 ? '#de8b31' : '#df6560' },
      })),
      label: { show: true, position: 'top', formatter: (p) => p.value == null ? "未评分" : Number(p.value).toFixed(1) },
    }],
  }, true)
  trendChart.resize()
}

/** 对当前版本重新执行质检（sp_run_quality_check 幂等重算） */
const runCheck = async () => {
  if (!versionId.value || !datasetId.value) return
  checking.value = true
  try {
    const res = await api.post(`/imports/${datasetId.value}/quality-check/${versionId.value}`)
    const data = res.data.data || {}
    ElMessage.success(`质检完成：得分 ${Number(data.score ?? 0).toFixed(2)}，异常 ${data.issues?.length || 0} 条`)
    await Promise.all([loadVersionDetail(), fetchTrend()])
  } catch (e) {
    ElMessage.error(e.apiMessage || '质检执行失败')
  } finally {
    checking.value = false
  }
}

/** 调 AI 生成质量诊断结论与治理建议 */
const generateAi = async () => {
  if (!versionId.value) return
  aiLoading.value = true
  try {
    const res = await api.post('/ai/quality-report', { version_id: versionId.value, use_fallback_only: false })
    aiResult.value = res.data.data || null
    ElMessage.success('AI 治理建议已生成')
  } catch (e) {
    ElMessage.error(e.apiMessage || '生成 AI 建议失败')
  } finally {
    aiLoading.value = false
  }
}

const handleResize = () => {
  if (gaugeChart) gaugeChart.resize()
  if (radarChart) radarChart.resize()
  if (trendChart) trendChart.resize()
}

onMounted(async () => {
  window.addEventListener('resize', handleResize)
  await fetchDatasets()
  if (datasets.value.length > 0) {
    datasetId.value = datasets.value[0].dataset_id
    await fetchVersions()
    await Promise.all([loadVersionDetail(), fetchTrend()])
  }
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', handleResize)
  if (gaugeChart) { gaugeChart.dispose(); gaugeChart = null }
  if (radarChart) { radarChart.dispose(); radarChart = null }
  if (trendChart) { trendChart.dispose(); trendChart = null }
})
</script>

<style scoped>
.qr-header { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; flex-wrap: wrap; }
.qr-sub { color: #999; font-size: 13px; margin: 6px 0 0; }
.qr-toolbar { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
.qr-stats { margin-top: 16px; }
.qr-stat {
  background: #fff;
  border: 1px solid #ebeef5;
  border-radius: 6px;
  padding: 16px;
  text-align: center;
  margin-bottom: 16px;
}
.qr-stat-value { font-size: 26px; font-weight: 600; color: #19342e; }
.qr-stat-label { margin-top: 6px; color: #738681; font-size: 13px; }
.qr-chart-card {
  background: #fff;
  border: 1px solid #ebeef5;
  border-radius: 6px;
  padding: 16px;
  margin-bottom: 16px;
}
.qr-chart-card h3 { margin: 0 0 8px; font-size: 15px; color: #19342e; }
.qr-hint { font-weight: 400; font-size: 12px; color: #a8abb2; }
.qr-chart-wrap { min-height: 260px; }
.qr-chart { width: 100%; height: 260px; }
.qr-chart-gauge { height: 260px; }
.qr-block { margin-top: 0; }
.qr-block-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; }
.qr-count { color: #738681; font-size: 13px; }
.qr-ai-label { font-weight: 600; margin-bottom: 8px; color: #19342e; }
.qr-ai-list { padding-left: 20px; color: #606266; line-height: 1.9; margin: 0; }
.qr-empty-tip { color: #738681; font-size: 13px; }
</style>
