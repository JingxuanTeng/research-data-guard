<template>
  <div>
    <div class="page-card">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:16px">
        <h2>项目总览</h2>
        <el-button type="primary" @click="showDialog = true">新建项目</el-button>
      </div>
      <el-table :data="projects" v-loading="loading" stripe>
        <el-table-column prop="project_id" label="ID" width="80" />
        <el-table-column prop="name" label="项目名称" />
        <el-table-column prop="description" label="描述" />
        <el-table-column prop="created_at" label="创建时间">
          <template #default="{ row }">{{ formatDate(row.created_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="120">
          <template #default="{ row }">
            <el-button size="small" @click="$router.push(`/projects/${row.project_id}`)">进入</el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <el-dialog v-model="showDialog" title="新建项目" width="500">
      <el-form :model="form" label-width="80px">
        <el-form-item label="名称">
          <el-input v-model="form.name" placeholder="项目名称" />
        </el-form-item>
        <el-form-item label="描述">
          <el-input v-model="form.description" type="textarea" placeholder="项目描述" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showDialog = false">取消</el-button>
        <el-button type="primary" @click="createProject" :loading="creating">创建</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import api from '../api'
import { ElMessage } from '../plugins/services'

const router = useRouter()
const projects = ref([])
const loading = ref(false)
const showDialog = ref(false)
const creating = ref(false)
const form = ref({ name: '', description: '' })

const formatDate = (d) => d ? new Date(d).toLocaleString('zh-CN') : '-'

const fetchProjects = async () => {
  loading.value = true
  try {
    const res = await api.get('/projects')
    projects.value = res.data.data || []
  } catch (e) {
    ElMessage.error('加载项目列表失败')
  } finally {
    loading.value = false
  }
}

const createProject = async () => {
  creating.value = true
  try {
    const res = await api.post('/projects', form.value)
    if (res.data.code === 0) {
      ElMessage.success('项目创建成功')
      showDialog.value = false
      form.value = { name: '', description: '' }
      fetchProjects()
    }
  } catch (e) {
    ElMessage.error('创建失败')
  } finally {
    creating.value = false
  }
}

onMounted(fetchProjects)
</script>
