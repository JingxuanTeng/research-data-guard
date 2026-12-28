<template>
  <div class="panel">
    <el-alert v-if="errorMsg" type="error" :title="errorMsg" show-icon :closable="false" class="mb" />

    <p class="lab-note">① 立即备份　→　② 核对文件与时间　→　③ 如需恢复，打开向导确认覆盖范围</p>
    <div v-if="check" role="status" class="lab-feedback" :class="{failed:!check.ok}">{{ check.text }}</div>
    <el-card shadow="never" class="bk-card">
      <div class="bk-top">
        <el-tooltip :content="isAdmin ? 'mysqldump --single-transaction --routines --triggers --events（rdg_backup）' : '需管理员'" :disabled="isAdmin">
          <span>
            <el-button type="primary" :disabled="!isAdmin || backingUp || restoring" :loading="backingUp" @click="doBackup">
              立即备份
            </el-button>
          </span>
        </el-tooltip>
        <el-tooltip :content="isAdmin ? '按 keep_n 清理旧的手动 / 调度备份文件（保留台账；pre_restore 不参与）' : '需管理员'" :disabled="isAdmin">
          <span>
            <el-button :disabled="!isAdmin || pruning || backingUp || restoring" :loading="pruning" @click="doPrune">
              按保留份数清理
            </el-button>
          </span>
        </el-tooltip>
        <el-button :loading="loading" @click="loadAll">
          <Glyph name="refresh" :size="13" />&nbsp;刷新
        </el-button>
        <span class="muted">
          备份目录：<span class="mono">{{ listData ? listData.dir : '—' }}</span> ·
          磁盘 {{ listData ? listData.file_count_on_disk : 0 }} 个文件 / {{ listData ? listData.disk_total_mb : 0 }} MB
        </span>
      </div>

      <div v-if="lastBackupResult" class="bk-result-line">
        <el-tag type="success">最近一次手动备份 #{{ lastBackupResult.backup_id }}</el-tag>
        <span class="mono bk-file">{{ lastBackupResult.file_name }}</span>
        <span class="muted">{{ lastBackupResult.file_size_human }} · {{ lastBackupResult.duration_ms }} ms</span>
      </div>
      <div v-if="pruneResult" class="bk-result-line">
        <el-tag type="warning">清理完成（keep_n={{ pruneResult.keep_n }}）</el-tag>
        <span class="muted">删除 {{ (pruneResult.deleted || []).length }} 个文件 · 释放 {{ pruneResult.freed_bytes }} 字节 · 文件缺失 {{ (pruneResult.missing_files || []).length }} · 失败 {{ (pruneResult.failed || []).length }}</span>
      </div>
    </el-card>

    <el-card v-if="restoreResult" shadow="never" class="bk-card bk-restore-result">
      <template #header><span class="card-title">最近一次恢复结果</span></template>
      <div class="kv-line">
        <el-tag :type="restoreResult.restored ? 'success' : 'danger'">{{ restoreResult.restored ? '恢复已完成' : '未恢复' }}</el-tag>
        <el-tag effect="plain">导入 {{ restoreResult.import_duration_ms }} ms</el-tag>
        <el-tag effect="plain">总耗时 {{ restoreResult.duration_ms }} ms</el-tag>
        <el-tag effect="plain">definer_stripped {{ restoreResult.definer_stripped }}</el-tag>
        <el-tag effect="plain">regranted_routines {{ restoreResult.regranted_routines }}</el-tag>
        <el-tag :type="restoreResult.baseline && restoreResult.baseline.all_ok ? 'success' : 'danger'">
          {{ restoreResult.baseline?.all_ok ? '基线核对通过' : '基线存在偏差' }}
        </el-tag>
      </div>
      <ul v-if="restoreResult.baseline?.items" class="baseline-check">
        <li v-for="item in restoreResult.baseline.items" :key="item.key">{{ item.label }} · {{ item.ok ? '通过' : '有偏差' }} · 实际 {{ item.actual }}，预期 {{ item.expected }}</li>
      </ul>
      <div class="muted">
        目标备份：<span class="mono">{{ restoreResult.file_name }}</span> ·
        pre_restore 快照：<span class="mono">{{ restoreResult.pre_restore_file }}</span>（backup_record #{{ restoreResult.pre_restore_id }}）
      </div>
    </el-card>

    <h3>备份时间线</h3>
    <p v-if="!listData?.items.length" class="lab-note empty-list">{{ loading ? '正在读取备份记录…' : '还没有备份。点击「立即备份」创建第一个恢复点。' }}</p>
    <ol v-else class="backup-line">
      <li v-for="r in listData.items.slice(0,5)" :key="r.backup_id">
        <div><strong>{{ r.created_at }} · {{ triggerNames[r.trigger_type] }}</strong>
          <p>#{{ r.backup_id }}　{{ r.file_size_human }} · {{ r.status !== 'success' ? '备份失败' : r.file_exists ? '文件在盘' : '文件已清理' }}</p>
        </div>
        <el-button plain size="small" :disabled="!isAdmin || !r.file_exists || r.status !== 'success' || backingUp || restoring || pruning" @click="openRestore(r)">恢复向导</el-button>
      </li>
    </ol>
    <details class="lab-more">
      <summary>定时备份 · {{ sched?.enabled ? '已启用' : '未启用' }}</summary>
      <div class="bk-sched">
        <span class="bk-sched-title">定时备份</span>
        <el-switch v-model="form.enabled" active-text="启用" inactive-text="停用" :disabled="!isAdmin || saving" />
        <span class="muted">每</span>
        <el-input-number v-model="form.interval_hours" :min="1" :max="24" :step="1" size="small" :disabled="!isAdmin || saving" />
        <span class="muted">小时</span>
        <span class="muted">每日时刻</span>
        <el-input
          v-model="form.daily_time"
          placeholder="HH:MM（可空）"
          size="small"
          class="bk-time"
          maxlength="5"
          :disabled="!isAdmin || saving"
        />
        <span class="muted">保留</span>
        <el-input-number v-model="form.keep_n" :min="1" :max="30" :step="1" size="small" :disabled="!isAdmin || saving" />
        <span class="muted">份</span>
        <el-tooltip :content="isAdmin ? 'PUT /lab/backup-schedule（按数据库 NOW() 计算 next_run_at）' : '需管理员'" :disabled="isAdmin">
          <span>
            <el-button type="primary" plain :disabled="!isAdmin || saving" :loading="saving" @click="saveSchedule">
              保存调度
            </el-button>
          </span>
        </el-tooltip>
      </div>

      <div v-if="sched" class="bk-sched-meta">
        <el-tag :type="sched.enabled ? 'success' : 'info'">{{ sched.enabled ? '调度已启用' : '调度未启用' }}</el-tag>
        <el-tag effect="plain">间隔 {{ sched.interval_hours }} h</el-tag>
        <el-tag effect="plain">保留 {{ sched.keep_n }} 份</el-tag>
        <el-tag effect="plain">daily_time {{ sched.daily_time || '—' }}</el-tag>
        <el-tag
          effect="plain"
          :type="sched.scheduler && sched.scheduler.thread_alive ? 'success' : 'info'"
        >调度线程：{{ schedulerText(sched.scheduler) }}</el-tag>
        <span class="muted">
          last_run_at: {{ sched.last_run_at || '—' }} · next_run_at: {{ sched.next_run_at || '—' }} ·
          服务器时间 {{ sched.server_time }}
        </span>
      </div>

    </details>
    <details class="lab-more">
      <summary>完整台账与下载（{{ listData?.total || 0 }}）</summary>
    <div class="sec-head">
      <h3>备份台账（{{ listData ? listData.total : 0 }} 条）</h3>
      <span class="muted">trigger_type：manual 手动 / schedule 定时 / pre_restore 恢复前快照</span>
    </div>
    <el-table :data="listData ? listData.items : []" v-loading="loading" stripe size="small" class="mb">
      <el-table-column prop="backup_id" label="#" width="56" />
      <el-table-column prop="file_name" label="文件名" min-width="290" show-overflow-tooltip />
      <el-table-column label="触发" width="112">
        <template #default="{ row }">
          <el-tag
            :type="row.trigger_type === 'manual' ? 'success' : (row.trigger_type === 'pre_restore' ? 'warning' : 'info')"
            size="small"
          >{{ row.trigger_type }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="file_size_human" label="大小" width="96" align="right" />
      <el-table-column label="状态" width="88">
        <template #default="{ row }">
          <el-tag :type="row.status === 'success' ? 'success' : 'danger'" size="small">{{ row.status }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="duration_ms" label="耗时 ms" width="92" align="right" />
      <el-table-column prop="operator_name" label="操作人" width="110" />
      <el-table-column prop="created_at" label="时间" min-width="150" />
      <el-table-column label="文件" width="82">
        <template #default="{ row }">
          <el-tag v-if="row.file_exists" type="success" size="small" effect="plain">在盘</el-tag>
          <el-tag v-else type="info" size="small" effect="plain">已清理</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="140" fixed="right">
        <template #default="{ row }">
          <el-tooltip :content="isAdmin ? (row.file_exists ? '下载 .sql（attachment）' : '文件已被保留策略清理') : '需管理员'" :disabled="isAdmin">
            <span>
              <el-button
                size="small"
                link
                type="primary"
                :disabled="!isAdmin || !row.file_exists || downloadingId === row.backup_id"
                :loading="downloadingId === row.backup_id"
                @click="download(row)"
              >下载</el-button>
            </span>
          </el-tooltip>
          <el-tooltip :content="isAdmin ? '整库恢复（需手输 RESTORE；自动先做 pre_restore 快照）' : '需管理员'" :disabled="isAdmin">
            <span>
              <el-button
                size="small"
                link
                type="danger"
                :disabled="!isAdmin || !row.file_exists || row.status !== 'success' || backingUp || restoring"
                @click="openRestore(row)"
              >恢复</el-button>
            </span>
          </el-tooltip>
        </template>
      </el-table-column>
    </el-table>

    </details>
    <details class="lab-more">
      <summary>备份与恢复命令参考</summary>
    <el-collapse v-model="openCmd" class="mb">
      <el-collapse-item title="命令面板 · ① 手动 mysqldump（rdg_backup 账号）" name="dump">
        <pre class="mono cmd-box">{{ CMD_DUMP }}</pre>
        <el-button size="small" @click="copyText(CMD_DUMP)">复制命令</el-button>
        <p class="muted cmd-note">口令走 <span class="mono">MYSQL_PWD</span> 环境变量（不写进命令行，避免出现在进程列表 / 历史）。<span class="mono">SHOW_ROUTINE</span> 已授予 rdg_backup，因此 <span class="mono">--routines</span> 能导出 3 函数 8 过程。</p>
      </el-collapse-item>
      <el-collapse-item title="命令面板 · ② 恢复（mysql 客户端，经 rdg_lab_admin）" name="restore">
        <pre class="mono cmd-box">{{ CMD_RESTORE }}</pre>
        <el-button size="small" @click="copyText(CMD_RESTORE)">复制命令</el-button>
        <p class="muted cmd-note">页面「恢复」按钮走同样流程并额外做三件事：自动 pre_restore 快照、剥离 dump 中全部 <span class="mono">DEFINER=…</span> 子句、导入后重授 rdg_ro 的 4 条例程级 EXECUTE（DROP PROCEDURE 会清除 mysql.procs_priv 授权）。</p>
      </el-collapse-item>
      <el-collapse-item title="命令面板 · ③ 定时调度说明（后端线程 / 系统计划任务）" name="cron">
        <pre class="mono cmd-box">{{ CMD_CRON }}</pre>
        <el-button size="small" @click="copyText(CMD_CRON)">复制命令</el-button>
        <p class="muted cmd-note">单实例假设：后端以 <span class="mono">uvicorn --workers 1</span> 运行；调度线程 <span class="mono">rdg-lab-scheduler</span> 每 30s 轮询 <span class="mono">backup_schedule</span>，到点前用条件更新 <span class="mono">next_run_at = :old</span> 抢占，失败也推进下次时间。</p>
      </el-collapse-item>
    </el-collapse>

    </details>
    <el-dialog v-model="restoreVisible" title="整库恢复向导" width="min(620px,94vw)" append-to-body :show-close="!restoring" :close-on-press-escape="!restoring" :close-on-click-modal="false">
      <h3 class="mb">{{ reviewed ? '第 2 步 · 手动确认整库恢复' : '第 1 步 · 核对恢复点和覆盖范围' }}</h3>
      <el-alert
        type="warning"
        :closable="false"
        show-icon
        title="恢复会把整个 research_data_guard 库回退到该备份时刻（含业务数据 / sys_user 口令 / audit_log / backup_record），并自动用当前状态生成 pre_restore 快照。"
        class="mb"
      />
      <el-descriptions :column="1" border size="small" class="mb">
        <el-descriptions-item label="目标备份">{{ restoreTarget && restoreTarget.file_name }}</el-descriptions-item>
        <el-descriptions-item label="大小 / 时间">
          {{ restoreTarget && restoreTarget.file_size_human }} · {{ restoreTarget && restoreTarget.created_at }}
        </el-descriptions-item>
        <el-descriptions-item label="导入账号">rdg_lab_admin（自动剥离 dump 中 DEFINER 子句）</el-descriptions-item>
      </el-descriptions>
      <p v-if="!reviewed">确认后系统会先创建恢复前快照，再导入所选文件并核对六项基线。请确认期间没有其他人写入数据。</p>
      <div v-else class="bk-restore-tip">
        请输入 <strong class="mono">RESTORE</strong> 以确认（区分大小写；输入不符不会向后端发送请求）：
      </div>
      <el-input v-if="reviewed" v-model="confirmText" placeholder="RESTORE" maxlength="16" class="mono" :disabled="restoring" />
      <template #footer>
        <el-button :disabled="restoring" @click="restoreVisible = false">取消</el-button>
        <el-button v-if="!reviewed" type="primary" @click="reviewed=true">下一步 · 确认风险</el-button>
        <el-button v-else type="danger" :disabled="confirmText.trim() !== 'RESTORE' || restoring" :loading="restoring" @click="doRestore">
          确认恢复
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import api, { errorMessage } from '../../api'
import { ElMessage, ElMessageBox } from '../../plugins/services'
import { useUserStore } from '../../stores/user'
import Glyph from '../../components/Glyph.vue'
import { useLab } from './labBook'

const emit = defineEmits(['changed'])

const CMD_DUMP = [
  '# PowerShell（口令走环境变量，不写进命令行）',
  "$env:MYSQL_PWD = '<rdg_backup 口令>'",
  "& 'C:\\Program Files\\MySQL\\MySQL Server 8.0\\bin\\mysqldump.exe' -h 127.0.0.1 -P 3306 -u rdg_backup ^",
  '  --single-transaction --routines --triggers --events --set-gtid-purged=OFF ^',
  '  --default-character-set=utf8mb4 research_data_guard > backups\\manual_backup.sql',
].join('\n')

const CMD_RESTORE = [
  '# PowerShell：先用页面「恢复」（自动剥离 DEFINER + pre_restore 快照）；如需命令行手工导入：',
  "$env:MYSQL_PWD = '<rdg_lab_admin 口令>'",
  "& 'C:\\Program Files\\MySQL\\MySQL Server 8.0\\bin\\mysql.exe' -h 127.0.0.1 -P 3306 -u rdg_lab_admin ^",
  '  --default-character-set=utf8mb4 research_data_guard < backups\\manual_backup_cleaned.sql',
  '# 注：dump 含 DEFINER 子句；rdg_lab_admin 已授 SYSTEM_USER，可直接导入（或先剥离 DEFINER）',
].join('\n')

const CMD_CRON = [
  '# 方式 A（推荐）：页面「定时备份」开关 → 写 backup_schedule；后端线程 rdg-lab-scheduler 到点自动执行',
  '#   周期：BACKUP_INTERVAL_HOURS / 每日时刻 daily_time（HH:MM，可空）/ 保留份数 keep_n',
  '# 方式 B：Windows 计划任务（无后端常驻时）',
  'schtasks /create /tn "rdg-lab-backup" /sc hourly /mo 6 /tr "powershell -File backend\\sql\\backup_db.ps1"',
  '# 方式 C：Linux crontab',
  '0 */6 * * * cd /opt/research-data-guard && bash backend/sql/backup_db.sh >> backups/cron.log 2>&1',
].join('\n')

const account = useUserStore()
// 与其它面板同口径：role === 'admin' 且 user_id 存在（stores/user.js 无 isAdmin getter）
const isAdmin = computed(() => account.userInfo?.role === 'admin' && account.userInfo?.user_id != null)

const loading = ref(false)
const backingUp = ref(false)
const pruning = ref(false)
const saving = ref(false)
const restoring = ref(false)
const downloadingId = ref(0)
const errorMsg = ref('')
const listData = ref(null)
const sched = ref(null)
const form = reactive({ enabled: false, interval_hours: 6, keep_n: 7, daily_time: '' })
const lastBackupResult = ref(null)
const pruneResult = ref(null)
const restoreResult = ref(null)
const restoreVisible = ref(false)
const restoreTarget = ref(null)
const confirmText = ref('')
const openCmd = ref(['dump'])

function schedulerText (s) {
  if (!s) return '—'
  if (s.thread_alive) return `运行中（轮询 ${s.poll_seconds}s）`
  if (s.api_disabled) return '已禁用（RDG_DISABLE_SCHEDULER=1）'
  return s.enabled ? '已启用但线程未启动' : '未启用'
}

function applySched (data) {
  if (!data) return
  sched.value = data
  form.enabled = !!data.enabled
  form.interval_hours = Number(data.interval_hours) || 6
  form.keep_n = Number(data.keep_n) || 7
  form.daily_time = data.daily_time || ''
}

/** GET /lab/backups?limit=50 + GET /lab/backup-schedule */
async function loadAll () {
  loading.value = true
  errorMsg.value = ''
  try {
    const [bkRes, scRes] = await Promise.all([
      api.get('/lab/backups', { params: { limit: 50 } }),
      api.get('/lab/backup-schedule'),
    ])
    listData.value = bkRes.data.data
    applySched(scRes.data.data)
    check.value = null
  } catch (e) {
    errorMsg.value = errorMessage(e, '加载备份台账 / 调度配置失败')
  } finally {
    loading.value = false
  }
}

/** POST /lab/backup（admin）：mysqldump 立即备份 */
async function doBackup () {
  if (!isAdmin.value || backingUp.value) return
  backingUp.value = true
  errorMsg.value = ''
  try {
    const { data } = await api.post('/lab/backup')
    lastBackupResult.value = data.data
    check.value = null
    log('手动备份', `备份 #${data.data.backup_id} · ${data.data.file_size_human}`, data.data.file_size > 0, data.data)
    ElMessage.success(`备份完成：#${data.data.backup_id}（${data.data.file_size_human}，${data.data.duration_ms} ms）`)
    await loadAll()
  } catch (e) {
    errorMsg.value = errorMessage(e, '备份失败')
    ElMessage.error(errorMsg.value)
  } finally {
    backingUp.value = false
  }
}

/** PUT /lab/backup-schedule（admin）：保存调度配置 */
async function saveSchedule () {
  if (!isAdmin.value || saving.value) return
  const daily = (form.daily_time || '').trim()
  if (daily && !/^([01]\d|2[0-3]):[0-5]\d$/.test(daily)) {
    ElMessage.warning('每日时刻格式应为 HH:MM（00:00~23:59），或留空表示按间隔小时')
    return
  }
  saving.value = true
  errorMsg.value = ''
  try {
    const payload = {
      enabled: !!form.enabled,
      interval_hours: Number(form.interval_hours) || 6,
      keep_n: Number(form.keep_n) || 7,
      daily_time: daily || null,
    }
    const { data } = await api.put('/lab/backup-schedule', payload)
    applySched(data.data)
    check.value = null
    ElMessage.success(payload.enabled ? `调度已保存，next_run_at=${data.data.next_run_at || '—'}` : '调度已停用（next_run_at 已清空）')
  } catch (e) {
    errorMsg.value = errorMessage(e, '保存调度失败')
  } finally {
    saving.value = false
  }
}

/** POST /lab/backups/prune（admin）：按 keep_n 清理旧备份文件 */
async function doPrune () {
  if (!isAdmin.value || pruning.value) return
  try {
    await ElMessageBox.confirm(
      `将按当前保留份数（keep_n=${sched.value ? sched.value.keep_n : '—'}）删除超出的手动 / 调度备份文件；只保留台账行，pre_restore 不参与。确认继续？`,
      '清理旧备份文件',
      { type: 'warning', confirmButtonText: '确认清理', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  pruning.value = true
  errorMsg.value = ''
  try {
    const { data } = await api.post('/lab/backups/prune')
    check.value = null
    pruneResult.value = data.data
    ElMessage.success(`清理完成：删除 ${(data.data.deleted || []).length} 个文件`)
    await loadAll()
  } catch (e) {
    errorMsg.value = errorMessage(e, '清理旧备份失败')
  } finally {
    pruning.value = false
  }
}

/** GET /lab/backups/{id}/download（admin）→ blob 下载 */
async function download (row) {
  if (!isAdmin.value || downloadingId.value) return
  downloadingId.value = row.backup_id
  errorMsg.value = ''
  try {
    const res = await api.get(`/lab/backups/${row.backup_id}/download`, { responseType: 'blob' })
    const url = URL.createObjectURL(res.data)
    const a = Object.assign(document.createElement('a'), { href: url, download: row.file_name })
    a.click()
    URL.revokeObjectURL(url)
  } catch (e) {
    // blob 请求出错时响应体是 Blob，需要读文本再解析
    errorMsg.value = errorMessage(e, '下载备份文件失败')
  } finally {
    downloadingId.value = 0
  }
}

function openRestore (row) {
  if (!isAdmin.value || !row) return
  reviewed.value = false
  restoreTarget.value = row
  confirmText.value = ''
  restoreVisible.value = true
}

/** POST /lab/backups/{id}/restore（admin）：前端先校验手输 RESTORE，后端再校验一次 */
async function doRestore () {
  if (!isAdmin.value || restoring.value || !restoreTarget.value || !reviewed.value) return
  if (confirmText.value.trim() !== 'RESTORE') {
    ElMessage.warning('请输入 RESTORE 以确认恢复')
    return
  }
  restoring.value = true
  errorMsg.value = ''
  try {
    const { data } = await api.post(`/lab/backups/${restoreTarget.value.backup_id}/restore`, { confirm: 'RESTORE' })
    restoreResult.value = data.data
    check.value = null
    const ok = data.data.restored && data.data.baseline?.all_ok
    log('整库恢复', `恢复点 #${restoreTarget.value.backup_id}，恢复前快照 #${data.data.pre_restore_id}，${ok ? '基线一致' : '请核对基线'}`, !!ok, data.data)
    restoreVisible.value = false
    if (ok) ElMessage.success('恢复完成，基线核对通过')
    else ElMessage.warning('恢复结果与预期不符，请检查环境详情')
    emit('changed')
    await loadAll()
  } catch (e) {
    errorMsg.value = errorMessage(e, '恢复失败')
    ElMessage.error(errorMsg.value)
  } finally {
    restoring.value = false
  }
}

/** 复制命令文本：失败时提示手动选择 */
async function copyText (text) {
  if (navigator.clipboard && navigator.clipboard.writeText) {
    try {
      await navigator.clipboard.writeText(text)
      ElMessage.success('已复制到剪贴板')
    } catch {
      ElMessage.warning('复制失败，请手动选择文本复制')
    }
  } else {
    ElMessage.warning('当前环境不支持剪贴板，请手动选择文本复制')
  }
}

const { log, play } = useLab('e')
const reviewed = ref(false)
const check = ref(null)
const triggerNames = { manual:'手动备份', schedule:'定时备份', pre_restore:'恢复前快照' }
async function inspect() {
  check.value = null
  errorMsg.value = ''
  try {
    const [bk, schedule] = await Promise.all([api.get('/lab/backups',{params:{limit:50}}),api.get('/lab/backup-schedule')])
    listData.value = bk.data.data
    const files = listData.value.items.filter(r => r.status === 'success' && r.file_exists && r.file_size > 0)
    const text = `调度${schedule.data.data.enabled ? '已启用' : '未启用'}。最近 ${listData.value.total} 条记录中有 ${files.length} 个成功且在盘的非空文件。` +
      (files.length ? '仅检查台账与文件状态，未执行恢复。' : '请先手动创建备份。')
    check.value = {ok:files.length > 0, text}
    log('备份状态检查', text, files.length ? true : null, listData.value)
    return true
  } catch(e) { errorMsg.value = errorMessage(e,'检查失败') }
}
defineExpose({runDemo:()=>play([['核对调度与备份台账', inspect]]),
  pending:computed(()=>loading.value || restoring.value || backingUp.value || pruning.value || saving.value || restoreVisible.value)})
onMounted(loadAll)
</script>

<style scoped>
.baseline-check{padding-left:18px;font-size:13px;margin:12px 0}
.backup-line{list-style:none;border-left:2px solid #d5e8df;margin:12px 8px 20px}
.backup-line li{display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;position:relative;padding:8px 0 8px 18px}
.backup-line li:before{content:"";position:absolute;left:-6px;top:14px;width:10px;height:10px;border-radius:50%;background:var(--green)}
.backup-line p{font-size:13px;color:var(--muted)}
.empty-list{padding:18px;border-radius:10px;background:#f4f8f6;margin:10px 0}

.mb { margin-bottom: 12px; }
.mono { font-family: ui-monospace, SFMono-Regular, Consolas, 'Courier New', monospace; }
.bk-card { margin-bottom: 14px; }
.bk-top { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-bottom: 12px; }
.bk-sched { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding: 10px 12px; background: #fafcfb; border: 1px solid var(--line); border-radius: 10px; }
.bk-sched-title { font-weight: 600; font-size: 13px; }
.bk-time { width: 120px; }
.bk-sched-meta { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-top: 10px; }
.bk-result-line { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-top: 10px; font-size: 13px; }
.bk-file { font-size: 12px; word-break: break-all; }
.bk-restore-result { border-left: 4px solid var(--el-color-warning); }
.sec-head { display: flex; justify-content: space-between; align-items: center; margin: 4px 0 8px; flex-wrap: wrap; gap: 8px; }
.sec-head h3 { margin: 0; font-size: 15px; }
.card-title { font-weight: 600; font-size: 14px; }
.kv-line { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 8px; }
.cmd-box {
  background: #f6f8f7; border: 1px solid var(--line); border-radius: 6px;
  padding: 10px 12px; font-size: 12px; line-height: 1.7; white-space: pre-wrap; word-break: break-all; margin: 0 0 8px;
}
.cmd-note { margin: 8px 0 0; line-height: 1.6; }
.bk-restore-tip { font-size: 13px; margin: 4px 0 8px; }
.muted { color: var(--muted); font-size: 12px; }
</style>
