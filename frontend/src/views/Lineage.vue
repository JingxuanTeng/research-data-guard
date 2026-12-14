<template>
  <div>
    <div class="page-card">
      <h2>血缘追踪</h2>
      <p style="color:#999;margin-bottom:16px">
        输入版本ID，追踪所有受影响的下游节点（实验引用、版本演进、异常修复指向）
      </p>
      <div style="display:flex;gap:16px;margin-bottom:24px;align-items:center">
        <el-input v-model="versionId" placeholder="版本ID (如 1)" type="number" style="width:200px" />
        <el-button type="primary" @click="trace" :loading="loading">追踪影响</el-button>
      </div>

      <div v-if="result">
        <el-alert
          :title="`源版本: ${result.source_version.version_no} (${result.source_version.status})`"
          type="info"
          show-icon
          :closable="false"
          style="margin-bottom:16px"
        />

        <div ref="chartRef" style="width:100%;height:500px;margin-bottom:24px"></div>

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
              {{ row.node_type }}
            </template>
          </el-table-column>
          <el-table-column prop="node_id" label="ID" width="80" />
          <el-table-column prop="label" label="标签" />
          <el-table-column prop="path" label="路径" />
        </el-table>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, nextTick } from 'vue'
import api from '../api'
import { ElMessage } from '../plugins/services'
import echarts from '../utils/echarts'

const versionId = ref('1')
const result = ref(null)
const loading = ref(false)
const chartRef = ref(null)
let chart = null

const trace = async () => {
  loading.value = true
  try {
    const res = await api.get(`/lineage/impact?version_id=${versionId.value}`)
    result.value = res.data.data || null
    await nextTick()
    renderChart()
  } catch (e) {
    ElMessage.error('追踪失败')
  } finally {
    loading.value = false
  }
}

const renderChart = () => {
  if (!chartRef.value || !result.value) return
  if (chart) chart.dispose()
  chart = echarts.init(chartRef.value)

  const nodes = result.value.nodes.map(n => ({
    id: `${n.node_type}_${n.node_id}`,
    name: n.label || `${n.node_type}#${n.node_id}`,
    symbolSize: n.depth === 0 ? 60 : 40,
    itemStyle: {
      color: n.node_type === 'version' ? '#409eff' : n.node_type === 'experiment' ? '#67c23a' : '#e6a23c'
    },
  }))

  const edges = []
  for (let i = 1; i < result.value.nodes.length; i++) {
    const n = result.value.nodes[i]
    const pathParts = n.path.split(' > ')
    if (pathParts.length >= 2) {
      const parentId = pathParts[pathParts.length - 2]
      const parent = result.value.nodes.find(p => String(p.node_id) === parentId)
      if (parent) {
        edges.push({
          source: `${parent.node_type}_${parent.node_id}`,
          target: `${n.node_type}_${n.node_id}`,
        })
      }
    }
  }

  chart.setOption({
    title: { text: '异常影响追踪图', left: 'center' },
    tooltip: {},
    series: [{
      type: 'graph',
      layout: 'force',
      data: nodes,
      links: edges,
      roam: true,
      label: { show: true, position: 'right' },
      force: { repulsion: 200, edgeLength: 120 },
      lineStyle: { color: '#aaa', curveness: 0.1 },
    }],
  })
}
</script>
