<template>
  <div>
    <div class="wb-hero">
      <div class="wb-hero-main">
        <h2>科研数据治理总览</h2>
        <p>实时观测版本质量得分、未解决异常分布、实验评测增益与最近质检流水</p>
      </div>
      <div class="wb-hero-stats">
        <div class="hero-kpi">
          <span class="hero-kpi-val">{{ datasets.length }}</span>
          <span class="hero-kpi-label">受管数据集</span>
        </div>
        <div class="hero-kpi">
          <span class="hero-kpi-val">{{ wb.score_trend.length }}</span>
          <span class="hero-kpi-label">已评版本数</span>
        </div>
        <div class="hero-kpi">
          <span class="hero-kpi-val is-teal">{{ latestAvgScore }}</span>
          <span class="hero-kpi-label">平均质量分</span>
        </div>
        <div class="hero-kpi">
          <span class="hero-kpi-val" :class="{ 'is-amber': wb.anomaly_ranking.length > 0 }">{{ wb.anomaly_ranking.length }}</span>
          <span class="hero-kpi-label">待治理版本</span>
        </div>
      </div>
    </div>

    <div class="page-card">
      <el-tabs v-model="activeTab">
        <!-- ==================== 工作台（新增：/stats/workbench） ==================== -->
        <el-tab-pane label="工作台" name="workbench">
          <div class="wb-quick">
            <span class="wb-quick-label">快捷入口</span>
            <el-button
              v-for="q in quickLinks"
              :key="q.path"
              size="small"
              plain
              @click="$router.push(q.path)"
            >{{ q.label }}</el-button>
            <span class="wb-quick-spacer"></span>
            <el-button type="primary" size="small" :loading="wbLoading" @click="fetchWorkbench">刷新</el-button>
          </div>

          <el-row :gutter="16">
            <el-col :xs="24" :md="13">
              <div class="dash-chart-card">
                <h3>治理总分趋势（各版本当前质量分）</h3>
                <div v-loading="wbLoading" class="dash-chart-wrap-inner">
                  <div v-show="wb.score_trend.length > 0" ref="wbScoreRef" class="dash-chart"></div>
                  <el-empty
                    v-if="!wbLoading && wb.score_trend.length === 0"
                    description="暂无治理总分数据"
                    :image-size="60"
                  />
                </div>
              </div>
            </el-col>
            <el-col :xs="24" :md="11">
              <div class="dash-chart-card">
                <h3>异常率排名（open 异常率最高）</h3>
                <div v-loading="wbLoading" class="dash-chart-wrap-inner">
                  <div v-show="wb.anomaly_ranking.length > 0" ref="wbRankRef" class="dash-chart"></div>
                  <el-empty
                    v-if="!wbLoading && wb.anomaly_ranking.length === 0"
                    description="当前没有 open 异常，异常率排名为空"
                    :image-size="60"
                  />
                </div>
              </div>
            </el-col>
          </el-row>

          <div class="dash-chart-card">
            <h3>最近质检（quality_check_run 最新 20 次）</h3>
            <el-table :data="wb.recent_runs" v-loading="wbLoading" stripe size="small">
              <el-table-column prop="run_id" label="运行ID" width="90" />
              <el-table-column prop="dataset_id" label="数据集ID" width="100" />
              <el-table-column prop="version_id" label="版本ID" width="100" />
              <el-table-column prop="score" label="质量分" width="100" align="right">
                <template #default="{ row }">{{ formatScore(row.score) }}</template>
              </el-table-column>
              <el-table-column prop="sample_total" label="样本数" width="100" align="right" />
              <el-table-column prop="issue_count" label="open异常" width="110" align="right" />
              <el-table-column prop="triggered_by" label="触发方式" width="120">
                <template #default="{ row }">
                  <el-tag :type="row.triggered_by === 'auto' ? 'warning' : 'info'" size="small" effect="plain">
                    {{ row.triggered_by === 'auto' ? '自动复检' : '手动质检' }}
                  </el-tag>
                </template>
              </el-table-column>
              <el-table-column label="运行时间" min-width="180">
                <template #default="{ row }">{{ formatDateTime(row.run_at) }}</template>
              </el-table-column>
            </el-table>
          </div>
        </el-tab-pane>

        <!-- ==================== 质检看板 ==================== -->
        <el-tab-pane label="质检看板" name="quality" lazy>
          <div class="dash-toolbar">
            <el-select
              v-model="qualityDatasetId"
              placeholder="选择数据集"
              style="width:240px"
              @change="fetchQuality"
            >
              <el-option label="全部数据集" value="" />
              <el-option
                v-for="d in datasets"
                :key="d.dataset_id"
                :label="d.name"
                :value="d.dataset_id"
              />
            </el-select>
            <el-button type="primary" :loading="qualityLoading" @click="fetchQuality">刷新</el-button>
            <el-button @click="exportDashboard">导出CSV</el-button>
          </div>

          <div v-loading="qualityLoading" class="dash-chart-wrap">
            <div v-show="qualityRows.length > 0" ref="qualityChartRef" class="dash-chart"></div>
            <el-empty
              v-if="!qualityLoading && qualityRows.length === 0"
              description="暂无数据"
              :image-size="80"
            />
          </div>

          <el-table :data="qualityRows" v-loading="qualityLoading" stripe class="dash-table">
            <el-table-column prop="dataset_name" label="数据集" min-width="140" show-overflow-tooltip />
            <el-table-column prop="version_no" label="版本号" width="110" />
            <el-table-column prop="version_status" label="状态" width="110">
              <template #default="{ row }">
                <el-tag :type="statusTagType(row.version_status)" size="small">
                  {{ row.version_status }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="sample_count" label="样本数" width="90" align="right" />
            <el-table-column prop="open_high" label="高异常" width="90" align="right" />
            <el-table-column prop="open_medium" label="中异常" width="90" align="right" />
            <el-table-column prop="open_low" label="低异常" width="90" align="right" />
            <el-table-column prop="repaired_count" label="已修复" width="90" align="right" />
            <el-table-column prop="waived_count" label="已豁免" width="90" align="right" />
            <el-table-column prop="total_issues" label="异常总数" width="100" align="right" />
            <el-table-column prop="issue_rate_pct" label="异常率" width="100" align="right">
              <template #default="{ row }">{{ formatPct(row.issue_rate_pct) }}</template>
            </el-table-column>
          </el-table>
        </el-tab-pane>

        <!-- ==================== 指标趋势 ==================== -->
        <el-tab-pane label="指标趋势" name="trend" lazy>
          <div class="dash-toolbar">
            <el-select
              v-model="metricName"
              placeholder="选择指标"
              style="width:240px"
              @change="fetchMetricTrend"
            >
              <el-option
                v-for="m in metricNames"
                :key="m"
                :label="m"
                :value="m"
              />
            </el-select>
            <el-button type="primary" :loading="trendLoading" @click="fetchMetricTrend">刷新</el-button>
          </div>

          <div v-loading="trendLoading" class="dash-chart-wrap">
            <div v-show="metricRows.length > 0" ref="trendChartRef" class="dash-chart"></div>
            <el-empty
              v-if="!trendLoading && metricRows.length === 0"
              description="暂无数据"
              :image-size="80"
            />
          </div>
        </el-tab-pane>

        <!-- ==================== 项目概览 ==================== -->
        <el-tab-pane label="项目概览" name="project" lazy>
          <div class="dash-toolbar">
            <el-button type="primary" :loading="projectLoading" @click="fetchProjectOverview">刷新</el-button>
          </div>

          <el-table :data="projectRows" v-loading="projectLoading" stripe class="dash-table">
            <el-table-column prop="project_id" label="项目ID" width="90" align="right" />
            <el-table-column prop="project_name" label="项目名称" min-width="160" show-overflow-tooltip />
            <el-table-column prop="owner_name" label="负责人" width="120" />
            <el-table-column prop="dataset_count" label="数据集数" width="100" align="right" />
            <el-table-column prop="version_count" label="版本数" width="90" align="right" />
            <el-table-column prop="released_version_count" label="已发布版本" width="110" align="right" />
            <el-table-column prop="experiment_count" label="实验数" width="90" align="right" />
            <el-table-column prop="open_issue_count" label="未关闭异常" width="120" align="right">
              <template #default="{ row }">
                <span :style="{ color: row.open_issue_count > 0 ? '#f56c6c' : '#67c23a' }">
                  {{ row.open_issue_count }}
                </span>
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>
      </el-tabs>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, watch, nextTick, onMounted, onBeforeUnmount } from 'vue'
