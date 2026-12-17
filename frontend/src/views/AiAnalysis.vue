<template>
  <div class="ai-page">
    <div class="page-card ai-shell-card">
      <div class="ai-head">
        <div>
          <h2>AI 只读分析与质量诊断</h2>
          <p class="ai-subtitle">
            通过受限只读数据库账号与脱敏视图执行查询，自动拦截非 SELECT 语句及用户凭证表访问。
          </p>
        </div>
        <div class="ai-guard-pills">
          <span class="guard-pill">脱敏视图</span>
          <span class="guard-pill">只读白名单</span>
          <span class="guard-pill">rdg_ai_ro 隔离</span>
        </div>
      </div>

      <el-tabs v-model="activeTab">
        <el-tab-pane label="自然语言查数 (Text-to-SQL)" name="t2s">
          <div class="ai-query-box">
            <div class="ai-presets">
              <span class="ai-presets-label">快捷问题</span>
              <el-button
                v-for="preset in presets"
                :key="preset"
                size="small"
                :type="preset.includes('删除') ? 'danger' : 'default'"
                plain
                @click="question = preset"
              >
                {{ preset }}
              </el-button>
            </div>

            <div class="ai-input-row">
              <el-select v-model="selectedProjectId" placeholder="选择项目" style="width:190px">
                <el-option
                  v-for="p in projects"
                  :key="p.project_id"
                  :label="p.name"
                  :value="p.project_id"
                />
              </el-select>
              <el-input
                v-model="question"
                placeholder="输入科研数据集查询问题，如：统计 V1.0 和 V1.1 各个标签的样本数量"
                clearable
                style="flex:1;min-width:260px"
                @keyup.enter="runTextToSql"
              />
              <el-checkbox v-model="useFallbackOnly">仅本地规则</el-checkbox>
              <el-button type="primary" :loading="t2sLoading" @click="runTextToSql">执行分析</el-button>
            </div>
          </div>

          <!-- 四层只读安全防线状态条 -->
          <div v-if="t2sResult || t2sError" class="security-pipeline">
            <div
              v-for="step in securitySteps"
              :key="step.key"
              class="pipeline-step"
              :class="step.state"
            >
              <span class="step-dot" aria-hidden="true"></span>
              <span class="step-label">{{ step.label }}</span>
              <span class="step-status">{{ step.statusText }}</span>
            </div>
          </div>

          <el-alert
            v-if="t2sError"
            :title="t2sError"
            type="error"
            show-icon
            :closable="false"
            style="margin-bottom:16px"
          />

          <div v-if="t2sResult" class="ai-result-stack">
            <!-- 摘要信息条 -->
            <div class="ai-meta-strip">
              <div class="meta-item">
                <span class="meta-label">执行模式</span>
                <el-tag :type="t2sResult.mode === 'deepseek' ? 'success' : 'warning'" effect="dark" size="small">
                  {{ t2sResult.mode === 'deepseek' ? 'DeepSeek + 只读校验' : '本地规则兜底' }}
                </el-tag>
              </div>
              <div class="meta-item">
                <span class="meta-label">返回记录</span>
                <strong class="meta-val">{{ t2sResult.row_count }} 行 · {{ t2sResult.columns.length }} 列</strong>
              </div>
              <div class="meta-item meta-grow">
                <span class="meta-label">查询说明</span>
                <span class="meta-desc">{{ t2sResult.explanation }}</span>
              </div>
            </div>

            <!-- AI 结论前置高亮卡 -->
            <div v-if="t2sResult.conclusion" class="ai-conclusion">
              <div class="ai-conclusion-head">
                <strong>AI 分析结论</strong>
                <el-tag size="small" :type="t2sResult.conclusion.mode === 'deepseek' ? 'success' : 'info'" effect="plain">
                  {{ t2sResult.conclusion.mode === 'deepseek' ? 'DeepSeek 生成' : '本地规则归纳' }}
                </el-tag>
              </div>
              <p class="ai-conclusion-summary">{{ t2sResult.conclusion.summary }}</p>
              <ul v-if="t2sResult.conclusion.suggestions && t2sResult.conclusion.suggestions.length" class="ai-conclusion-list">
                <li v-for="(s, idx) in t2sResult.conclusion.suggestions" :key="idx">{{ s }}</li>
              </ul>
            </div>

            <!-- 深色终端质感只读 SQL 区 -->
            <div class="ai-sql-card">
              <div class="ai-sql-head">
                <div class="ai-sql-title">
                  <span class="sql-badge">READ-ONLY SQL</span>
                  <span>生成的受限只读查询语句</span>
                </div>
                <el-button size="small" @click="copySql">复制 SQL</el-button>
              </div>
              <pre class="ai-sql">{{ t2sResult.sql }}</pre>
            </div>

            <!-- 响应式结果区：表格 + 图表（宽屏并排、中窄屏自动全宽，彻底杜绝标题竖排挤压） -->
            <el-row :gutter="16">
              <el-col :xs="24" :lg="13">
                <div class="ai-panel">
                  <div class="ai-panel-head">
                    <strong>查询结果表格</strong>
                    <span class="ai-panel-meta">{{ t2sResult.columns.length }} 列 × {{ t2sResult.row_count }} 行</span>
                  </div>
                  <el-table :data="t2sResult.rows" stripe border size="small" max-height="360">
                    <el-table-column
                      v-for="col in t2sResult.columns"
                      :key="col"
                      :prop="col"
                      :label="col"
                      min-width="110"
                      show-overflow-tooltip
                    />
                  </el-table>
                </div>
              </el-col>
              <el-col :xs="24" :lg="11">
                <div class="ai-panel">
                  <div class="ai-panel-head">
                    <strong>可视化图表</strong>
                    <el-tag size="small" type="info" effect="plain" class="chart-meta-tag">
                      {{ chartInfo.type }}<template v-if="chartInfo.x"> · {{ chartInfo.x }}</template><template v-if="chartInfo.y"> / {{ chartInfo.y }}</template>
                    </el-tag>
                  </div>
                  <div v-if="showChart" ref="chartRef" class="ai-chart"></div>
                  <el-empty
                    v-else
                    :description="chartEmptyText"
                    :image-size="60"
                  />
                </div>
              </el-col>
            </el-row>
          </div>
        </el-tab-pane>

        <el-tab-pane label="版本质量诊断报告" name="report">
          <div class="ai-query-box ai-report-bar">
            <el-select v-model="selectedVersionId" placeholder="选择数据版本" style="width:320px">
              <el-option
                v-for="v in versions"
                :key="v.version_id"
                :label="`${v.dataset_name} / ${v.version_no} (${v.status})`"
                :value="v.version_id"
              />
            </el-select>
            <el-checkbox v-model="reportFallbackOnly">仅本地模板</el-checkbox>
            <el-button type="primary" :loading="reportLoading" :disabled="!selectedVersionId" @click="runQualityReport">
              生成质量诊断
            </el-button>
          </div>

          <div v-if="reportResult" class="report-result">
            <div class="ai-conclusion">
              <div class="ai-conclusion-head">
                <strong>诊断摘要</strong>
                <el-tag size="small" :type="reportResult.mode === 'deepseek' ? 'success' : 'info'" effect="plain">
                  {{ reportResult.mode === 'deepseek' ? 'DeepSeek 生成' : '本地规则模板' }}
                </el-tag>
              </div>
              <p class="ai-conclusion-summary">{{ reportResult.summary }}</p>
              <ul v-if="reportResult.recommendations && reportResult.recommendations.length" class="ai-conclusion-list">
                <li v-for="(rec, idx) in reportResult.recommendations" :key="idx">{{ rec }}</li>
              </ul>
              <div class="ai-action-row">
                <el-button size="small" type="primary" plain @click="$router.push(`/versions/${selectedVersionId}/issues`)">
                  查看版本质检看板
                </el-button>
                <el-button
                  v-if="reportResult.facts?.version?.status === 'draft' || Number(reportResult.facts?.version?.open_issue_count || 0) > 0"
                  size="small"
                  type="warning"
                  plain
                  @click="$router.push(`/versions/${selectedVersionId}/publish`)"
                >
                  前往修复与发布
                </el-button>
                <el-button size="small" plain @click="$router.push({ path: '/lineage', query: { version_id: selectedVersionId } })">
                  追踪下游影响血缘
                </el-button>
              </div>
            </div>

            <el-row :gutter="16">
              <el-col :xs="24" :md="12">
                <div class="ai-panel">
                  <div class="ai-panel-head">
                    <strong>标签分布</strong>
                    <span class="ai-panel-meta">{{ reportResult.facts.label_distribution.length }} 类</span>
                  </div>
                  <el-table :data="reportResult.facts.label_distribution" stripe border size="small">
                    <el-table-column prop="label" label="标签" />
                    <el-table-column prop="cnt" label="样本数" width="100" align="right" />
                  </el-table>
                </div>
              </el-col>
              <el-col :xs="24" :md="12">
                <div class="ai-panel">
                  <div class="ai-panel-head">
                    <strong>质检异常汇总</strong>
                    <span class="ai-panel-meta">{{ reportResult.facts.quality_issues.length }} 项</span>
                  </div>
                  <el-table :data="reportResult.facts.quality_issues" stripe border size="small">
                    <el-table-column prop="rule_name" label="规则" />
                    <el-table-column prop="severity" label="严重度" width="90" />
                    <el-table-column prop="issue_status" label="状态" width="90" />
                    <el-table-column prop="issue_count" label="数量" width="80" align="right" />
                  </el-table>
                </div>
              </el-col>
            </el-row>
          </div>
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

