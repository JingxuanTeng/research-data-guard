<template>
  <div class="lab-page">
    <div class="lab-head">
      <h1>数据库实验中心</h1>
      <div class="lab-actions">
        <button
          class="lab-env"
          title="环境详情与演示数据管理"
          :class="{ warn: status !== '环境正常' }"
          @click="envOpen = true"
        >
          <i></i>{{ status }}<ArrowDown />
        </button>
        <el-button :icon="Document" @click="reportOpen = true">实验报告</el-button>
      </div>
    </div>

    <el-dialog v-model="envOpen" title="实验环境" width="min(690px, 94vw)" append-to-body>
      <p v-if="counts">
        {{ counts.base_tables }} 张表 · {{ counts.views }} 个视图 · {{ counts.functions }} 个函数 ·
        {{ counts.procedures }} 个过程 · {{ counts.triggers }} 个触发器 · {{ counts.events }} 个事件
      </p>
      <el-alert v-if="errorMsg" type="error" :title="errorMsg" show-icon :closable="false" class="lab-gap" />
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
          >{{ item.label }}：{{ item.actual }}</el-tag
        >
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
          >{{ cap.label }}：{{ cap.ok ? '就绪' : '未配置 / 不可用' }}</el-tag
        >
        <span v-if="overview.duration_ms != null" class="lab-meta"
          >总览耗时 {{ overview.duration_ms }} ms · {{ overview.backend_time }}</span
        >
      </div>

      <template #footer>
        <el-button type="danger" plain :disabled="!isAdmin || locked" :loading="resetting" @click="resetDemo"
          >重启演示数据</el-button
        >
        <el-button type="primary" :loading="loading" @click="loadOverview">刷新基线</el-button>
      </template>
    </el-dialog>
    <el-dialog v-model="reportOpen" title="实验报告" width="min(720px, 94vw)" append-to-body>
      <p>
        已完成 {{ completed }} / 8 项 · 每项至少一次验证通过即记为完成。{{
          ephemeral ? '浏览器存储不可用，记录仅本次有效。' : '仅保存在本机当前账号下，每项最多保留 30 条。'
        }}
      </p>
      <div class="report-list">
        <details v-for="m in stages" :key="m.id" :open="current.id === m.id && !!m.rows.length">
          <summary>
            {{ m.no }}　{{ m.title }}　<span>{{ m.done ? '已完成' : m.rows.length ? '进行中' : '未开始' }}</span>
          </summary>
          <p v-if="!m.rows.length">尚未记录操作。{{ m.goal }}</p>
          <article v-for="(r, i) in m.rows" :key="i">
            <small>{{ r.time }}　{{ r.duration != null ? r.duration + ' ms' : '' }}</small>
            <b>{{ r.label }} · {{ r.pass === true ? '验证通过' : r.pass === false ? '未通过' : '操作记录' }}</b>
            <div>{{ r.summary }}</div>
            <pre v-if="r.sql">{{ r.sql }}</pre>
          </article>
        </details>
      </div>
      <template #footer>
        <el-button :disabled="locked || !history.length" @click="resetBook">清空记录</el-button>
        <el-button
          type="primary"
          :icon="Download"
          :disabled="!history.length"
          @click="exportReport(stages, account.userInfo.username)"
          >导出报告 (.md)</el-button
        >
      </template>
    </el-dialog>

    <div class="lab-layout">
      <nav class="lab-nav paper" aria-label="实验目录" :class="{ expanded: navOpen }">
        <div class="nav-label">
          <b>实验目录</b><span>{{ completed }} / 8 已完成</span>
        </div>
        <div class="lab-progress"><div :style="{ transform: 'scaleX(' + completed / 8 + ')' }"></div></div>
        <button class="nav-toggle" :aria-expanded="navOpen" @click="navOpen = !navOpen">
          {{ current.no }}　{{ current.name }} <ArrowDown />
        </button>
        <div class="lessons">
          <button
            v-for="m in stages"
            :key="m.id"
            :disabled="locked"
            :aria-current="current.id === m.id ? 'step' : undefined"
            :title="m.done ? '已完成' : m.rows.length ? '进行中' : '未开始'"
            @click="select(m.id)"
          >
            <span>{{ m.no }}</span
            >{{ m.name }}
            <Glyph v-if="m.done" class="ok-icon" name="check" :size="16" />
            <i v-else :class="{ started: m.rows.length }"></i>
          </button>
        </div>
      </nav>

      <section class="lab-desk paper" aria-labelledby="lesson-title">
        <header class="lab-hero">
          <LabArt class="lab-art" />
          <div class="lab-hero-text">
            <div class="lesson-number">实验 {{ current.no }} <span v-if="current.done">已完成</span></div>
            <h2 id="lesson-title">{{ current.title }}</h2>
            <p>{{ current.goal }}</p>
          </div>
        </header>
        <div class="lab-modes">
          <b><Glyph name="experiments" :size="18" />实验操作</b>
          <div class="demo-line">
            <span aria-live="polite">{{ running ? action : adminOnly ? '一键演示需管理员' : current.demo }}</span>
            <el-button
              type="primary"
              :icon="VideoPlay"
              :loading="running"
              :disabled="locked || adminOnly"
              @click="panel.runDemo()"
            >
              {{ running ? '演示中' : '一键演示' }}
            </el-button>
          </div>
        </div>
        <div v-if="errorMsg" role="alert" class="lab-warning">
          {{ errorMsg }} <button @click="loadOverview">重试</button>
        </div>
        <div v-if="overview?.baseline?.all_ok === false" class="lab-warning">
          主库基线存在偏差，请先<button @click="envOpen = true">核对实验环境</button>。
        </div>
        <div class="lab-body" :inert="running || resetting">
          <keep-alive :key="version">
            <component
              :is="panels[current.id]"
              ref="panel"
              v-bind="current.id === 'd' ? { versions } : {}"
              @changed="loadOverview"
            />
          </keep-alive>
        </div>
        <footer class="lab-foot" v-if="current.rows.length">
          <button @click="reportOpen = true"><Document />查看记录（{{ current.rows.length }}）</button>
          <button v-if="Number(current.no) < 8" :disabled="locked" @click="select(stages[Number(current.no)].id)">
            下一项 · {{ stages[Number(current.no)].name }} <Glyph name="arrow" :size="15" />
          </button>
        </footer>
      </section>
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
import { useRoute, useRouter } from 'vue-router'
import { Document, VideoPlay, ArrowDown, Download } from '@element-plus/icons-vue'
import { provideBook, exportReport } from './lab/labBook'
import LabArt from './lab/LabArt.vue'