import api from '../api'
import { ElMessage } from '../plugins/services'
import echarts, { getChartTokens } from '../utils/echarts'
import { currentTheme } from '../utils/theme'

/** 当前激活的 tab（workbench / quality / trend / project） */
const activeTab = ref('workbench')

/** 快捷入口（9 导航核心页） */
const quickLinks = [
  { label: '质量体检报告', path: '/quality' },
  { label: '项目管理', path: '/projects' },
  { label: '数据资产', path: '/datasets' },
  { label: '版本时间线', path: '/datasets' },
  { label: '实验管理', path: '/experiments' },
  { label: '数据血缘', path: '/lineage' },
  { label: 'AI智能助手', path: '/ai' },
  { label: '系统管理', path: '/system' },
]

// ---------------- 工作台（/stats/workbench） ----------------
const wb = ref({ anomaly_ranking: [], score_trend: [], recent_runs: [] })
const latestAvgScore = computed(() => {
  const rows = wb.value.score_trend || []
  if (!rows.length) return '-'
  const avg = rows.reduce((sum, r) => sum + Number(r.current_score ?? 0), 0) / rows.length
  return avg.toFixed(1)
})
const wbLoading = ref(false)
const wbScoreRef = ref(null)
const wbRankRef = ref(null)
let wbScoreChart = null
let wbRankChart = null

