<template>
  <div>
    <div class="page-card">
      <div class="dash-top">
        <h2>数据工作台</h2>
        <div>
          <el-button :loading="wbLoading" @click="fetchWorkbench">刷新概览</el-button>
          <el-button type="primary" @click="$router.push('/quality')">质量报告</el-button>
        </div>
      </div>

      <el-tabs v-model="activeTab" style="margin-top:8px">
        <!-- ==================== 工作台（新增：/stats/workbench） ==================== -->
        <el-tab-pane label="治理概览" name="workbench">
          <div class="today">
            <div v-for="[title,value] in [['数据集',datasets.length],['数据版本',wb.score_trend.length],['存在异常的版本',wb.anomaly_ranking.length],['未解决异常',wb.anomaly_ranking.reduce((n,r)=>n+r.open_count,0)]]" :key="title">
              <span>{{ title }}</span><b>{{wbLoading ? '—' : value}}</b>
            </div>
          </div>

          <router-link class="review-summary" v-if="reviewCounts" to="/reviews">
            <strong>实验复核</strong>
            <span>待分派 {{ reviewCounts.pending }}</span>
            <span>复核中 {{ reviewCounts.reviewing }}</span>
            <span>对照中 {{ reviewCounts.comparing }}</span>
            <span>已结案 {{ reviewCounts.closed }}</span>
            <b>进入复核 →</b>
          </router-link>
          <el-row :gutter="16">
            <el-col :span="14">
              <div class="dash-chart-card">
                <h3>各版本质量分</h3>
                <p class="chart-note">{{ wb.score_trend.filter(v => v.current_score == null).length }} 个版本尚无评分，图中留空</p>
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
            <el-col :span="10">
              <div class="dash-chart-card">
                <h3>未解决异常率排名</h3>
                <p class="chart-note">仅统计仍有未解决异常的版本</p>
                <div v-loading="wbLoading" class="dash-chart-wrap-inner">
                  <div v-show="wb.anomaly_ranking.length > 0" ref="wbRankRef" class="dash-chart" :class="{compact:wb.anomaly_ranking.length===1}"></div>
                  <router-link v-if="wb.anomaly_ranking.length===1" class="inspect" :to="'/versions/'+wb.anomaly_ranking[0].version_id+'/issues'">
                    <span>{{wb.anomaly_ranking[0].version_no}} 有 {{wb.anomaly_ranking[0].open_count}} 条待处理异常</span>
                    <b>查看明细 →</b>
                  </router-link>
                  <el-empty
                    v-if="!wbLoading && wb.anomaly_ranking.length === 0"
                    description="所有版本的异常均已处理"
                    :image-size="60"
                  />
                </div>
              </div>
            </el-col>
          </el-row>

          <div class="dash-chart-card">
            <h3>最近质检</h3>
            <el-table :data="wb.recent_runs" v-loading="wbLoading" stripe size="small">
              <el-table-column prop="run_id" label="运行ID" width="90" />
              <el-table-column prop="dataset_id" label="数据集ID" width="100" />
              <el-table-column prop="version_id" label="版本ID" width="100" />
              <el-table-column prop="score" label="质量分" width="100" align="right">
                <template #default="{ row }">{{ formatScore(row.score) }}</template>
              </el-table-column>
              <el-table-column prop="sample_total" label="样本数" width="100" align="right" />
              <el-table-column prop="issue_count" label="未解决异常" width="110" align="right" />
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
                <span :style="{ color: row.open_issue_count > 0 ? '#df6560' : '#169e80' }">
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
import { ref, watch, nextTick, onMounted, onBeforeUnmount } from 'vue'
import api from '../api'
import { ElMessage } from '../plugins/services'
import echarts from '../utils/echarts'

/** 当前激活的 tab（workbench / quality / trend / project） */
const activeTab = ref('workbench')

