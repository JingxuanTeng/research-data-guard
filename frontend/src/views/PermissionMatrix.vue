<template>
  <div>
    <div class="page-card">
      <div class="pm-header">
        <div>
          <h2>项目权限矩阵{{ projectName ? ` · ${projectName}` : '' }}</h2>
          <p class="pm-sub">
            动作 × 项目内角色（viewer 只读 / reviewer 审核 / editor 编辑 / owner 所有者）。
            数据来自单一后端接口 <code>GET /api/v1/projects/permissions-matrix</code>，与各路由的 <code>require_*</code> 校验一致。
          </p>
        </div>
        <div class="pm-toolbar">
          <el-button @click="goBack">返回项目</el-button>
          <el-button type="primary" :loading="loading" @click="fetchMatrix">刷新</el-button>
        </div>
      </div>

      <el-alert
        type="info"
        show-icon
        :closable="false"
        style="margin-bottom:16px"
        title="角色等级：viewer(1) < reviewer(2) < editor(3) < owner(4)。低等级操作自动包含高等级能力；系统管理员 admin 全放行，不参与矩阵。"
      />

      <el-table :data="rows" v-loading="loading" stripe>
        <el-table-column prop="action" label="动作" width="160">
          <template #default="{ row }">
            <strong>{{ row.action }}</strong>
          </template>
        </el-table-column>
        <el-table-column
          v-for="role in roles"
          :key="role"
          :label="roleLabel(role)"
          width="150"
        >
          <template #default="{ row }">
            <el-tag v-if="row[role]" type="success" size="small">允许</el-tag>
            <el-tag v-else type="danger" size="small" effect="plain">拒绝</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="最低所需角色" width="180">
          <template #default="{ row }">
            <el-tag type="warning" size="small" effect="dark">{{ row.minRole || '-' }}</el-tag>
          </template>
        </el-table-column>
      </el-table>

      <el-empty v-if="!loading && rows.length === 0" description="暂无权限矩阵数据" :image-size="80" />
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api from '../api'
import { ElMessage } from '../plugins/services'

const route = useRoute()
const router = useRouter()

const roles = ref(['viewer', 'reviewer', 'editor', 'owner'])
const rows = ref([])
const loading = ref(false)
const projectName = ref('')

const ROLE_LABEL = {
  viewer: 'viewer 只读',
  reviewer: 'reviewer 审核',
  editor: 'editor 编辑',
  owner: 'owner 所有者',
}

const roleLabel = (role) => ROLE_LABEL[role] || role

/** 拉取矩阵：{roles[], actions[], matrix{action: {role: bool}}} → 表格行 */
const fetchMatrix = async () => {
  loading.value = true
  try {
    const res = await api.get('/projects/permissions-matrix')
    const data = res.data.data || {}
    if (Array.isArray(data.roles) && data.roles.length > 0) roles.value = data.roles
    const matrix = data.matrix || {}
    rows.value = (data.actions || Object.keys(matrix)).map((action) => {
      const row = { action }
      roles.value.forEach((role) => {
        row[role] = Boolean((matrix[action] || {})[role])
      })
      // 最低角色：按后端返回的角色顺序（低 → 高）取第一个允许的角色
      row.minRole = roles.value.find((role) => row[role]) || null
      return row
    })
  } catch (e) {
    rows.value = []
    ElMessage.error(e.apiMessage || '加载权限矩阵失败')
  } finally {
    loading.value = false
  }
}

const fetchProject = async () => {
  if (!route.params.id) return
  try {
    const res = await api.get(`/projects/${route.params.id}`)
    projectName.value = res.data.data?.name || ''
  } catch (e) {
    projectName.value = ''
  }
}

const goBack = () => {
  if (route.params.id) router.push(`/projects/${route.params.id}`)
  else router.push('/projects')
}

onMounted(() => {
  fetchMatrix()
  fetchProject()
})
</script>

<style scoped>
.pm-header { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; flex-wrap: wrap; margin-bottom: 16px; }
.pm-sub { color: var(--rdg-text-muted); font-size: 13px; margin: 6px 0 0; max-width: 720px; line-height: 1.6; }
.pm-toolbar { display: flex; gap: 8px; }
</style>