// ---------------- 质检看板 ----------------
const datasets = ref([])
const qualityDatasetId = ref('')
const qualityRows = ref([])
const qualityLoading = ref(false)
const qualityChartRef = ref(null)
let qualityChart = null

// ---------------- 指标趋势 ----------------
const metricNames = ref([])
const metricName = ref('')
const metricRows = ref([])
const trendLoading = ref(false)
const trendChartRef = ref(null)
let trendChart = null
/** 缓存 分组键（metric_name/split） -> (版本号 -> 行数据)，供 tooltip 读取 delta */
let trendGroups = new Map()

// ---------------- 项目概览 ----------------
const projectRows = ref([])
const projectLoading = ref(false)

/** 数字百分比格式化，空值显示 - */
const formatPct = (v) => {
  if (v === null || v === undefined || v === '') return '-'
  const num = Number(v)
  return Number.isFinite(num) ? `${num.toFixed(2)}%` : '-'
}

/** 质量分格式化 */
const formatScore = (v) => {
  if (v === null || v === undefined || v === '') return '-'
  const num = Number(v)
  return Number.isFinite(num) ? num.toFixed(2) : '-'
}

/** 时间格式化（兼容 'YYYY-MM-DD HH:MM:SS' 与 ISO 字符串） */
const formatDateTime = (d) => (d ? new Date(String(d).replace(' ', 'T')).toLocaleString('zh-CN') : '-')

/** 版本状态对应的 el-tag 颜色 */
const statusTagType = (status) => {
  if (status === 'released') return 'success'
  if (status === 'draft') return 'info'
  return 'warning'
}

/** 加载数据集下拉选项，失败不影响其他 tab */
const fetchDatasets = async () => {
  try {
    const res = await api.get('/datasets')
    datasets.value = res.data.data || []
  } catch (e) {
    datasets.value = []
    ElMessage.error('加载数据集列表失败')
  }
}

// ---------------- 工作台渲染 ----------------

/** 治理总分趋势折线（每版本当前质量分） */
const renderWbScore = async () => {
  await nextTick()
  if (!wbScoreRef.value || wb.value.score_trend.length === 0) return
  if (wbScoreRef.value.offsetWidth === 0) return
  if (!wbScoreChart) wbScoreChart = echarts.init(wbScoreRef.value)
  const rows = wb.value.score_trend
  const tk = getChartTokens()
  wbScoreChart.setOption({
    tooltip: {
      trigger: 'axis',
      backgroundColor: tk.tooltipBg,
      borderColor: tk.tooltipBorder,
      textStyle: { color: tk.tooltipText },
      valueFormatter: (v) => (v === null || v === undefined ? '-' : `${Number(v).toFixed(2)} 分`),
    },
    grid: { left: 52, right: 48, top: 30, bottom: 56, containLabel: true },
    xAxis: {
      type: 'category',
      boundaryGap: false,
      data: rows.map((r) => `${r.dataset_name}/${r.version_no}`),
      axisLine: { lineStyle: { color: tk.axisLine } },
      axisLabel: { interval: 0, rotate: rows.length > 5 ? 25 : 0, fontSize: 11, color: tk.muted },
    },
    yAxis: {
      type: 'value',
      name: '质量分',
      min: 0,
      max: 100,
      nameTextStyle: { color: tk.muted },
      axisLabel: { color: tk.muted },
      splitLine: { lineStyle: { color: tk.splitLine, type: 'dashed' } },
    },
    series: [{
      name: '当前质量分',
      type: 'line',
      smooth: true,
      symbolSize: 8,
      lineStyle: { color: tk.primary, width: 2.5 },
      itemStyle: { color: tk.primary },
      areaStyle: { color: tk.primaryArea },
      data: rows.map((r) => Number(r.current_score ?? 0)),
    }],
  }, true)
  wbScoreChart.resize()
}

