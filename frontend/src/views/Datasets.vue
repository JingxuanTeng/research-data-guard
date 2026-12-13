<template>
  <div>
    <div class="page-card">
      <h2>数据集管理</h2>
      <el-table :data="datasets" v-loading="loading" stripe>
        <el-table-column prop="dataset_id" label="ID" width="80" />
        <el-table-column prop="name" label="名称" />
        <el-table-column prop="description" label="描述" />
        <el-table-column prop="project_id" label="项目ID" width="100" />
        <el-table-column label="操作" width="280">
          <template #default="{ row }">
            <el-button size="small" type="primary" @click="$router.push(`/datasets/${row.dataset_id}/import`)">导入数据</el-button>
            <el-button size="small" @click="$router.push(`/datasets/${row.dataset_id}/versions`)">版本时间线</el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import api from '../api'

const datasets = ref([])
const loading = ref(false)

const fetch = async () => {
  loading.value = true
  try {
    const res = await api.get('/datasets')
    datasets.value = res.data.data || []
  } catch (e) {
    console.error('加载数据集失败', e)
  } finally {
    loading.value = false
  }
}
onMounted(fetch)
</script>
