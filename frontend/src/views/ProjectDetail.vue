<template>
  <div>
    <div class="page-card">
      <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:12px;flex-wrap:wrap">
        <div>
          <h2>{{ project.name || '项目详情' }}</h2>
          <p class="pd-desc">{{ project.description }}</p>
        </div>
        <el-button type="primary" plain @click="$router.push(`/projects/${route.params.id}/permissions`)">
          权限矩阵
        </el-button>
      </div>
    </div>
    <el-row :gutter="16">
      <el-col :xs="12" :sm="6">
        <div class="page-card stat-card">
          <div class="stat-value">{{ stats.datasets }}</div>
          <div class="stat-label">数据集</div>
        </div>
      </el-col>
      <el-col :xs="12" :sm="6">
        <div class="page-card stat-card">
          <div class="stat-value">{{ stats.versions }}</div>
          <div class="stat-label">数据版本</div>
        </div>
      </el-col>
      <el-col :xs="12" :sm="6">
        <div class="page-card stat-card">
          <div class="stat-value" :style="{ color: stats.openIssues > 0 ? 'var(--rdg-danger)' : 'var(--rdg-success)' }">{{ stats.openIssues }}</div>
          <div class="stat-label">未解决异常</div>
        </div>
      </el-col>
      <el-col :xs="12" :sm="6">
        <div class="page-card stat-card">
          <div class="stat-value">{{ stats.experiments }}</div>
          <div class="stat-label">实验数</div>
        </div>
      </el-col>
    </el-row>

    <div class="page-card">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:16px">
        <h3>数据集列表</h3>
        <el-button v-if="canCreate" type="primary" :loading="creating" @click="createDataset">新建数据集</el-button>
      </div>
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

    <div class="page-card">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:16px">
        <h3>项目成员</h3>
        <div style="display:flex;gap:8px;align-items:center">
          <el-select v-model="newMember.user_id" placeholder="选择用户" filterable style="width:180px">
            <el-option
              v-for="u in candidates"
              :key="u.user_id"
              :label="`${u.display_name}（${u.username}）`"
              :value="u.user_id"
              :disabled="memberIds.includes(u.user_id)"
            />
          </el-select>
          <el-select v-model="newMember.role" style="width:130px">
            <el-option label="editor 编辑" value="editor" />
            <el-option label="reviewer 审核" value="reviewer" />
            <el-option label="viewer 只读" value="viewer" />
          </el-select>
          <el-button type="primary" :loading="adding" @click="addMember">添加成员</el-button>
        </div>
      </div>

      <el-table :data="members" stripe>
        <el-table-column label="成员" width="200">
          <template #default="{ row }">
            {{ userName(row.user_id) }}
            <el-tag v-if="row.user_id === project.owner_id" type="warning" size="small" style="margin-left:6px">所有者</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="角色" width="180">
          <template #default="{ row }">
            <el-select
              :model-value="row.role"
              size="small"
              :disabled="row.user_id === project.owner_id"
              @change="(v) => changeRole(row, v)"
            >
              <el-option label="owner" value="owner" />
              <el-option label="editor" value="editor" />
              <el-option label="reviewer" value="reviewer" />
              <el-option label="viewer" value="viewer" />
            </el-select>
          </template>
        </el-table-column>
        <el-table-column prop="joined_at" label="加入时间" width="180">
          <template #default="{ row }">{{ formatDate(row.joined_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="110">
          <template #default="{ row }">
            <el-button
              size="small"
              type="danger"
              link
              :disabled="row.user_id === project.owner_id"
              @click="removeMember(row)"
            >移除</el-button>
          </template>
        </el-table-column>
      </el-table>
      <el-alert
        type="info"
        :closable="false"
        show-icon
        style="margin-top:12px"
        title="角色权限：viewer 只读 → reviewer 可发布/豁免 → editor 可上传/建版本/修复 → owner 可管理成员"
      />
    </div>
  </div>
</template>

