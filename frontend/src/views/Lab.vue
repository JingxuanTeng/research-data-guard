<template>
  <div class="lab-page">
    <div class="page-card">
      <div class="lab-head">
        <div class="lab-title">
          <span class="lab-icon"><Glyph name="lab" :size="26" /></span>
          <div>
            <h2>数据库实验中心</h2>
            <p class="lab-sub">
              课程《踩分点》18 项知识点 / 实验的交互式演示 ·
              <template v-if="counts">
                {{ counts.base_tables }} 表 / {{ counts.views }} 视图 / {{ counts.functions }} 函数 /
                {{ counts.procedures }} 过程 / {{ counts.triggers }} 触发器 / {{ counts.events }} 事件
              </template>
              <template v-else>对象统计加载中…</template>
            </p>
          </div>
        </div>
        <div class="lab-actions">
          <el-button :loading="loading" @click="loadOverview">
            <Glyph name="refresh" :size="14" />&nbsp;刷新基线
          </el-button>
          <el-tooltip :content="isAdmin ? '复位 6 张 lab_* 演示表并回收演示授权' : '需管理员'" :disabled="isAdmin">
            <span>
              <el-button
                type="danger"
                plain
                :disabled="!isAdmin || resetting"
                :loading="resetting"
                @click="resetDemo"
              >重启演示数据</el-button>
            </span>
          </el-tooltip>
        </div>
      </div>

      <el-alert
        v-if="errorMsg"
        type="error"
        :title="errorMsg"
        show-icon
        :closable="false"
        class="lab-gap"
      />
      <el-alert
        v-if="overview && overview.baseline && overview.baseline.all_ok === false"
        type="error"
        show-icon
        :closable="false"
        title="主库基线守恒被破坏：请核对下面 6 项实际值与预期值（演示数据可能被外部改动）"
        class="lab-gap"
      />

      <div v-if="overview" class="lab-baseline">
        <span class="lab-baseline-title">基线守恒</span>
        <el-tag
          v-for="item in baselineItems"
          :key="item.key"
          :type="item.ok ? 'success' : 'danger'"
          effect="light"
          class="lab-tag"
          :title="`预期：${item.expected}`"
        >{{ item.label }}：{{ item.actual }}</el-tag>
        <el-tag :type="overview.baseline.all_ok ? 'success' : 'danger'" effect="dark" class="lab-tag">
          {{ overview.baseline.all_ok ? '6 / 6 守恒' : '存在偏差' }}
        </el-tag>
      </div>

      <div v-if="overview" class="lab-caps">
        <el-tag
          v-for="cap in caps"
          :key="cap.key"
          :type="cap.ok ? 'info' : 'warning'"
          size="small"
          effect="plain"
          class="lab-tag"
        >{{ cap.label }}：{{ cap.ok ? '就绪' : '未配置 / 不可用' }}</el-tag>
        <span v-if="overview.duration_ms != null" class="lab-meta">总览耗时 {{ overview.duration_ms }} ms · {{ overview.backend_time }}</span>
      </div>
    </div>

    <div class="page-card lab-tabs-card">
      <el-tabs v-model="tab">
        <el-tab-pane label="a · 视图" name="a" lazy>
          <LabViewsPanel :key="'a-' + version" />
        </el-tab-pane>
        <el-tab-pane label="b · 索引" name="b" lazy>
          <LabIndexesPanel :key="'b-' + version" />
        </el-tab-pane>
        <el-tab-pane label="c · 完整性" name="c" lazy>
          <LabIntegrityPanel :key="'c-' + version" />
        </el-tab-pane>
        <el-tab-pane label="d · 过程与触发器" name="d" lazy>
          <LabRoutinePanel :key="'d-' + version" />
        </el-tab-pane>
        <el-tab-pane label="e · 备份与恢复" name="e" lazy>
          <LabBackupPanel :key="'e-' + version" @changed="loadOverview" />
        </el-tab-pane>
        <el-tab-pane label="f · 存取控制" name="f" lazy>
          <LabAclPanel :key="'f-' + version" />
        </el-tab-pane>
        <el-tab-pane label="g · 并发控制" name="g" lazy>
          <LabConcurrencyPanel :key="'g-' + version" />
        </el-tab-pane>
        <el-tab-pane label="h · 创新点" name="h" lazy>
          <LabInnovationsPanel :key="'h-' + version" />
        </el-tab-pane>
      </el-tabs>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import api, { errorMessage } from '../api'