const account = useUserStore()
const isAdmin = computed(() => account.userInfo?.role === 'admin' && account.userInfo?.user_id != null)

const panels = {
  a: LabViewsPanel,
  b: LabIndexesPanel,
  c: LabIntegrityPanel,
  d: LabRoutinePanel,
  e: LabBackupPanel,
  f: LabAclPanel,
  g: LabConcurrencyPanel,
  h: LabInnovationsPanel,
}
const { stages, history, completed, ephemeral, clear, action, running } = provideBook(account.userInfo?.user_id)
const route = useRoute()
const router = useRouter()
const current = computed(() => stages.value.find((m) => m.id === route.query.lesson) || stages.value[0])
const panel = ref(null)
const envOpen = ref(false)
const reportOpen = ref(false)
const navOpen = ref(false)
const locked = computed(() => running.value || resetting.value || !!panel.value?.pending)
const adminOnly = computed(() => !isAdmin.value && ['a', 'c', 'd', 'f', 'g'].includes(current.value.id))
const status = computed(() => {
  if (errorMsg.value) return '检查失败'
  if (!overview.value || loading.value) return '环境检查中'
  if (!overview.value.baseline.all_ok) return '基线有偏差'
  return caps.value.every((c) => c.ok) ? '环境正常' : '部分功能不可用'
})
function select(id) {
  if (locked.value) return
  navOpen.value = false
  router.replace({ query: { ...route.query, lesson: id } })
  window.scrollTo({ top: 0 })
}
async function resetBook() {
  try {
    await ElMessageBox.confirm('只清除本机当前账号的实验记录及进度，不修改数据库。', '清空实验记录？', {
      type: 'warning',
      confirmButtonText: '确认清空',
      cancelButtonText: '取消',
    })
  } catch {
    return
  }
  clear()
  reportOpen.value = false
}
const overview = ref(null)
const loading = ref(false)
const resetting = ref(false)
const errorMsg = ref('')
// reset-demo 后自增，作为 8 个面板的 :key → 强制重挂载，避免残留旧表格
const version = ref(0)

const counts = computed(() => overview.value?.object_counts || null)
const baselineItems = computed(() => overview.value?.baseline?.items || [])

const versions = computed(() =>
  (baselineItems.value.find((i) => i.key === 'dataset_version')?.actual || '')
    .split(',')
    .filter(Boolean)
    .map((item) => {
      const [id, name, state] = item.split(':')
      return { id: Number(id), name, state }
    }),
)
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
    envOpen.value = false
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

<style scoped src="./lab/lab.css"></style>