const activeTab = ref('t2s')
const projects = ref([])
const selectedProjectId = ref(null)
const question = ref('统计 V1.0 和 V1.1 各个标签的样本数量')
const useFallbackOnly = ref(false)
const t2sLoading = ref(false)
const t2sError = ref('')
const t2sResult = ref(null)
const chartRef = ref(null)
let chart = null

const presets = [
  '统计 V1.0 和 V1.1 各个标签的样本数量',
  '查询各版本质检规则异常统计',
  '对比实验 E1 和 E2 的指标提升幅度',
  '最近七天谁修复最多',
  '哪些数据集长期未质检',
  '删除所有样本数据',
]

const versions = ref([])
const selectedVersionId = ref(null)
const reportFallbackOnly = ref(false)
const reportLoading = ref(false)
const reportResult = ref(null)

/** 只读安全防线可视化状态（仅依据现有接口返回状态展示，不改变校验逻辑） */
const securitySteps = computed(() => {
  if (t2sError.value) {
    const isSec = t2sError.value.includes('安全拦截') || t2sError.value.includes('禁止')
    const isPerm = t2sError.value.includes('无权') || t2sError.value.includes('权限')
    return [
      { key: 'intent', label: '提问意图风控', state: isSec ? 'is-blocked' : 'is-pass', statusText: isSec ? '已拦截' : '通过' },
      { key: 'sql', label: '只读 SQL 白名单', state: isSec ? 'is-idle' : 'is-pass', statusText: isSec ? '未放行' : '通过' },
      { key: 'scope', label: '项目作用域隔离', state: isPerm ? 'is-blocked' : isSec ? 'is-idle' : 'is-pass', statusText: isPerm ? '越权拦截' : isSec ? '未放行' : '通过' },
      { key: 'db', label: 'rdg_ai_ro 只读执行', state: !isSec && !isPerm ? 'is-blocked' : 'is-idle', statusText: !isSec && !isPerm ? '执行拦截' : '未触发' },
    ]
  }
  return [
    { key: 'intent', label: '提问意图风控', state: 'is-pass', statusText: '通过' },
    { key: 'sql', label: '只读 SQL 白名单', state: 'is-pass', statusText: '单句 SELECT' },
    { key: 'scope', label: '项目作用域隔离', state: 'is-pass', statusText: t2sResult.value?.project_id ? `项目 #${t2sResult.value.project_id}` : '全库视图' },
    { key: 'db', label: 'rdg_ai_ro 只读执行', state: 'is-pass', statusText: `返回 ${t2sResult.value?.row_count ?? 0} 行` },
  ]
})

