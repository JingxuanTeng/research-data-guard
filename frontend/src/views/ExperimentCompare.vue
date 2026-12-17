<template>
  <div>
    <div class="page-card">
      <h2>实验对比</h2>
      <div style="display:flex;gap:16px;margin-bottom:24px;align-items:center">
        <el-select v-model="expA" placeholder="选择实验A" style="width:200px">
          <el-option v-for="e in experiments" :key="e.experiment_id" :label="e.name" :value="e.experiment_id" />
        </el-select>
        <span>VS</span>
        <el-select v-model="expB" placeholder="选择实验B" style="width:200px">
          <el-option v-for="e in experiments" :key="e.experiment_id" :label="e.name" :value="e.experiment_id" />
        </el-select>
        <el-button type="primary" @click="compare" :loading="loading" :disabled="!expA || !expB">对比</el-button>
      </div>

      <el-table v-if="results.length > 0" :data="results" stripe>
        <el-table-column prop="metric_name" label="指标" width="120" />
        <el-table-column prop="split" label="数据集" width="100" />
        <el-table-column prop="value_a" label="实验A" width="120">
          <template #default="{ row }">{{ row.value_a.toFixed(4) }}</template>
        </el-table-column>
        <el-table-column prop="value_b" label="实验B" width="120">
          <template #default="{ row }">{{ row.value_b.toFixed(4) }}</template>
        </el-table-column>
        <el-table-column prop="diff" label="差值" width="120">
          <template #default="{ row }">
            <span :style="{color: row.diff > 0 ? '#67c23a' : '#f56c6c'}">
              {{ row.diff > 0 ? '+' : '' }}{{ row.diff.toFixed(4) }}
            </span>
          </template>
        </el-table-column>
        <el-table-column prop="pct_change" label="变化%">
          <template #default="{ row }">
            <span :style="{color: row.pct_change > 0 ? '#67c23a' : '#f56c6c'}">
              {{ row.pct_change > 0 ? '+' : '' }}{{ row.pct_change?.toFixed(2) }}%
            </span>
          </template>
        </el-table-column>
      </el-table>

      <div v-if="results.length > 0" ref="chartRef" style="width:100%;height:400px;margin-top:24px"></div>
    </div>
  </div>
</template>

<script setup>
import { ref, watch, onMounted, nextTick } from 'vue'
import api from '../api'
import { ElMessage } from '../plugins/services'
import echarts, { getChartTokens } from '../utils/echarts'
import { currentTheme } from '../utils/theme'

const experiments = ref([])
const expA = ref(null)
const expB = ref(null)
const results = ref([])
const loading = ref(false)
const chartRef = ref(null)
let chart = null

const fetchExperiments = async () => {
  try {
    const res = await api.get('/experiments')
    experiments.value = res.data.data || []
    if (experiments.value.length >= 2) {
      expA.value = experiments.value[0].experiment_id
      expB.value = experiments.value[1].experiment_id
    }
  } catch (e) {
    ElMessage.error('加载实验列表失败')
  }
}

const compare = async () => {
  loading.value = true
  try {
    const res = await api.get(`/experiments/compare?a=${expA.value}&b=${expB.value}`)
    results.value = res.data.data || []
    await nextTick()
    renderChart()
  } catch (e) {
    ElMessage.error('对比失败')
  } finally {
    loading.value = false
  }
}

const renderChart = () => {
  if (!chartRef.value) return
  if (chart) chart.dispose()
  chart = echarts.init(chartRef.value)
  const valMetrics = results.value.filter(r => r.split === 'val')
  const tk = getChartTokens()
  chart.setOption({
    title: { text: '指标对比 (val)', left: 'center', textStyle: { color: tk.text, fontSize: 15 } },
    tooltip: {
      trigger: 'axis',
      backgroundColor: tk.tooltipBg,
      borderColor: tk.tooltipBorder,
      textStyle: { color: tk.tooltipText },
    },
    legend: { data: ['实验A', '实验B'], bottom: 0, textStyle: { color: tk.muted } },
    xAxis: {
      type: 'category',
      data: valMetrics.map(r => r.metric_name),
      axisLine: { lineStyle: { color: tk.axisLine } },
      axisLabel: { color: tk.muted },
    },
    yAxis: {
      type: 'value',
      min: 0.7,
      max: 0.9,
      axisLabel: { color: tk.muted },
      splitLine: { lineStyle: { color: tk.splitLine, type: 'dashed' } },
    },
    series: [
      { name: '实验A', type: 'bar', barMaxWidth: 40, data: valMetrics.map(r => r.value_a), itemStyle: { color: tk.cobalt, borderRadius: [6, 6, 0, 0] } },
      { name: '实验B', type: 'bar', barMaxWidth: 40, data: valMetrics.map(r => r.value_b), itemStyle: { color: tk.primary, borderRadius: [6, 6, 0, 0] } },
    ],
  })
}

watch(currentTheme, () => {
  if (results.value.length > 0) renderChart()
})

onMounted(fetchExperiments)
</script>
