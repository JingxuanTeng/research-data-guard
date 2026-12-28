<template>
  <div>
    <div class="page-card">
      <h2>实验对比</h2>
      <div class="ec-toolbar">
        <el-select v-model="expA" placeholder="选择实验A" style="width:210px">
          <el-option v-for="e in experiments" :key="e.experiment_id" :label="e.name" :value="e.experiment_id" />
        </el-select>
        <span class="ec-vs">VS</span>
        <el-select v-model="expB" placeholder="选择实验B" style="width:210px">
          <el-option v-for="e in experiments" :key="e.experiment_id" :label="e.name" :value="e.experiment_id" />
        </el-select>
        <el-select v-model="selectedSplit" style="width:120px" @change="renderChart">
          <el-option label="val 集" value="val" />
          <el-option label="test 集" value="test" />
          <el-option label="train 集" value="train" />
          <el-option label="全部划分" value="all" />
        </el-select>
        <el-button type="primary" @click="compare" :loading="loading" :disabled="!expA || !expB">对比</el-button>
      </div>

      <el-table v-if="results.length > 0" :data="results" stripe>
        <el-table-column prop="metric_name" label="指标" width="130" />
        <el-table-column prop="split" label="数据集" width="100" />
        <el-table-column prop="value_a" label="实验A" width="120" align="right">
          <template #default="{ row }">{{ Number(row.value_a).toFixed(4) }}</template>
        </el-table-column>
        <el-table-column prop="value_b" label="实验B" width="120" align="right">
          <template #default="{ row }">{{ Number(row.value_b).toFixed(4) }}</template>
        </el-table-column>
        <el-table-column prop="diff" label="差值" width="120" align="right">
          <template #default="{ row }">
            <span :style="{ color: row.diff >= 0 ? 'var(--rdg-success)' : 'var(--rdg-danger)', fontWeight: 600 }">
              {{ row.diff > 0 ? '+' : '' }}{{ Number(row.diff).toFixed(4) }}
            </span>
          </template>
        </el-table-column>
        <el-table-column prop="pct_change" label="变化%" align="right">
          <template #default="{ row }">
            <span
              v-if="row.pct_change !== null && row.pct_change !== undefined"
              :style="{ color: row.pct_change >= 0 ? 'var(--rdg-success)' : 'var(--rdg-danger)', fontWeight: 600 }"
            >
              {{ row.pct_change > 0 ? '+' : '' }}{{ Number(row.pct_change).toFixed(2) }}%
            </span>
            <span v-else style="color:var(--rdg-text-muted)">-</span>
          </template>
        </el-table-column>
      </el-table>

      <div v-if="results.length > 0" class="ec-chart-box">
        <div ref="chartRef" style="width:100%;height:380px"></div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, watch, onMounted, onBeforeUnmount, nextTick } from 'vue'
import api from '../api'
import { useRoute } from 'vue-router'
const route = useRoute()
import { ElMessage } from '../plugins/services'
import echarts, { getChartTokens } from '../utils/echarts'
import { currentTheme } from '../utils/theme'

const experiments = ref([])
const expA = ref(null)
const expB = ref(null)
const selectedSplit = ref('val')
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
    if (results.value.length > 0 && selectedSplit.value !== 'all') {
      const hasCurrent = results.value.some((r) => r.split === selectedSplit.value)
      if (!hasCurrent) selectedSplit.value = results.value[0].split || 'all'
    }
    await nextTick()
    renderChart()
  } catch (e) {
    ElMessage.error('对比失败')
  } finally {
    loading.value = false
  }
}

const renderChart = () => {
  if (!chartRef.value || results.value.length === 0) return
  if (chart) chart.dispose()
  chart = echarts.init(chartRef.value)

  const filtered = selectedSplit.value === 'all'
    ? results.value
    : results.value.filter((r) => r.split === selectedSplit.value)
  const shown = filtered.length > 0 ? filtered : results.value
  const labelA = experiments.value.find((e) => e.experiment_id === expA.value)?.name || '实验A'
  const labelB = experiments.value.find((e) => e.experiment_id === expB.value)?.name || '实验B'
  const tk = getChartTokens()

  chart.setOption({
    title: {
      text: selectedSplit.value === 'all' ? '指标对比（全部划分）' : `指标对比 (${selectedSplit.value})`,
      left: 'center',
      textStyle: { color: tk.text, fontSize: 15 },
    },
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      backgroundColor: tk.tooltipBg,
      borderColor: tk.tooltipBorder,
      textStyle: { color: tk.tooltipText },
    },
    legend: { data: [labelA, labelB], bottom: 0, textStyle: { color: tk.muted } },
    grid: { left: 56, right: 24, top: 44, bottom: 44 },
    xAxis: {
      type: 'category',
      data: shown.map((r) => (selectedSplit.value === 'all' ? `${r.metric_name}(${r.split})` : r.metric_name)),
      axisLine: { lineStyle: { color: tk.axisLine } },
      axisLabel: { color: tk.muted },
    },
    yAxis: {
      type: 'value',
      scale: true,
      axisLabel: { color: tk.muted },
      splitLine: { lineStyle: { color: tk.splitLine, type: 'dashed' } },
    },
    series: [
      {
        name: labelA,
        type: 'bar',
        barMaxWidth: 42,
        data: shown.map((r) => Number(r.value_a)),
        itemStyle: { color: tk.cobalt, borderRadius: [6, 6, 0, 0] },
        label: { show: true, position: 'top', color: tk.muted, fontSize: 11, formatter: (p) => Number(p.value).toFixed(3) },
      },
      {
        name: labelB,
        type: 'bar',
        barMaxWidth: 42,
        data: shown.map((r) => Number(r.value_b)),
        itemStyle: { color: tk.primary, borderRadius: [6, 6, 0, 0] },
        label: { show: true, position: 'top', color: tk.primary, fontSize: 11, fontWeight: 600, formatter: (p) => Number(p.value).toFixed(3) },
      },
    ],
  })
  chart.resize()
}

const handleResize = () => {
  if (chart) chart.resize()
}

watch(currentTheme, () => {
  if (results.value.length > 0) renderChart()
})

onMounted(async () => {
  window.addEventListener('resize', handleResize)
  await fetchExperiments()
  const a = Number(route.query.a)
  const b = Number(route.query.b)
  if (a && b && [a, b].every(id => experiments.value.some(e => e.experiment_id === id))) {
    expA.value = a
    expB.value = b
    await compare()
  }
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', handleResize)
  if (chart) { chart.dispose(); chart = null }
})
</script>

<style scoped>
.ec-toolbar {
  display: flex;
  gap: 12px;
  margin: 14px 0 20px;
  align-items: center;
  flex-wrap: wrap;
}
.ec-vs {
  font-weight: 700;
  color: var(--rdg-text-muted);
  font-size: 13px;
}
.ec-chart-box {
  margin-top: 20px;
  padding: 16px;
  background: var(--rdg-surface-muted);
  border: 1px solid var(--rdg-border);
  border-radius: var(--rdg-radius-md);
}
</style>