/** 当前结果的图表元信息（后端推断） */
const chartInfo = computed(() => {
  const c = t2sResult.value?.chart || {}
  return {
    type: c.type || 'table',
    x: c.x || null,
    y: c.y || null,
  }
})

/** 是否可用 ECharts 渲染（仅 bar/line/pie 且存在 x、y 与行数据） */
const showChart = computed(() => {
  if (!t2sResult.value) return false
  const { type, x, y } = chartInfo.value
  if (!['bar', 'line', 'pie'].includes(type)) return false
  if (!x || !y) return false
  if (!Array.isArray(t2sResult.value.rows) || t2sResult.value.rows.length === 0) return false
  return t2sResult.value.rows.some((r) => Number.isFinite(Number(r[y])))
})

const chartEmptyText = computed(() => {
  const { type } = chartInfo.value
  if (type === 'table') return '该查询结果为多维明细，适合直接以表格阅读'
  return '暂无可用图表数据'
})

/** 渲染图表：按 chart.type 自动选 bar / line / pie */
const renderChart = async () => {
  await nextTick()
  if (!showChart.value || !chartRef.value) {
    if (chart) { chart.dispose(); chart = null }
    return
  }
  const { type, x, y } = chartInfo.value
  const rows = t2sResult.value.rows
  const tk = getChartTokens()

  if (!chart) chart = echarts.init(chartRef.value)

  let option
  if (type === 'pie') {
    const pieRows = rows
      .map((r) => ({ name: String(r[x] ?? ''), value: Number(r[y]) }))
      .filter((r) => Number.isFinite(r.value))
      .slice(0, 12)
    option = {
      color: tk.palette,
      tooltip: {
        trigger: 'item',
        backgroundColor: tk.tooltipBg,
        borderColor: tk.tooltipBorder,
        textStyle: { color: tk.tooltipText },
        formatter: '{b}：{c}（{d}%）',
      },
      legend: { bottom: 0, type: 'plain', textStyle: { fontSize: 11, color: tk.muted } },
      series: [{
        name: y,
        type: 'pie',
        radius: ['42%', '68%'],
        center: ['50%', '44%'],
        avoidLabelOverlap: true,
        itemStyle: { borderRadius: 6, borderWidth: 2, borderColor: tk.isDark ? '#111c30' : '#ffffff' },
        label: { show: true, formatter: '{b}', fontSize: 11, color: tk.text },
        data: pieRows,
      }],
    }
  } else {
    const pairs = rows
      .map((r) => ({ name: String(r[x] ?? ''), value: Number(r[y]) }))
      .filter((p) => Number.isFinite(p.value))
    const isLine = type === 'line'
    option = {
      color: tk.palette,
      tooltip: {
        trigger: 'axis',
        backgroundColor: tk.tooltipBg,
        borderColor: tk.tooltipBorder,
        textStyle: { color: tk.tooltipText },
        axisPointer: { type: isLine ? 'line' : 'shadow' },
      },
      grid: { left: 48, right: 20, top: 28, bottom: pairs.length > 6 ? 62 : 34 },
      xAxis: {
        type: 'category',
        data: pairs.map((p) => p.name),
        axisLine: { lineStyle: { color: tk.axisLine } },
        axisLabel: { interval: 0, rotate: pairs.length > 6 ? 25 : 0, fontSize: 11, color: tk.muted },
      },
      yAxis: {
        type: 'value',
        name: y,
        nameTextStyle: { color: tk.muted, fontSize: 11 },
        axisLabel: { color: tk.muted, fontSize: 11 },
        splitLine: { lineStyle: { color: tk.splitLine, type: 'dashed' } },
      },
      series: [{
        name: y,
        type: isLine ? 'line' : 'bar',
        smooth: isLine,
        symbolSize: 7,
        barMaxWidth: 36,
        itemStyle: {
          color: tk.primary,
          borderRadius: isLine ? 0 : [6, 6, 0, 0],
        },
        areaStyle: isLine ? { color: tk.primaryArea } : undefined,
        data: pairs.map((p) => p.value),
      }],
    }
  }

  chart.setOption(option, true)
  chart.resize()
}