/** 异常率排名柱状（横向柱，按 issue_rate_pct 降序） */
const renderWbRank = async () => {
  await nextTick()
  if (!wbRankRef.value || wb.value.anomaly_ranking.length === 0) return
  if (wbRankRef.value.offsetWidth === 0) return
  if (!wbRankChart) wbRankChart = echarts.init(wbRankRef.value)
  // 横向柱图：反转使榜首显示在最上方
  const items = wb.value.anomaly_ranking.slice().reverse()
  const tk = getChartTokens()
  wbRankChart.setOption({
    tooltip: {
      trigger: 'axis',
      backgroundColor: tk.tooltipBg,
      borderColor: tk.tooltipBorder,
      textStyle: { color: tk.tooltipText },
      axisPointer: { type: 'shadow' },
      formatter: (params) => {
        const p = Array.isArray(params) ? params[0] : params
        const row = items[p.dataIndex] || {}
        return `${row.dataset_name}/${row.version_no}<br/>异常率：${Number(row.issue_rate_pct || 0).toFixed(2)}%<br/>open 异常：${row.open_count}`
      },
    },
    grid: { left: 8, right: 48, top: 16, bottom: 24, containLabel: true },
    xAxis: {
      type: 'value',
      name: '%',
      splitNumber: 2,
      max: (v) => Math.min(100, Math.ceil(v.max) + 5),
      nameTextStyle: { color: tk.muted },
      axisLabel: { color: tk.muted, hideOverlap: true },
      splitLine: { lineStyle: { color: tk.splitLine, type: 'dashed' } },
    },
    yAxis: {
      type: 'category',
      data: items.map((r) => `${r.dataset_name}/${r.version_no}`),
      axisLine: { lineStyle: { color: tk.axisLine } },
      axisLabel: { fontSize: 11, width: 100, overflow: 'truncate', color: tk.muted },
    },
    series: [{
      name: '异常率',
      type: 'bar',
      barMaxWidth: 20,
      itemStyle: { color: tk.danger, borderRadius: [0, 6, 6, 0] },
      label: { show: true, position: 'right', color: tk.text, formatter: (p) => `${Number(p.value).toFixed(1)}%` },
      data: items.map((r) => Number(r.issue_rate_pct || 0)),
    }],
  }, true)
  wbRankChart.resize()
}

/** 拉取工作台统计并渲染 */
const fetchWorkbench = async () => {
  wbLoading.value = true
  try {
    const res = await api.get('/stats/workbench')
    const data = res.data.data || {}
    wb.value = {
      anomaly_ranking: data.anomaly_ranking || [],
      score_trend: data.score_trend || [],
      recent_runs: data.recent_runs || [],
    }
    await renderWbScore()
    await renderWbRank()
  } catch (e) {
    wb.value = { anomaly_ranking: [], score_trend: [], recent_runs: [] }
    ElMessage.error(e.apiMessage || '加载工作台统计失败')
  } finally {
    wbLoading.value = false
  }
}

// ---------------- 质检看板渲染 ----------------

/**
 * 渲染质检堆叠柱状图（高/中/低 open 异常数）。
 * 图表所在 tab 未激活时（宽度为 0）跳过，待切回该 tab 时再渲染。
 */
