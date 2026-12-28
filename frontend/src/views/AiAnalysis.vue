<template>
  <div>
    <div class="page-card assistant-page">
      <h2>AI 智能助手</h2>
      <p style="color:#999;margin-bottom:16px">
        用自然语言查询科研数据，或选择版本进行质量诊断。助手仅可读取授权数据。
      </p>

      <el-tabs v-model="activeTab">
        <el-tab-pane label="数据问答" name="t2s">
          <div class="suggestions">
            <el-button
              v-for="preset in presets"
              :key="preset"
              size="small"
              plain
              @click="question = preset"
            >
              {{ preset }}
            </el-button>
          </div>

          <div style="display:flex;gap:12px;align-items:center;margin-bottom:16px;flex-wrap:wrap">
            <el-select v-model="selectedProjectId" placeholder="选择项目" style="width:180px">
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
            <el-button type="primary" :loading="t2sLoading" @click="runTextToSql">开始分析</el-button>
          </div>

          <el-alert
            v-if="t2sError"
            :title="t2sError"
            type="error"
            show-icon
            :closable="false"
            style="margin-bottom:16px"
          />

          <div v-if="t2sResult">
            <el-descriptions :column="2" border style="margin-bottom:16px">
              <el-descriptions-item label="执行模式">
                <el-tag :type="t2sResult.mode === 'deepseek' ? 'success' : 'info'" effect="dark">
                  {{ t2sResult.mode === 'deepseek' ? 'DeepSeek + 只读校验' : '本地规则兜底' }}
                </el-tag>
              </el-descriptions-item>
              <el-descriptions-item label="返回行数">{{ t2sResult.row_count }}</el-descriptions-item>
              <el-descriptions-item label="查询说明" :span="2">{{ t2sResult.explanation }}</el-descriptions-item>
            </el-descriptions>

            <!-- 三栏：SQL（可复制）/ 结果表格 / 图表 -->
            <el-row :gutter="16">
              <el-col :span="24">
                <div class="ai-panel ai-sql-panel">
                  <div class="ai-panel-head">
                    <strong>生成的只读 SQL</strong>
                    <el-button size="small" plain @click="copySql">复制 SQL</el-button>
                  </div>
                  <pre class="ai-sql">{{ t2sResult.sql }}</pre>
                </div>
              </el-col>
            </el-row>

            <el-row :gutter="16">
              <el-col :span="14">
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
                      min-width="120"
                      show-overflow-tooltip
                    />
                  </el-table>
                </div>
              </el-col>
              <el-col :span="10">
                <div class="ai-panel">
                  <div class="ai-panel-head">
                    <strong>可视化图表</strong>
                    <el-tag size="small" type="info" effect="plain">
                      chart.type = {{ chartInfo.type }}<template v-if="chartInfo.x"> · x={{ chartInfo.x }}</template><template v-if="chartInfo.y"> · y={{ chartInfo.y }}</template>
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

            <!-- AI 结论卡片 -->
            <div v-if="t2sResult.conclusion" class="ai-conclusion">
              <div class="ai-conclusion-head">
                <strong>AI 结论</strong>
                <el-tag size="small" :type="t2sResult.conclusion.mode === 'deepseek' ? 'success' : 'info'" effect="plain">
                  {{ t2sResult.conclusion.mode === 'deepseek' ? 'DeepSeek 生成' : '本地规则兜底' }}
                </el-tag>
              </div>
              <p class="ai-conclusion-summary">{{ t2sResult.conclusion.summary }}</p>
              <ul v-if="t2sResult.conclusion.suggestions && t2sResult.conclusion.suggestions.length" class="ai-conclusion-list">
                <li v-for="(s, idx) in t2sResult.conclusion.suggestions" :key="idx">{{ s }}</li>
              </ul>
            </div>
          </div>
        </el-tab-pane>

        <el-tab-pane label="版本质量诊断报告" name="report">
          <div style="display:flex;gap:12px;align-items:center;margin-bottom:16px">
            <el-select v-model="selectedVersionId" placeholder="选择数据版本" style="width:300px">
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

          <div v-if="reportResult">
            <el-alert
              :title="reportResult.summary"
              type="info"
              show-icon
              :closable="false"
              style="margin-bottom:16px"
            />
            <h4 style="margin-bottom:8px">处理建议</h4>
            <ul style="padding-left:20px;margin-bottom:16px;color:#606266;line-height:1.8">
              <li v-for="(rec, idx) in reportResult.recommendations" :key="idx">{{ rec }}</li>
            </ul>
            <el-row :gutter="16">
              <el-col :span="12">
                <h4 style="margin-bottom:8px">标签分布</h4>
                <el-table :data="reportResult.facts.label_distribution" stripe border size="small">
                  <el-table-column prop="label" label="标签" />
                  <el-table-column prop="cnt" label="样本数" width="100" />
                </el-table>
              </el-col>
              <el-col :span="12">
                <h4 style="margin-bottom:8px">质检异常汇总</h4>
                <el-table :data="reportResult.facts.quality_issues" stripe border size="small">
                  <el-table-column prop="rule_name" label="规则" />
                  <el-table-column prop="severity" label="严重度" width="90" />
                  <el-table-column prop="issue_status" label="状态" width="90" />
                  <el-table-column prop="issue_count" label="数量" width="80" />
                </el-table>
              </el-col>
            </el-row>
          </div>
        </el-tab-pane>
      </el-tabs>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, nextTick, onMounted, onBeforeUnmount } from 'vue'