import { ElMessage, ElMessageBox } from '../plugins/services'
import { useUserStore } from '../stores/user'
import Glyph from '../components/Glyph.vue'
import LabViewsPanel from './lab/LabViewsPanel.vue'
import LabIndexesPanel from './lab/LabIndexesPanel.vue'
import LabIntegrityPanel from './lab/LabIntegrityPanel.vue'
import LabRoutinePanel from './lab/LabRoutinePanel.vue'
import LabBackupPanel from './lab/LabBackupPanel.vue'
import LabAclPanel from './lab/LabAclPanel.vue'
import LabConcurrencyPanel from './lab/LabConcurrencyPanel.vue'
import LabInnovationsPanel from './lab/LabInnovationsPanel.vue'

const account = useUserStore()
const isAdmin = computed(() => account.userInfo?.role === 'admin' && account.userInfo?.user_id != null)

const tab = ref('a')
const overview = ref(null)
const loading = ref(false)
const resetting = ref(false)
const errorMsg = ref('')
// reset-demo 后自增，作为 8 个面板的 :key → 强制重挂载，避免残留旧表格
const version = ref(0)

const counts = computed(() => overview.value?.object_counts || null)
const baselineItems = computed(() => overview.value?.baseline?.items || [])

const CAP_LABELS = {
  lab_admin: '高权连接 rdg_lab_admin',
  backup_conn: '备份连接 rdg_backup',
  lab_demo: 'ACL 演示连接 rdg_lab_demo',
  readonly_conn: 'AI 只读连接 rdg_ai_ro',
  mysqldump: 'mysqldump.exe',
  mysql: 'mysql.exe',
  scheduler: '定时备份调度',
}
const caps = computed(() => {
  const c = overview.value?.capabilities
  if (!c) return []
  return Object.keys(CAP_LABELS).map((key) => {
    const v = c[key]
    let ok = false
    if (key === 'mysqldump' || key === 'mysql') ok = !!(v && v.available)
    else if (key === 'scheduler') ok = !!(v && (v.thread_alive === true || v.api_disabled === true))
    else ok = !!v
    return { key, label: CAP_LABELS[key], ok }
  })
})

/** 载入 /lab/overview：对象计数 + 6 项基线守恒 + 能力降级标志 */
async function loadOverview() {
  loading.value = true
  errorMsg.value = ''
  try {
    const { data } = await api.get('/lab/overview')
    overview.value = data.data
  } catch (e) {
    errorMsg.value = errorMessage(e, '加载实验中心总览失败')
  } finally {
    loading.value = false
  }
}

/** 复位 6 张 lab_* 演示表 + 回收演示授权（admin；二次确认） */
async function resetDemo() {
  if (!isAdmin.value) return
  try {
    await ElMessageBox.confirm(
      '将把 6 张 lab_* 演示表复位为种子并回收演示授权（不删审计、不清备份台账）。确认继续？',
      '重启演示数据',
      { type: 'warning', confirmButtonText: '确认复位', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  resetting.value = true
  errorMsg.value = ''
  try {
    await api.post('/lab/reset-demo')
    ElMessage.success('演示数据已复位')
    version.value += 1
    await loadOverview()
  } catch (e) {
    errorMsg.value = errorMessage(e, '复位演示数据失败')
    ElMessage.error(errorMsg.value)
  } finally {
    resetting.value = false
  }
}

onMounted(loadOverview)
</script>

<style scoped>
.lab-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; flex-wrap: wrap; }
.lab-title { display: flex; gap: 12px; align-items: flex-start; }
.lab-icon {
  width: 44px; height: 44px; border-radius: 12px; flex-shrink: 0;
  display: inline-flex; align-items: center; justify-content: center;
  background: #eaf7f2; color: var(--green); border: 1px solid #cbe9db;
}
.lab-sub { color: var(--muted); font-size: 13px; margin: 6px 0 0; }
.lab-actions { display: flex; gap: 8px; flex-wrap: wrap; }
.lab-gap { margin-top: 12px; }
.lab-baseline { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-top: 14px; }
.lab-baseline-title { font-size: 13px; color: var(--muted); margin-right: 2px; }
.lab-tag { max-width: 100%; }
.lab-caps { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-top: 10px; }
.lab-meta { font-size: 12px; color: var(--muted); margin-left: 4px; }
.lab-tabs-card { padding-top: 6px; }
</style>
