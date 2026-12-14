<template>
  <div>
    <div class="page-card">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:16px">
        <h2>实验管理</h2>
        <el-button type="primary" @click="showDialog = true">新建实验</el-button>
      </div>
      <el-table :data="experiments" v-loading="loading" stripe>
        <el-table-column prop="experiment_id" label="ID" width="70" />
        <el-table-column prop="name" label="实验名称" />
        <el-table-column prop="description" label="描述" />
        <el-table-column prop="version_id" label="引用版本" width="100" />
        <el-table-column prop="status" label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="row.status === 'completed' ? 'success' : row.status === 'running' ? 'warning' : 'danger'">
              {{ row.status }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="created_at" label="创建时间" width="180">
          <template #default="{ row }">{{ formatDate(row.created_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="150">
          <template #default="{ row }">
            <el-button size="small" @click="addMetrics(row)" v-if="row.status === 'running'">录入指标</el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <el-dialog v-model="showDialog" title="新建实验" width="500">
      <el-form :model="form" label-width="80px">
        <el-form-item label="项目ID">
          <el-input v-model="form.project_id" type="number" />
        </el-form-item>
        <el-form-item label="版本ID">
          <el-input v-model="form.version_id" type="number" />
        </el-form-item>
        <el-form-item label="名称">
          <el-input v-model="form.name" />
        </el-form-item>
        <el-form-item label="描述">
          <el-input v-model="form.description" type="textarea" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showDialog = false">取消</el-button>
        <el-button type="primary" @click="create">创建</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="metricsDialog" title="录入实验指标" width="600">
      <div v-for="(m, i) in metricsForm.metrics" :key="i" style="display:flex;gap:8px;margin-bottom:8px">
        <el-input v-model="m.metric_name" placeholder="指标名 (precision)" />
        <el-select v-model="m.split" style="width:120px">
          <el-option label="train" value="train" />
          <el-option label="val" value="val" />
          <el-option label="test" value="test" />
        </el-select>
        <el-input v-model="m.metric_value" placeholder="值 (0.85)" type="number" />
        <el-button @click="metricsForm.metrics.splice(i, 1)" type="danger" circle size="small"><el-icon><Delete /></el-icon></el-button>
      </div>
      <el-button @click="metricsForm.metrics.push({metric_name:'',split:'val',metric_value:0})">添加指标</el-button>
      <template #footer>
        <el-button @click="metricsDialog = false">取消</el-button>
        <el-button type="primary" @click="saveMetrics">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import api from '../api'
import { ElMessage } from '../plugins/services'

const experiments = ref([])
const loading = ref(false)
const showDialog = ref(false)
const metricsDialog = ref(false)
const form = ref({ project_id: 1, version_id: 1, name: '', description: '' })
const metricsForm = ref({ experiment_id: 0, metrics: [{metric_name:'',split:'val',metric_value:0}] })

const formatDate = (d) => d ? new Date(d).toLocaleString('zh-CN') : '-'

const fetch = async () => {
  loading.value = true
  try {
    const res = await api.get('/experiments')
    experiments.value = res.data.data || []
  } catch (e) {
    ElMessage.error('加载实验列表失败')
  } finally {
    loading.value = false
  }
}

const create = async () => {
  try {
    const res = await api.post('/experiments', form.value)
    if (res.data.code === 0) {
      ElMessage.success('创建成功')
      showDialog.value = false
      fetch()
    }
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '创建失败')
  }
}

const addMetrics = (exp) => {
  metricsForm.value = { experiment_id: exp.experiment_id, metrics: [{metric_name:'',split:'val',metric_value:0}] }
  metricsDialog.value = true
}

const saveMetrics = async () => {
  try {
    const res = await api.post('/experiments/metrics', metricsForm.value)
    if (res.data.code === 0) {
      ElMessage.success('指标已保存')
      metricsDialog.value = false
      fetch()
    }
  } catch (e) {
    ElMessage.error('保存失败')
  }
}

onMounted(fetch)
</script>
