<template>
  <div>
    <div class="page-card">
      <h2>{{ project.name || '项目详情' }}</h2>
      <p style="color:#999;margin:8px 0">{{ project.description }}</p>
    </div>
    <el-row :gutter="16">
      <el-col :span="6">
        <div class="page-card stat-card">
          <div class="stat-value">{{ stats.datasets }}</div>
          <div class="stat-label">数据集</div>
        </div>
      </el-col>
      <el-col :span="6">
        <div class="page-card stat-card">
          <div class="stat-value">{{ stats.versions }}</div>
          <div class="stat-label">数据版本</div>
        </div>
      </el-col>
      <el-col :span="6">
        <div class="page-card stat-card">
          <div class="stat-value" style="color:#f56c6c">{{ stats.openIssues }}</div>
          <div class="stat-label">未解决异常</div>
        </div>
      </el-col>
      <el-col :span="6">
        <div class="page-card stat-card">
          <div class="stat-value">{{ stats.experiments }}</div>
          <div class="stat-label">实验数</div>
        </div>
      </el-col>
    </el-row>
    <div class="page-card">
      <h3 style="margin-bottom:16px">数据集列表</h3>
      <el-table :data="datasets" stripe>
        <el-table-column prop="dataset_id" label="ID" width="80" />
        <el-table-column prop="name" label="名称" />
        <el-table-column prop="description" label="描述" />
        <el-table-column label="操作" width="200">
          <template #default="{ row }">
            <el-button size="small" @click="$router.push(`/datasets/${row.dataset_id}/import`)">导入数据</el-button>
            <el-button size="small" @click="$router.push(`/datasets/${row.dataset_id}/versions`)">版本</el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import api from '../api'

const route = useRoute()
const project = ref({})
const datasets = ref([])
const stats = ref({ datasets: 0, versions: 0, openIssues: 0, experiments: 0 })

const fetchData = async () => {
  const pid = route.params.id
  try {
    const [pRes, dRes] = await Promise.all([
      api.get(`/projects/${pid}`),
      api.get(`/datasets?project_id=${pid}`),
    ])
    project.value = pRes.data.data || {}
    datasets.value = dRes.data.data || []
    stats.value.datasets = datasets.value.length
  } catch (e) {
    console.error('加载失败', e)
  }
}

onMounted(fetchData)
</script>
