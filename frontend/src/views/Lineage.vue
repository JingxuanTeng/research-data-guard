<template>
  <div>
    <div class="page-card">
      <h2>血缘追踪</h2>
      <p style="color:#999;margin-bottom:16px">
        按版本追踪最多 32 层后续版本及其引用实验。也可从质检看板选择具体异常。
      </p>
      <div style="display:flex;gap:16px;margin-bottom:24px;align-items:center">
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

        <div ref="chartRef" style="width:100%;height:360px;margin-bottom:24px"></div>

        <el-table :data="result.nodes" stripe>
          <el-table-column prop="depth" label="层级" width="80">
            <template #default="{ row }">
              <el-tag :type="row.depth === 0 ? 'primary' : row.depth === 1 ? 'success' : 'warning'">
                {{ row.depth }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="node_type" label="类型" width="120">
            <template #default="{ row }">
              <el-icon v-if="row.node_type === 'version'"><Document /></el-icon>
              <el-icon v-else-if="row.node_type === 'experiment'"><DataAnalysis /></el-icon>
              <el-icon v-else><Warning /></el-icon>
              {{ row.node_type === 'version' ? '版本' : '实验' }}
            </template>
          </el-table-column>
          <el-table-column prop="node_id" label="ID" width="80" />
          <el-table-column prop="label" label="标签" />
          <el-table-column v-if="result.sample_no" label="样本对比" width="140">
            <template #default="{ row }">
              <el-tag :type="row.sample_state === 'same' ? 'warning' : 'info'">{{ row.depth ? states[row.sample_state] : '源样本' }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="path" label="路径" />
        </el-table>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, nextTick, watch, onUnmounted } from 'vue'
import { useRoute } from 'vue-router'
import api from '../api'
import { ElMessage } from '../plugins/services'
import echarts from '../utils/echarts'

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
const trace = async () => {
  if (!/^[1-9][0-9]*$/.test(versionId.value)) return ElMessage.warning('请输入正整数版本 ID')
  const id = ++request
  loading.value = true
  try {
    const res = await api.get('/lineage/impact', {params: { version_id: versionId.value, issue_id: issueId.value }})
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

  const nodes = result.value.nodes.map(n => ({
    id: `${n.node_type}_${n.node_id}`,
    name: n.label,
    symbolSize: n.depth === 0 ? 60 : 40,
    itemStyle: {
      color: n.sample_state === 'same' ? '#dd8029' : n.node_type === 'version' ? '#5269cd' : '#20997f'
    },
  }))

  const edges = result.value.nodes.filter(n => n.parent_id != null).map(n => ({
    source: `version_${n.parent_id}`,
    target: `${n.node_type}_${n.node_id}`,
  }))

  chart.setOption({
    title: { text: '异常影响追踪图', left: 'center' },
    tooltip: { renderMode: 'richText' },
    series: [{
      type: 'graph',
      layout: 'force',
      data: nodes,
      links: edges,
      edgeSymbol: ['none', 'arrow'],
      roam: true,
      label: { show: true, position: 'right' },
      force: { repulsion: 380, edgeLength: 135 },
      lineStyle: { color: '#aaa', curveness: 0.1 },
    }],
  })
}
function resize() { chart?.resize() }
window.addEventListener('resize', resize)
onUnmounted(() => {
  request++
  window.removeEventListener('resize', resize)
  chart?.dispose()
})
watch(() => route.query, query => {
  request++
  loading.value = false
  clearSelection()
  versionId.value = String(query.version_id || '1')
  issueId.value = query.issue_id || null
  if (query.version_id) trace()
}, { immediate: true })
</script>

<style scoped>
.metrics { display:flex; align-items:center; gap:24px; flex-wrap:wrap; font-size:14px; color:#526077 }
.metrics b { margin-left:6px; font-size:22px; color:#374790 }
.explain { line-height:1.7; color:#7b451b; background:#fff6ea; padding:12px; border-radius:6px }
.metrics, .explain { margin-bottom:16px }
</style>