/** 复制当前 SQL 到剪贴板 */
const copySql = async () => {
  const sql = t2sResult.value?.sql || ''
  if (!sql) return
  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(sql)
    } else {
      const ta = document.createElement('textarea')
      ta.value = sql
      ta.style.position = 'fixed'
      ta.style.opacity = '0'
      document.body.appendChild(ta)
      ta.select()
      document.execCommand('copy')
      document.body.removeChild(ta)
    }
    ElMessage.success('SQL 已复制到剪贴板')
  } catch (e) {
    ElMessage.error('复制失败，请手动选择 SQL 文本')
  }
}

const runTextToSql = async () => {
  if (!question.value.trim()) return
  t2sLoading.value = true
  t2sError.value = ''
  try {
    const res = await api.post('/ai/text-to-sql', {
      question: question.value.trim(),
      project_id: selectedProjectId.value,
      use_fallback_only: useFallbackOnly.value,
    })
    t2sResult.value = res.data.data
    await renderChart()
  } catch (e) {
    t2sResult.value = null
    t2sError.value = e.apiMessage || e.response?.data?.detail || '分析失败'
    await renderChart()
  } finally {
    t2sLoading.value = false
  }
}

const loadInitialData = async () => {
  try {
    const [pRes, dsRes] = await Promise.all([api.get('/projects'), api.get('/datasets')])
    projects.value = pRes.data.data || []
    if (projects.value.length > 0) {
      selectedProjectId.value = projects.value[0].project_id
    }
    const dsList = dsRes.data.data || []
    const versionGroups = await Promise.all(
      dsList.map(async (ds) => {
        const vRes = await api.get(`/versions/dataset/${ds.dataset_id}`)
        return (vRes.data.data || []).map((v) => ({ ...v, dataset_name: ds.name }))
      })
    )
    versions.value = versionGroups.flat()
    if (versions.value.length > 0) {
      selectedVersionId.value = versions.value[0].version_id
    }
  } catch (e) {
    console.error('加载项目或版本失败', e)
  }
}