const renderQualityChart = async () => {
  await nextTick()
  if (!qualityChartRef.value || qualityRows.value.length === 0) return
  if (qualityChartRef.value.offsetWidth === 0) return
  if (!qualityChart) {
    qualityChart = echarts.init(qualityChartRef.value)
  }
  const categories = qualityRows.value.map((r) => r.version_no)
  const tk = getChartTokens()
  qualityChart.setOption({
    title: { text: '各版本 Open 异常分布', left: 'center', top: 0, textStyle: { fontSize: 14, color: tk.text } },
    tooltip: {
      trigger: 'axis',
      backgroundColor: tk.tooltipBg,
      borderColor: tk.tooltipBorder,
      textStyle: { color: tk.tooltipText },
      axisPointer: { type: 'shadow' },
    },
    legend: { data: ['高异常', '中异常', '低异常'], top: 26, textStyle: { color: tk.muted } },
    grid: { left: 60, right: 24, top: 68, bottom: 32 },
    xAxis: {
      type: 'category',
      data: categories,
      axisLine: { lineStyle: { color: tk.axisLine } },
      axisLabel: { interval: 0, color: tk.muted },
    },
    yAxis: {
      type: 'value',
      name: '异常数',
      minInterval: 1,
      nameTextStyle: { color: tk.muted },
      axisLabel: { color: tk.muted },
      splitLine: { lineStyle: { color: tk.splitLine, type: 'dashed' } },
    },
    series: [
      {
        name: '高异常',
        type: 'bar',
        stack: 'open',
        barMaxWidth: 40,
        itemStyle: { color: tk.danger },
        data: qualityRows.value.map((r) => Number(r.open_high) || 0),
      },
      {
        name: '中异常',
        type: 'bar',
        stack: 'open',
        barMaxWidth: 40,
        itemStyle: { color: tk.amber },
        data: qualityRows.value.map((r) => Number(r.open_medium) || 0),
      },
      {
        name: '低异常',
        type: 'bar',
        stack: 'open',
        barMaxWidth: 40,
        itemStyle: { color: tk.muted, borderRadius: [4, 4, 0, 0] },
        data: qualityRows.value.map((r) => Number(r.open_low) || 0),
      },
    ],
  }, true)
  qualityChart.resize()
}

/** 拉取质检看板数据（可按数据集过滤） */
const fetchQuality = async () => {
  qualityLoading.value = true
  try {
    const params = {}
    if (qualityDatasetId.value !== '' && qualityDatasetId.value !== null && qualityDatasetId.value !== undefined) {
      params.dataset_id = qualityDatasetId.value
    }
    const res = await api.get('/stats/quality-dashboard', { params })
    qualityRows.value = res.data.data || []
    await renderQualityChart()
  } catch (e) {
    qualityRows.value = []
    ElMessage.error('加载质检看板失败')
  } finally {
    qualityLoading.value = false
  }
}

/**
 * 渲染指标趋势折线图：x 轴为按 created_at 排序后的 version_no，
 * series 按 metric_name + '/' + split 分组。
 */
