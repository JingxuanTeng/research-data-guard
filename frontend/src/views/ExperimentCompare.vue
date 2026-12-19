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
            <span :style="{color: row.diff > 0 ? '#567ae1' : '#df6560'}">
              {{ row.diff > 0 ? '+' : '' }}{{ row.diff.toFixed(4) }}
            </span>
          </template>
        </el-table-column>
        <el-table-column prop="pct_change" label="变化%">
          <template #default="{ row }">
            <span :style="{color: row.pct_change > 0 ? '#567ae1' : '#df6560'}">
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
import { ref, onMounted, nextTick, onBeforeUnmount } from 'vue'
import api from '../api'
import { ElMessage } from '../plugins/services'
import echarts from '../utils/echarts'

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
  chart.setOption({
    title: { text: '指标对比 (val)', left: 'center' },
    tooltip: { trigger: 'axis' },
    legend: { data: ['实验A', '实验B'], bottom: 0 },
    xAxis: { type: 'category', data: valMetrics.map(r => r.metric_name) },
    yAxis: { type: 'value', scale: true },
    series: [
      { name: '实验A', type: 'bar', data: valMetrics.map(r => r.value_a), itemStyle: { color: '#07816b' } },
      { name: '实验B', type: 'bar', data: valMetrics.map(r => r.value_b), itemStyle: { color: '#567ae1' } },
    ],
  })
}

const resize = () => chart?.resize()
onMounted(() => {
  fetchExperiments()
  window.addEventListener('resize',resize)
})
onBeforeUnmount(() => {
  chart?.dispose()
  window.removeEventListener('resize',resize)
})
</script>
