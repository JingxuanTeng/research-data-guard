<template>
  <div class="panel">
    <el-alert v-if="errorMsg" type="error" :title="errorMsg" show-icon :closable="false" class="mb" />

    <el-row :gutter="14">
      <el-col :xs="24" :lg="12">
        <el-card shadow="never" class="ac-card">
          <template #header>
            <div class="ac-card-head">
              <span class="card-title">账号清单（{{ accountsData ? accountsData.account_count : 0 }} 个账号 · {{ accountsData ? accountsData.row_count : 0 }} 行 user@host）</span>
              <el-button size="small" :loading="loading" @click="loadAll">
                <Glyph name="refresh" :size="13" />&nbsp;刷新
              </el-button>
            </div>
          </template>
          <p class="ac-note">业务账号（rdg_app / rdg_ro / rdg_ai_ro，各 @localhost 与 @%）+ 实验支撑账号（rdg_backup / rdg_lab_admin / rdg_lab_demo，仅 @localhost）；只显示是否设置口令，不返回任何口令哈希。</p>
          <el-table :data="accountsData ? accountsData.items : []" v-loading="loading" size="small" stripe>
            <el-table-column prop="user" label="账号" min-width="130" />
            <el-table-column prop="host" label="host" width="96" />
            <el-table-column label="分组" width="82">
              <template #default="{ row }">
                <el-tag :type="row.group === 'lab' ? 'success' : 'info'" size="small" effect="plain">
                  {{ row.group === 'lab' ? '实验支撑' : '业务' }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="plugin" label="认证插件" min-width="170" show-overflow-tooltip />
            <el-table-column label="口令" width="70" align="center">
              <template #default="{ row }">
                <el-tag v-if="row.has_password" type="success" size="small" effect="plain">已设</el-tag>
                <el-tag v-else type="info" size="small" effect="plain">无</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="remark" label="说明" min-width="200" show-overflow-tooltip />
          </el-table>
        </el-card>

        <el-card shadow="never" class="ac-card">
          <template #header><span class="card-title">SHOW GRANTS 授权清单（{{ grantAccounts.length }} 行）</span></template>
          <el-collapse v-model="openGrants">
            <el-collapse-item
              v-for="a in grantAccounts"
              :key="a.user + '@' + a.host"
              :name="a.user + '@' + a.host"
            >
              <template #title>
                <span class="mono ac-grant-title">{{ a.user }}@{{ a.host }}</span>
                <el-tag size="small" effect="plain" class="ac-grant-tag">{{ a.line_count }} 行</el-tag>
                <el-tag v-if="a.has_sys_user" type="danger" size="small" effect="plain" class="ac-grant-tag">含 sys_user</el-tag>
                <el-tag v-if="a.has_lab_acl_demo" type="warning" size="small" effect="plain" class="ac-grant-tag">含 lab_acl_demo</el-tag>
              </template>
              <pre class="mono grants-box">{{ a.grants.join('\n') }}</pre>
            </el-collapse-item>
          </el-collapse>
        </el-card>

        <el-card shadow="never" class="ac-card">
          <template #header><span class="card-title">AI 只读反证（rdg_ai_ro 读 sys_user → 预期 1142）</span></template>
          <el-button size="small" :loading="busy === 'ai'" :disabled="!!busy" @click="runAi">执行 1142 反证</el-button>
          <template v-if="aiCheck">
            <div class="kv-line ac-ai-line">
              <el-tag :type="aiCheck.denied ? 'success' : 'danger'" effect="dark">
                {{ aiCheck.denied ? '1142 已拦截 ✓' : `errno ${aiCheck.errno}` }}
              </el-tag>
              <el-tag effect="plain">{{ aiCheck.account }}</el-tag>
              <el-tag effect="plain">{{ aiCheck.duration_ms }} ms</el-tag>
            </div>
            <div class="mono sql-box">{{ aiCheck.sql }}</div>
            <div class="err-msg mono">{{ aiCheck.message }}</div>
            <p class="ac-note ac-mt">{{ aiCheck.scope }}</p>
          </template>
        </el-card>
      </el-col>

      <el-col :xs="24" :lg="12">
        <el-card shadow="never" class="ac-card">
          <template #header>
            <span class="card-title">自主存取控制三步演示 · <span class="mono">research_data_guard.lab_acl_demo</span>（被授权方 rdg_lab_demo）</span>
          </template>

          <div class="ac-steps">
            <div class="ac-step">
              <div class="ac-step-head">
                <span class="ac-step-no">①</span>
                <strong>未授权读 → 1142</strong>
                <el-tag v-if="probe && probe.authorized === false" type="success" size="small" effect="dark">errno {{ probe.errno }}</el-tag>
                <el-tag v-else-if="probe && probe.authorized" type="warning" size="small">当前已授权</el-tag>
                <el-tag v-else type="info" size="small" effect="plain">未探测</el-tag>
              </div>
              <p class="ac-step-desc">用 rdg_lab_demo 连接（初始仅 USAGE）执行 SELECT * FROM lab_acl_demo。</p>
              <el-tooltip :content="isAdmin ? 'POST /lab/acl/test：纯探测，不改授权' : '需管理员'" :disabled="isAdmin">
                <span>
                  <el-button size="small" :disabled="!isAdmin || !!busy" :loading="busy === 'test'" @click="runTest">执行探测</el-button>
                </span>
              </el-tooltip>
            </div>

            <div class="ac-step">
              <div class="ac-step-head">
                <span class="ac-step-no">②</span>
                <strong>GRANT SELECT → 读到 2 行</strong>
                <el-tag v-if="demoGranted" type="success" size="small" effect="dark">已授权</el-tag>
                <el-tag v-else type="info" size="small" effect="plain">未授权</el-tag>
              </div>
              <p class="ac-step-desc"><span class="mono">GRANT SELECT ON research_data_guard.lab_acl_demo TO 'rdg_lab_demo'@'localhost'</span>，随后立刻用 demo 连接重读。</p>
              <el-tooltip :content="isAdmin ? 'POST /lab/acl/grant（幂等）' : '需管理员'" :disabled="isAdmin">
                <span>
                  <el-button size="small" type="primary" :disabled="!isAdmin || !!busy" :loading="busy === 'grant'" @click="doGrant">授予 SELECT</el-button>
                </span>
              </el-tooltip>
            </div>

            <div class="ac-step">
              <div class="ac-step-head">
                <span class="ac-step-no">③</span>
                <strong>REVOKE → 回到 1142</strong>
                <el-tag v-if="probe && probe.authorized === false && probe.errno === 1142" type="success" size="small" effect="dark">已是 1142</el-tag>
                <el-tag v-else-if="demoGranted" type="warning" size="small">待回收</el-tag>
                <el-tag v-else type="info" size="small" effect="plain">—</el-tag>
              </div>
              <p class="ac-step-desc">二次确认后回收表级 SELECT；回收后 SHOW GRANTS 仅剩 <span class="mono">GRANT USAGE ON *.*</span>。</p>
              <el-tooltip :content="isAdmin ? 'POST /lab/acl/revoke（需确认；已回收 → 409）' : '需管理员'" :disabled="isAdmin">
                <span>
                  <el-button size="small" type="danger" plain :disabled="!isAdmin || !!busy" :loading="busy === 'revoke'" @click="doRevoke">回收 SELECT</el-button>
                </span>
              </el-tooltip>
            </div>
          </div>

          <template v-if="probe">
            <div class="ac-probe-box" :class="probe.authorized ? 'is-ok' : 'is-bad'">
              <div class="ac-probe-line">
                <el-tag :type="probe.authorized ? 'success' : 'danger'" effect="dark">
                  {{ probe.authorized ? `读取成功 · ${probe.row_count} 行` : `读取被拒 · errno ${probe.errno}` }}
                </el-tag>
                <span class="muted">sqlstate {{ probe.sqlstate || '—' }} · {{ probe.duration_ms }} ms</span>
              </div>
              <div v-if="probe.message" class="err-msg mono">{{ probe.message }}</div>
            </div>
            <el-table v-if="probe.authorized && probe.rows && probe.rows.length" :data="probe.rows" size="small" border class="ac-mt">
              <el-table-column prop="id" label="id" width="60" />
              <el-table-column prop="item" label="item" min-width="150" />
              <el-table-column prop="note" label="note" min-width="220" />
            </el-table>
          </template>
          <el-empty v-else description="点「执行探测」查看 rdg_lab_demo 当前能否读取 lab_acl_demo" :image-size="56" />
        </el-card>
      </el-col>
    </el-row>

    <el-card shadow="never" class="ac-card ac-why">
      <template #header><span class="card-title">为何不用 rdg_ro 做 1142 演示？</span></template>
      <ul class="ac-why-list">
        <li><span class="mono">rdg_ro</span> 持有<strong>库级</strong> <span class="mono">GRANT SELECT ON research_data_guard.*</span>；MySQL 中库级权限覆盖表级回收（<span class="mono">REVOKE SELECT ON db.tbl</span> 后仍可读），1142 永远演示不出来。</li>
        <li>因此新增 <span class="mono">rdg_lab_demo@localhost</span>（初始<strong>仅 USAGE</strong>）作为被授权方；本演示<strong>不触碰</strong> rdg_app / rdg_ro / rdg_ai_ro 的任何既有授权。</li>
        <li>回收后 rdg_lab_demo 回到「仅 USAGE」基线；rdg_ro 仍为「库级 SELECT + 4 条例程级 EXECUTE = 6 行」。</li>
      </ul>
    </el-card>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import api, { errorMessage } from '../../api'
import { ElMessage, ElMessageBox } from '../../plugins/services'
import { useUserStore } from '../../stores/user'
import Glyph from '../../components/Glyph.vue'

const account = useUserStore()
const isAdmin = computed(() => account.userInfo?.role === 'admin' && account.userInfo?.user_id != null)

const loading = ref(false)
const busy = ref('')
const errorMsg = ref('')
const accountsData = ref(null)
const grantsData = ref(null)
const probe = ref(null)
const aiCheck = ref(null)
const openGrants = ref([])

const grantAccounts = computed(() => (grantsData.value ? grantsData.value.accounts || [] : []))
const demoGranted = computed(() => grantAccounts.value.some(
  (a) => a.user === 'rdg_lab_demo' && a.host === 'localhost' && a.has_lab_acl_demo,
))

/** GET /lab/acl/accounts + GET /lab/acl/grants */
async function loadGrantsAndAccounts () {
  const [accRes, grantRes] = await Promise.all([
    api.get('/lab/acl/accounts'),
    api.get('/lab/acl/grants'),
  ])
  accountsData.value = accRes.data.data
  grantsData.value = grantRes.data.data
}

async function loadAll () {
  loading.value = true
  errorMsg.value = ''
  try {
    await loadGrantsAndAccounts()
  } catch (e) {
    errorMsg.value = errorMessage(e, '加载账号 / 授权清单失败')
  } finally {
    loading.value = false
  }
}

/** POST /lab/acl/test（admin）：纯探测 rdg_lab_demo 是否能读 lab_acl_demo */
async function runTest () {
  if (!isAdmin.value || busy.value) return
  busy.value = 'test'
  errorMsg.value = ''
  try {
    const { data } = await api.post('/lab/acl/test')
    probe.value = data.data
  } catch (e) {
    errorMsg.value = errorMessage(e, 'ACL 探测失败')
  } finally {
    busy.value = ''
  }
}

/** POST /lab/acl/grant（admin）：GRANT SELECT → 立刻探测应读到 2 行 */
async function doGrant () {
  if (!isAdmin.value || busy.value) return
  busy.value = 'grant'
  errorMsg.value = ''
  try {
    const { data } = await api.post('/lab/acl/grant')
    const d = data.data
    probe.value = d.probe
    ElMessage.success(d.probe && d.probe.authorized ? `已授予 SELECT，rdg_lab_demo 读到 ${d.probe.row_count} 行` : '已执行 GRANT')
    await loadGrantsAndAccounts()
  } catch (e) {
    errorMsg.value = errorMessage(e, '授予 SELECT 失败')
  } finally {
    busy.value = ''
  }
}

/** POST /lab/acl/revoke（admin，二次确认）：回收 → 回到 1142 */
async function doRevoke () {
  if (!isAdmin.value || busy.value) return
  try {
    await ElMessageBox.confirm(
      "将执行 REVOKE SELECT ON research_data_guard.lab_acl_demo FROM 'rdg_lab_demo'@'localhost'，回收后该账号回到仅 USAGE（再读 → 1142）。确认回收？",
      '回收演示授权',
      { type: 'warning', confirmButtonText: '确认回收', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  busy.value = 'revoke'
  errorMsg.value = ''
  try {
    const { data } = await api.post('/lab/acl/revoke')
    const d = data.data
    probe.value = d.probe
    ElMessage.success('已回收 SELECT，rdg_lab_demo 回到未授权基线（1142）')
    await loadGrantsAndAccounts()
  } catch (e) {
    errorMsg.value = errorMessage(e, '回收授权失败')
    await loadGrantsAndAccounts().catch(() => {})
  } finally {
    busy.value = ''
  }
}

/** GET /lab/acl/ai-readonly-check（登录可读）：rdg_ai_ro 读 sys_user → 1142 */
async function runAi () {
  if (busy.value) return
  busy.value = 'ai'
  errorMsg.value = ''
  try {
    const { data } = await api.get('/lab/acl/ai-readonly-check')
    aiCheck.value = data.data
  } catch (e) {
    errorMsg.value = errorMessage(e, 'AI 只读反证执行失败')
  } finally {
    busy.value = ''
  }
}

onMounted(async () => {
  await loadAll()
  if (isAdmin.value) {
    await runTest()
  }
})
</script>

<style scoped>
.mb { margin-bottom: 12px; }
.mt, .ac-mt { margin-top: 10px; }
.mono { font-family: ui-monospace, SFMono-Regular, Consolas, 'Courier New', monospace; }
.ac-card { margin-bottom: 14px; }
.ac-card-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap; }
.card-title { font-weight: 600; font-size: 14px; }
.ac-note { font-size: 12px; color: var(--muted); margin: 0 0 8px; line-height: 1.6; }
.ac-grant-title { font-size: 13px; }
.ac-grant-tag { margin-left: 6px; }
.grants-box {
  background: #f6f8f7; border: 1px solid var(--line); border-radius: 6px;
  padding: 8px 10px; font-size: 12px; line-height: 1.7; white-space: pre-wrap; word-break: break-all; margin: 0;
  max-height: 240px; overflow: auto;
}
.sql-box {
  background: #f6f8f7; border: 1px solid var(--line); border-radius: 6px;
  padding: 8px 10px; font-size: 12px; color: #405550; margin: 8px 0 6px; white-space: pre-wrap; word-break: break-all;
}
.err-msg { font-size: 12px; color: #7a2f2f; word-break: break-all; white-space: pre-wrap; }
.ac-ai-line { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 10px; }
.ac-steps { display: flex; flex-direction: column; gap: 10px; margin-bottom: 12px; }
.ac-step { border: 1px solid var(--line); border-radius: 10px; padding: 10px 12px; background: #fafcfb; }
.ac-step-head { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 4px; }
.ac-step-no { font-weight: 700; color: var(--green); }
.ac-step-desc { font-size: 12px; color: var(--muted); margin: 0 0 8px; line-height: 1.6; word-break: break-all; }
.ac-probe-box { border-radius: 10px; padding: 10px 12px; background: #fdf1f1; border: 1px solid #f3c9c9; }
.ac-probe-box.is-ok { background: #f1faf5; border-color: #c4e6d3; }
.ac-probe-line { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-bottom: 4px; }
.ac-why-list { margin: 0; padding-left: 18px; font-size: 13px; line-height: 1.9; color: #405550; }
.muted { color: var(--muted); font-size: 12px; }
</style>