const renderTrendChart = async () => {
  await nextTick()
  if (!trendChartRef.value || metricRows.value.length === 0) return
  if (trendChartRef.value.offsetWidth === 0) return
  if (!trendChart) {
    trendChart = echarts.init(trendChartRef.value)
  }

  const sorted = metricRows.value
    .slice()
    .sort((a, b) => new Date(a.created_at).getTime() - new Date(b.created_at).getTime())

  const xLabels = []
  sorted.forEach((r) => {
    if (!xLabels.includes(r.version_no)) xLabels.push(r.version_no)
  })

  const groups = new Map()
  sorted.forEach((r) => {
    const key = `${r.metric_name}/${r.split}`
    if (!groups.has(key)) groups.set(key, new Map())
    groups.get(key).set(r.version_no, r)
  })
  trendGroups = groups

  const series = []
  groups.forEach((rowMap, key) => {
    series.push({
      name: key,
      type: 'line',
      smooth: true,
      symbolSize: 8,
      connectNulls: true,
      data: xLabels.map((label) => {
        const row = rowMap.get(label)
        if (!row || row.metric_value === null || row.metric_value === undefined) return null
        const num = Number(row.metric_value)
        return Number.isFinite(num) ? num : null
      }),
      label: { show: true, formatter: (p) => (p.value === null ? '' : p.value) },
    })
  })

  const tk = getChartTokens()
  trendChart.setOption({
    color: tk.palette,
    title: { text: '指标趋势', left: 'center', top: 0, textStyle: { fontSize: 14, color: tk.text } },
    tooltip: {
      trigger: 'axis',
      backgroundColor: tk.tooltipBg,
      borderColor: tk.tooltipBorder,
      textStyle: { color: tk.tooltipText },
      formatter: (params) => {
        const list = Array.isArray(params) ? params : [params]
        if (list.length === 0) return ''
        const lines = [`版本 ${list[0].axisValue}`]
        list.forEach((p) => {
          const rowMap = trendGroups.get(p.seriesName)
          const row = rowMap ? rowMap.get(p.axisValue) : null
          const valueText = p.value === null || p.value === undefined ? '—' : p.value
          const deltaText = row && row.delta !== null && row.delta !== undefined
            ? `Δ ${Number(row.delta).toFixed(4)}`
            : '基准'
          lines.push(`${p.marker}${p.seriesName}：${valueText}（${deltaText}）`)
        })
        return lines.join('<br/>')
      },
    },
    legend: { top: 26, textStyle: { color: tk.muted } },
    grid: { left: 60, right: 32, top: 68, bottom: 32 },
    xAxis: {
      type: 'category',
      data: xLabels,
      boundaryGap: false,
      axisLine: { lineStyle: { color: tk.axisLine } },
      axisLabel: { interval: 0, color: tk.muted },
    },
    yAxis: {
      type: 'value',
      name: '指标值',
      scale: true,
      nameTextStyle: { color: tk.muted },
      axisLabel: { color: tk.muted },
      splitLine: { lineStyle: { color: tk.splitLine, type: 'dashed' } },
    },
    series,
  }, true)
  trendChart.resize()
}

/** 从接口数据中提取可用指标名（去重），用于下拉选项 */
const loadMetricNames = async () => {
  try {
    const res = await api.get('/stats/metric-trend')
    const rows = res.data.data || []
    const names = []
    rows.forEach((r) => {
      if (r.metric_name && !names.includes(r.metric_name)) names.push(r.metric_name)
    })
    metricNames.value = names
    if (!metricName.value && names.length > 0) {
      metricName.value = names[0]
    }
  } catch (e) {
    ElMessage.error('加载指标列表失败')
  }
}

/** 拉取指标趋势数据（按 metric_name 过滤，未选择时不传该参数） */
const fetchMetricTrend = async () => {
  trendLoading.value = true
  try {
    const params = {}
    if (metricName.value) params.metric_name = metricName.value
    const res = await api.get('/stats/metric-trend', { params })
    const rows = res.data.data || []
    metricRows.value = rows
    // 兜底：若指标下拉为空，用本次结果补全选项
    if (metricNames.value.length === 0) {
      const names = []
      rows.forEach((r) => {
        if (r.metric_name && !names.includes(r.metric_name)) names.push(r.metric_name)
      })
      metricNames.value = names
      if (!metricName.value && names.length > 0) metricName.value = names[0]
    }
    await renderTrendChart()
  } catch (e) {
    metricRows.value = []
    ElMessage.error('加载指标趋势失败')
  } finally {
    trendLoading.value = false
  }
}

/** 导出质检看板 CSV（带过滤参数） */
const exportDashboard = async () => {
  try {
    const params = {}
    if (qualityDatasetId.value !== '' && qualityDatasetId.value !== null && qualityDatasetId.value !== undefined) {
      params.dataset_id = qualityDatasetId.value
    }
    const res = await api.get('/stats/export', { params, responseType: 'blob' })
    const url = URL.createObjectURL(new Blob([res.data], { type: 'text/csv;charset=utf-8' }))
    const a = document.createElement('a')
    a.href = url
    a.download = 'quality-dashboard.csv'
    document.body.appendChild(a)
    a.click()
    document.body.removeChild(a)
    URL.revokeObjectURL(url)
    ElMessage.success('看板已导出')
  } catch (e) {
    ElMessage.error('导出失败')
  }
}

const fetchProjectOverview = async () => {
  projectLoading.value = true
  try {
    const res = await api.get('/stats/project-overview')
    projectRows.value = res.data.data || []
  } catch (e) {
    projectRows.value = []
    ElMessage.error('加载项目概览失败')
  } finally {
    projectLoading.value = false
  }
}