// ---------------- 工作台（/stats/workbench） ----------------
const wb = ref({ anomaly_ranking: [], score_trend: [], recent_runs: [] })
const wbLoading = ref(false)
const reviewCounts = ref(null)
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
  wbScoreChart.setOption({
    tooltip: {
      trigger: 'axis',
      valueFormatter: (v) => (v === null || v === undefined ? '-' : `${Number(v).toFixed(2)} 分`),
    },
    grid: { left: 42, right: 48, top: 30, bottom: 44 },
    xAxis: {
      type: 'category',
      boundaryGap: false,
      data: rows.map((r) => `${r.dataset_name} / ${r.version_no}`),
      axisLabel: {
        formatter: (_, i) => rows[i].version_no,
        hideOverlap:true, fontSize:12,
      },
    },
    yAxis: { type: 'value', min: 0, max: 100 },
    series: [{
      name: '当前质量分',
      type: 'line',
      smooth: true,
      symbolSize: 8,
      lineStyle: { color: '#07816b', width: 3 },
      itemStyle: { color: '#07816b' },
      areaStyle: { color: {
        type:'linear', x:0, y:0, x2:0, y2:1,
        colorStops:[{ offset:0, color:'#64d9b97a' },{ offset:1, color:'#64d9b903' }]
      }},
      data: rows.map((r) => r.current_score),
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
  wbRankChart.setOption({
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      formatter: (params) => {
        const p = Array.isArray(params) ? params[0] : params
        const row = items[p.dataIndex] || {}
        return `${row.dataset_name}/${row.version_no}<br/>异常率：${Number(row.issue_rate_pct || 0).toFixed(2)}%<br/>未解决异常：${row.open_count}`
      },
    },
    grid: { left: 10, right: 55, top: 16, bottom: 24, containLabel: true },
    xAxis: { type: 'value', max: 100, axisLabel:{ formatter: '{value}%' } },
    yAxis: {
      type: 'category',
      data: items.map((r) => `${r.dataset_name} · ${r.version_no}`),
      axisLabel: { fontSize: 11, width: 120, overflow: 'truncate' },
    },
    series: [{
      name: '异常率',
      type: 'bar',
      barMaxWidth: 18,
      showBackground: true, backgroundStyle:{color:'#f1f6f4',borderRadius:8},
      itemStyle: { color: '#ec9b52', borderRadius:8 },
      label: { show: true, position: 'right', formatter: (p) => `${Number(p.value).toFixed(1)}%` },
      data: items.map((r) => Number(r.issue_rate_pct || 0)),
    }],
  }, true)
  wbRankChart.resize()
}

/** 拉取工作台统计并渲染 */
const fetchWorkbench = async () => {
  wbLoading.value = true
  try {
    const [res, reviews] = await Promise.all([
      api.get('/stats/workbench'),
      api.get('/reviews', { params: { size: 1 } }).catch(() => null),
    ])
    reviewCounts.value = reviews?.data.data.counts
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
  qualityChart.setOption({
    title: { text: '各版本未解决异常分布', left: 'center', top: 0, textStyle: { fontSize: 14 } },
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    legend: { data: ['高异常', '中异常', '低异常'], top: 26 },
    grid: { left: 60, right: 24, top: 68, bottom: 32 },
    xAxis: {
      type: 'category',
      data: categories,
      axisLabel: { interval: 0 },
    },
    yAxis: { type: 'value', name: '异常数', minInterval: 1 },
    series: [
      {
        name: '高异常',
        type: 'bar',
        stack: 'open',
        barMaxWidth: 44,
        itemStyle: { color: '#df6560' },
        data: qualityRows.value.map((r) => Number(r.open_high) || 0),
      },
      {
        name: '中异常',
        type: 'bar',
        stack: 'open',
        barMaxWidth: 44,
        itemStyle: { color: '#de8b31' },
        data: qualityRows.value.map((r) => Number(r.open_medium) || 0),
      },
      {
        name: '低异常',
        type: 'bar',
        stack: 'open',
        barMaxWidth: 44,
        itemStyle: { color: '#738681' },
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

  trendChart.setOption({
    title: { text: '指标趋势', left: 'center', top: 0, textStyle: { fontSize: 14 } },
    tooltip: {
      trigger: 'axis',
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
    legend: { top: 26 },
    grid: { left: 60, right: 32, top: 68, bottom: 32 },
    xAxis: { type: 'category', data: xLabels, boundaryGap: false, axisLabel: { interval: 0 } },
    yAxis: { type: 'value', name: '指标值', scale: true },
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
  await Promise.all([fetchDatasets(), fetchWorkbench(), fetchQuality(), fetchProjectOverview(), loadMetricNames()])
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
.review-summary {
  display:flex; align-items:center; flex-wrap:wrap; gap:10px 22px;
  background:var(--rdg-primary-soft); border-radius:10px;
  margin:0 0 18px; padding:14px 18px; color:var(--rdg-text);
}
.review-summary b { margin-left:auto; color:var(--rdg-primary); }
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
  background: #fff;
  border: 1px solid #ebeef5;
  border-radius: 6px;
  padding: 14px 16px;
  margin-bottom: 16px;
}
.dash-chart-card h3 { margin: 0 0 8px; font-size: 15px; color: #19342e; }
.chart-note { font-size:12px; color:var(--muted); margin:-5px 3px 0 }
.dash-chart-wrap-inner { min-height:244px; }
.dash-chart-wrap-inner .dash-chart { height:244px }
.dash-chart-wrap-inner .compact { height:162px }
.inspect { display:flex; align-items:center; justify-content:space-between; padding:16px; border-radius:10px; background:#f1f8f5; gap:6px; font-size:13px }
.inspect b { color:var(--green); white-space:nowrap }
.inspect:hover { background:#e5f6ee }
.dash-top { display:flex; align-items:center; justify-content:space-between; gap:14px }
.today { display:grid; grid-template-columns:repeat(4,1fr); padding:22px 0; border-radius:14px; background:#eef8f4; margin-bottom:20px }
.today div { padding:0 24px; display:grid; gap:4px; color:#536861 }
.today div+div { border-left:1px solid #d9eae3 }
.today b { font-size:28px; color:#0a6553; font-weight:600 }
.today div:last-child b { color:#be702b }
.dash-chart-card h3 { font-size:16px; padding:5px 3px 10px }
@media(max-width:640px) {
 .today { grid-template-columns:repeat(2,1fr); gap:12px 0 }
 .today div { padding:0 13px }
 .dash-toolbar { flex-wrap:wrap }
 .dash-top h2 { font-size:18px }
}
</style>