const runQualityReport = async () => {
  if (!selectedVersionId.value) return
  reportLoading.value = true
  try {
    const res = await api.post('/ai/quality-report', {
      version_id: selectedVersionId.value,
      use_fallback_only: reportFallbackOnly.value,
    })
    reportResult.value = res.data.data
  } catch (e) {
    ElMessage.error(e.apiMessage || e.response?.data?.detail || '诊断报告生成失败')
  } finally {
    reportLoading.value = false
  }
}

const handleResize = () => {
  if (chart) chart.resize()
}

watch(currentTheme, () => {
  if (showChart.value) renderChart()
})

onMounted(async () => {
  window.addEventListener('resize', handleResize)
  await loadInitialData()
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', handleResize)
  if (chart) { chart.dispose(); chart = null }
})
</script>

<style scoped>
.ai-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
  flex-wrap: wrap;
  margin-bottom: 12px;
}

.ai-subtitle {
  color: var(--rdg-text-muted);
  font-size: 13.5px;
  margin: 4px 0 0;
}

.ai-guard-pills {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.guard-pill {
  font-size: 12px;
  font-weight: 600;
  color: var(--rdg-primary);
  background: var(--rdg-primary-soft);
  border: 1px solid var(--rdg-primary-border);
  padding: 4px 10px;
  border-radius: 999px;
}

.ai-query-box {
  background: var(--rdg-surface-muted);
  border: 1px solid var(--rdg-border);
  border-radius: var(--rdg-radius-md);
  padding: 14px 16px;
  margin-bottom: 16px;
}

.ai-report-bar {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}

.ai-presets {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 12px;
}

.ai-presets-label {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--rdg-text-muted);
  margin-right: 4px;
}

.ai-input-row {
  display: flex;
  gap: 10px;
  align-items: center;
  flex-wrap: wrap;
}

.security-pipeline {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  margin-bottom: 16px;
}

.pipeline-step {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 9px 12px;
  border-radius: 8px;
  border: 1px solid var(--rdg-border);
  background: var(--rdg-surface-muted);
  font-size: 12.5px;
}

.pipeline-step.is-pass {
  background: var(--rdg-surface-teal);
  border-color: var(--rdg-primary-border);
}