/** 窗口尺寸变化时同步图表尺寸 */
const handleResize = () => {
  if (wbScoreChart) wbScoreChart.resize()
  if (wbRankChart) wbRankChart.resize()
  if (qualityChart) qualityChart.resize()
  if (trendChart) trendChart.resize()
}

// 主题切换时重绘已渲染的图表
watch(currentTheme, async () => {
  await nextTick()
  if (activeTab.value === 'workbench') {
    await renderWbScore()
    await renderWbRank()
  } else if (activeTab.value === 'quality') {
    await renderQualityChart()
  } else if (activeTab.value === 'trend') {
    await renderTrendChart()
  }
})

// 切换 tab 后让隐藏期间未初始化的图表完成渲染
watch(activeTab, async (name) => {
  await nextTick()
  if (name === 'workbench') {
    if (wbScoreChart) wbScoreChart.resize()
    else await renderWbScore()
    if (wbRankChart) wbRankChart.resize()
    else await renderWbRank()
  } else if (name === 'quality') {
    if (qualityChart) qualityChart.resize()
    else await renderQualityChart()
  } else if (name === 'trend') {
    if (trendChart) trendChart.resize()
    else await renderTrendChart()
  }
})

onMounted(async () => {
  window.addEventListener('resize', handleResize)
  await fetchDatasets()
  await fetchWorkbench()
  await fetchQuality()
  await fetchProjectOverview()
  await loadMetricNames()
  await fetchMetricTrend()
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', handleResize)
  if (wbScoreChart) { wbScoreChart.dispose(); wbScoreChart = null }
  if (wbRankChart) { wbRankChart.dispose(); wbRankChart = null }
  if (qualityChart) { qualityChart.dispose(); qualityChart = null }
  if (trendChart) { trendChart.dispose(); trendChart = null }
})
</script>

<style scoped>
.wb-hero {
  background: var(--rdg-hero-bg);
  border: 1px solid rgba(148, 163, 184, 0.22);
  border-radius: var(--rdg-radius-lg);
  padding: 20px 24px;
  margin-bottom: 16px;
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 20px;
  flex-wrap: wrap;
  box-shadow: var(--rdg-shadow-md);
}

.wb-hero-main h2 {
  margin: 0 0 6px;
  font-size: 20px;
  font-weight: 700;
  color: var(--rdg-hero-text);
}

.wb-hero-main p {
  margin: 0;
  font-size: 13px;
  color: var(--rdg-hero-muted);
}

.wb-hero-stats {
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
}

.hero-kpi {
  min-width: 112px;
  padding: 10px 14px;
  border-radius: 10px;
  background: rgba(15, 23, 42, 0.45);
  border: 1px solid rgba(148, 163, 184, 0.22);
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.hero-kpi-val {
  font-size: 22px;
  font-weight: 700;
  color: #f8fafc;
  font-variant-numeric: tabular-nums;
  line-height: 1.2;
}

.hero-kpi-val.is-teal {
  color: #5eead4;
}

.hero-kpi-val.is-amber {
  color: #fbbf24;
}

.hero-kpi-label {
  font-size: 11.5px;
  color: #b7cede;
}

.dash-toolbar {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 16px;
}
.dash-chart-wrap {
  min-height: 320px;
  margin-bottom: 8px;
}
.dash-chart {
  width: 100%;
  height: 320px;
}
.dash-table {
  margin-top: 8px;
}
.dash-chart-card {
  background: var(--rdg-surface-muted);
  border: 1px solid var(--rdg-border);
  border-radius: var(--rdg-radius-md);
  padding: 16px 18px;
  margin-bottom: 16px;
}
.dash-chart-card h3 {
  margin: 0 0 10px;
  font-size: 14.5px;
  font-weight: 600;
  color: var(--rdg-text);
}
.dash-chart-wrap-inner { min-height: 300px; }
.dash-chart-wrap-inner .dash-chart { height: 300px; }
.wb-quick {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  padding: 10px 14px;
  background: var(--rdg-surface-muted);
  border: 1px solid var(--rdg-border-light);
  border-radius: 8px;
  margin-bottom: 16px;
}
.wb-quick-label { color: var(--rdg-text-muted); font-size: 12.5px; font-weight: 600; margin-right: 4px; }
.wb-quick-spacer { flex: 1; }
</style>