import { useRoute } from 'vue-router'
import api from '../api'
import { ElMessage } from '../plugins/services'
import echarts from '../utils/echarts'

const activeTab = ref('t2s')
const projects = ref([])
const selectedProjectId = ref(null)
const example = useRoute().query.example
const question = ref(typeof example === 'string' && example ? example.slice(0, 200) : '统计 V1.0 和 V1.1 各个标签的样本数量')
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

]

const versions = ref([])
const selectedVersionId = ref(null)
const reportFallbackOnly = ref(false)
const reportLoading = ref(false)
const reportResult = ref(null)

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
  if (type === 'table') return '该查询结果为多维明细，后端判定不适合图表展示（chart.type=table）'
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

  if (!chart) chart = echarts.init(chartRef.value)

  let option
  if (type === 'pie') {
    const pieRows = rows
      .map((r) => ({ name: String(r[x] ?? ''), value: Number(r[y]) }))
      .filter((r) => Number.isFinite(r.value))
      .slice(0, 12)
    option = {
      tooltip: { trigger: 'item', formatter: '{b}：{c}（{d}%）' },
      legend: { bottom: 0, type: 'plain', textStyle: { fontSize: 11 } },
      series: [{
        name: y,
        type: 'pie',
        radius: ['38%', '66%'],
        center: ['50%', '44%'],
        avoidLabelOverlap: true,
        label: { show: true, formatter: '{b}', fontSize: 11 },
        data: pieRows,
      }],
    }
  } else {
    const pairs = rows
      .map((r) => ({ name: String(r[x] ?? ''), value: Number(r[y]) }))
      .filter((p) => Number.isFinite(p.value))
    const isLine = type === 'line'
    option = {
      tooltip: { trigger: 'axis', axisPointer: { type: isLine ? 'line' : 'shadow' } },
      grid: { left: 52, right: 24, top: 24, bottom: pairs.length > 6 ? 66 : 36 },
      xAxis: {
        type: 'category',
        data: pairs.map((p) => p.name),
        axisLabel: { interval: 0, rotate: pairs.length > 6 ? 25 : 0, fontSize: 11 },
      },
      yAxis: { type: 'value', name: y },
      series: [{
        name: y,
        type: isLine ? 'line' : 'bar',
        smooth: isLine,
        symbolSize: 7,
        barMaxWidth: 40,
        itemStyle: { color: '#07816b' },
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
.assistant-page { background:linear-gradient(155deg,#edf9f4,white 45%) }
.suggestions { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(230px,100%),1fr)); gap:12px; margin-bottom:24px }
.suggestions .el-button { white-space:normal; text-align:left; line-height:1.65; height:auto; padding:18px; margin:0; border-radius:12px; border-color:#dcebe5; display:flex; flex-direction:column; align-items:stretch; justify-content:flex-start; gap:12px; font-size:14px }
.suggestions .el-button::before { content:'↗'; display:grid; place-content:center; width:28px; height:28px; background:#e0f6ec; color:#10856c; border-radius:9px; font-size:19px }
.suggestions .el-button:hover { border-color:var(--green) }
.suggestions :deep(.el-button span) { justify-content:flex-start }
@media(max-width:660px){ .suggestions .el-button { flex-direction:row; align-items:center; padding:11px } }

.ai-panel {
  background: #fff;
  border: 1px solid #ebeef5;
  border-radius: 6px;
  padding: 12px 14px;
  margin-bottom: 16px;
}
.ai-panel-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
  font-size: 14px;
  color: #19342e;
}
.ai-panel-meta { color: #738681; font-size: 12px; }
.ai-sql {
  margin: 0;
  padding: 10px 12px;
  background: #f5f7fa;
  border-radius: 4px;
  color: #19342e;
  font-size: 12px;
  line-height: 1.7;
  white-space: pre-wrap;
  word-break: break-all;
  max-height: 180px;
  overflow: auto;
}
.ai-chart { width: 100%; height: 300px; }
.ai-conclusion {
  background: linear-gradient(135deg, #f0f9eb 0%, #ecf5ff 100%);
  border: 1px solid #d9ecff;
  border-radius: 6px;
  padding: 14px 16px;
  margin-bottom: 8px;
}
.ai-conclusion-head { display: flex; align-items: center; gap: 8px; margin-bottom: 8px; color: #19342e; }
.ai-conclusion-summary { margin: 0 0 8px; color: #19342e; line-height: 1.8; }
.ai-conclusion-list { margin: 0; padding-left: 20px; color: #606266; line-height: 1.8; }
</style>