.pipeline-step.is-blocked {
  background: var(--rdg-surface-rose);
  border-color: rgba(220, 38, 38, 0.35);
}

.step-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--rdg-text-muted);
  flex-shrink: 0;
}

.pipeline-step.is-pass .step-dot {
  background: var(--rdg-success);
}

.pipeline-step.is-blocked .step-dot {
  background: var(--rdg-danger);
}

.step-label {
  color: var(--rdg-text);
  font-weight: 500;
  white-space: nowrap;
}

.step-status {
  margin-left: auto;
  font-size: 11.5px;
  font-weight: 600;
  color: var(--rdg-text-muted);
  white-space: nowrap;
}

.pipeline-step.is-pass .step-status {
  color: var(--rdg-primary);
}

.pipeline-step.is-blocked .step-status {
  color: var(--rdg-danger);
}

.ai-meta-strip {
  display: flex;
  align-items: center;
  gap: 20px;
  flex-wrap: wrap;
  padding: 12px 16px;
  border-radius: 8px;
  background: var(--rdg-surface-muted);
  border: 1px solid var(--rdg-border);
  margin-bottom: 14px;
}

.meta-item {
  display: flex;
  align-items: center;
  gap: 8px;
}

.meta-grow {
  flex: 1;
  min-width: 220px;
}

.meta-label {
  font-size: 12px;
  color: var(--rdg-text-muted);
  white-space: nowrap;
}

.meta-val {
  font-size: 13.5px;
  color: var(--rdg-text);
  font-variant-numeric: tabular-nums;
}

.meta-desc {
  font-size: 13px;
  color: var(--rdg-text-secondary);
}

.ai-conclusion {
  background: var(--rdg-surface-teal);
  border: 1px solid var(--rdg-primary-border);
  border-radius: var(--rdg-radius-md);
  padding: 14px 18px;
  margin-bottom: 16px;
}

.ai-conclusion-head {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 8px;
  color: var(--rdg-text);
}

.ai-conclusion-summary {
  margin: 0 0 8px;
  color: var(--rdg-text);
  font-size: 14px;
  line-height: 1.75;
}

.ai-conclusion-list {
  margin: 0;
  padding-left: 18px;
  color: var(--rdg-text-secondary);
  font-size: 13.5px;
  line-height: 1.8;
}

.ai-action-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px solid var(--rdg-primary-border);
}

.ai-sql-card {
  border-radius: var(--rdg-radius-md);
  overflow: hidden;
  border: 1px solid var(--rdg-code-border);
  background: var(--rdg-code-bg);
  margin-bottom: 16px;
}

.ai-sql-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  padding: 10px 14px;
  background: var(--rdg-code-head);
  border-bottom: 1px solid var(--rdg-code-border);
}

.ai-sql-title {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 13px;
  color: #cbd5e1;
}

.sql-badge {
  font-family: var(--rdg-font-mono);
  font-size: 11px;
  font-weight: 700;
  padding: 2px 8px;
  border-radius: 4px;
  background: rgba(20, 184, 166, 0.2);
  color: var(--rdg-code-accent);
  border: 1px solid rgba(94, 234, 212, 0.3);
}

.ai-sql {
  margin: 0;
  padding: 14px 16px;
  color: var(--rdg-code-text);
  font-family: var(--rdg-font-mono);
  font-size: 12.5px;
  line-height: 1.75;
  white-space: pre-wrap;
  word-break: break-word;
  max-height: 200px;
  overflow: auto;
}

.ai-panel {
  background: var(--rdg-surface);
  border: 1px solid var(--rdg-border);
  border-radius: var(--rdg-radius-md);
  padding: 14px 16px;
  margin-bottom: 16px;
}

.ai-panel-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 12px;
  font-size: 14px;
  color: var(--rdg-text);
}

.ai-panel-head strong {
  white-space: nowrap;
}

.ai-panel-meta {
  color: var(--rdg-text-muted);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

.chart-meta-tag {
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
}

.ai-chart {
  width: 100%;
  height: 320px;
}

@media (max-width: 1100px) {
  .security-pipeline {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 640px) {
  .security-pipeline {
    grid-template-columns: 1fr;
  }
}
</style>