<script setup>
import { ref, computed, watch, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { useUserStore } from '../stores/user'
import api from '../api'
import { ElMessage, ElMessageBox } from '../plugins/services'

const route = useRoute()
const project = ref({})
const datasets = ref([])
const members = ref([])
const candidates = ref([])
const stats = ref({ datasets: 0, versions: 0, openIssues: 0, experiments: 0 })
const newMember = ref({ user_id: null, role: 'editor' })
const adding = ref(false)

const memberIds = computed(() => members.value.map((m) => m.user_id))
const userName = (id) => {
  const u = candidates.value.find((x) => x.user_id === id)
  return u ? `${u.display_name}（${u.username}）` : `用户#${id}`
}
const formatDate = (v) => (v ? String(v).replace('T', ' ').slice(0, 19) : '-')

const fetchData = async () => {
  const pid = route.params.id
  try {
    const [pRes, dRes, ovRes] = await Promise.all([
      api.get(`/projects/${pid}`),
      api.get(`/datasets?project_id=${pid}`),
      api.get('/stats/project-overview').catch(() => ({ data: { data: [] } })),
    ])
    project.value = pRes.data.data || {}
    datasets.value = dRes.data.data || []
    const overviewList = ovRes.data?.data || []
    const ov = overviewList.find((item) => Number(item.project_id) === Number(pid))
    stats.value = {
      datasets: ov ? Number(ov.dataset_count ?? datasets.value.length) : datasets.value.length,
      versions: ov ? Number(ov.version_count ?? 0) : 0,
      openIssues: ov ? Number(ov.open_issue_count ?? 0) : 0,
      experiments: ov ? Number(ov.experiment_count ?? 0) : 0,
    }
  } catch (e) {
    ElMessage.error('加载项目失败')
  }
}

const account = useUserStore()
const creating = ref(false)
const canCreate = computed(() => {
  const user = account.userInfo
  return user && (user.role === 'admin' || user.user_id === project.value.owner_id ||
    members.value.some(m => m.user_id === user.user_id && ['owner', 'editor'].includes(m.role)))
})
const createDataset = async () => {
  const projectId = Number(route.params.id)
  const result = await ElMessageBox.prompt('数据集名称', '新建数据集', {
    confirmButtonText: '创建',
    cancelButtonText: '取消',
    inputValidator: value => !!value?.trim() || '请输入数据集名称',
  }).catch(() => null)
  if (!result) return
  creating.value = true
  try {
    await api.post('/datasets', { project_id: projectId, name: result.value.trim() })
    ElMessage.success('数据集已创建')
    await fetchData()
  } catch (e) {
    ElMessage.error(e.apiMessage || '创建数据集失败')
  } finally {
    creating.value = false
  }
}

const fetchMembers = async () => {
  try {
    const res = await api.get(`/projects/${route.params.id}/members`)
    members.value = res.data.data || []
  } catch (e) {
    members.value = []
  }
}

const fetchCandidates = async () => {
  try {
    const res = await api.get('/auth/users')
    candidates.value = res.data.data || []
  } catch (e) {
    candidates.value = []
  }
}

const addMember = async () => {
  if (!newMember.value.user_id) {
    ElMessage.warning('请选择用户')
    return
  }
  adding.value = true
  try {
    await api.post(`/projects/${route.params.id}/members`, {
      user_id: newMember.value.user_id,
      role: newMember.value.role,
    })
    ElMessage.success('成员已添加')
    newMember.value = { user_id: null, role: 'editor' }
    await fetchMembers()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '添加成员失败')
  } finally {
    adding.value = false
  }
}

const changeRole = async (row, role) => {
  try {
    await api.put(`/projects/${route.params.id}/members/${row.user_id}`, { role })
    ElMessage.success('角色已更新')
    await fetchMembers()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '修改角色失败')
    await fetchMembers()
  }
}

const removeMember = async (row) => {
  try {
    await ElMessageBox.confirm(`确认将 ${userName(row.user_id)} 移出项目？`, '提示', { type: 'warning' })
  } catch (e) { return }
  try {
    await api.delete(`/projects/${route.params.id}/members/${row.user_id}`)
    ElMessage.success('成员已移除')
    await fetchMembers()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '移除失败')
  }
}

watch(() => route.params.id, async (newId, oldId) => {
  if (newId && newId !== oldId) {
    await Promise.all([fetchData(), fetchMembers()])
  }
})

onMounted(async () => {
  await Promise.all([fetchData(), fetchMembers(), fetchCandidates()])
})
</script>

<style scoped>
.pd-desc {
  color: var(--rdg-text-muted);
  font-size: 13.5px;
  margin: 6px 0 0;
}
</style>
