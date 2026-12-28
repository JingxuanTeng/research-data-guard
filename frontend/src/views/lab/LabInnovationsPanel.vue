<template>
  <div class="panel">
    <el-alert v-if="errorMsg" type="error" :title="errorMsg" show-icon :closable="false" class="mb" />

    <div class="lab-options">
      <el-button plain type="primary" :loading="checking" @click="verify">检查只读权限与口令统计</el-button>
      <span class="muted">只读取统计信息，不会修改账号</span>
    </div>
    <div v-if="verdict" role="status" class="lab-feedback" :class="{failed:!verdict.ok}">{{ verdict.text }}</div>
    <el-row :gutter="14">
      <!-- 左：AI 创新点 -->
      <el-col :xs="24" :lg="12">
        <el-card shadow="never" class="in-card">
          <template #header>
            <div class="in-card-head">
              <span class="card-title">创新点 ① · AI 智能分析（Text-to-SQL + 规则化兜底）</span>
              <el-button size="small" type="primary" @click="router.push('/ai')">
                <Glyph name="ai" :size="14" />&nbsp;打开 AI 助手
              </el-button>
            </div>
          </template>
          <template v-if="data">
            <div class="kv-line">
              <el-tag type="success" effect="plain">模式 {{ data.ai.mode }}</el-tag>
              <el-tag effect="plain">模型 {{ data.ai.model }}</el-tag>
              <el-tag :type="data.ai.api_key_configured ? 'success' : 'warning'" effect="plain">
                API Key：{{ data.ai.api_key_configured ? '已配置' : '未配置（走本地规则兜底）' }}
              </el-tag>
              <el-tag v-if="data.ai.fallback_enabled" type="info" effect="plain">fallback 已启用</el-tag>
            </div>
            <p class="lab-note">选择示例带入 AI 助手，确认问题后再发送。</p>
            <button class="smart-question" v-for="ex in data.ai.examples" :key="ex" @click="router.push({path:'/ai',query:{example:ex}})">{{ ex }} <Glyph name="arrow" :size="14"/></button>
            <details class="lab-more"><summary>模型配置、只读范围与接口</summary>
            <p class="in-note">{{ data.ai.note }}</p>
            <el-descriptions :column="1" border size="small" class="mb">
              <el-descriptions-item label="只读账号">{{ data.ai.readonly_account }}（{{ data.ai.readonly_object_count }} 项表 / 视图白名单）</el-descriptions-item>
              <el-descriptions-item label="白名单排除">不含 {{ (data.ai.readonly_excludes || []).join('、') }} → AI 永远读不到口令哈希</el-descriptions-item>
              <el-descriptions-item label="入口路由">{{ data.ai.entry_route }}（本页可直接跳转）</el-descriptions-item>
              <el-descriptions-item label="后端接口">
                <span class="mono">{{ data.ai.endpoints.text_to_sql }}</span> · <span class="mono">{{ data.ai.endpoints.report }}</span>
              </el-descriptions-item>
            </el-descriptions>
            </details>
          </template>
          <el-empty v-else description="创新点数据加载中…" :image-size="56" />
        </el-card>
      </el-col>

      <!-- 右：bcrypt 口令安全 -->
      <el-col :xs="24" :lg="12">
        <el-card shadow="never" class="in-card">
          <template #header><span class="card-title">创新点 ② · bcrypt 口令哈希（不可逆 · 逐行随机盐）</span></template>
          <template v-if="data">
            <div class="kv-line">
              <el-tag type="success" effect="dark">bcrypt 哈希 {{ data.password.bcrypt_count }} / {{ data.password.user_total }}</el-tag>
              <el-tag v-if="data.password.all_bcrypt" type="success" effect="plain">全部账号均为 bcrypt ✓</el-tag>
              <el-tag v-else type="danger" effect="plain">存在非 bcrypt 口令</el-tag>
              <el-tag effect="plain">长度 {{ data.password.min_len }}~{{ data.password.max_len }}</el-tag>
            </div>
            <p class="lab-note">每个账号使用独立随机盐。这里仅显示统计和格式示例，不展示真实口令或哈希。</p>
            <details class="lab-more"><summary>查看格式与口令管理接口</summary>
            <el-descriptions :column="2" border size="small" class="mb">
              <el-descriptions-item label="算法">{{ data.password.algorithm }}</el-descriptions-item>
              <el-descriptions-item label="前缀">{{ data.password.prefix }}</el-descriptions-item>
              <el-descriptions-item label="cost">{{ data.password.cost }}</el-descriptions-item>
              <el-descriptions-item label="哈希长度">{{ data.password.hash_length }}</el-descriptions-item>
              <el-descriptions-item label="盐" :span="2">{{ data.password.salt }}</el-descriptions-item>
              <el-descriptions-item label="占位示意（非真实哈希）" :span="2">
                <span class="mono">{{ data.password.sample_pattern }}</span>
              </el-descriptions-item>
              <el-descriptions-item label="可逆性" :span="2">不可逆（{{ data.password.irreversible ? 'irreversible' : '—' }}）；接口只返回数量与长度，<strong>绝不返回任何 60 位哈希</strong></el-descriptions-item>
            </el-descriptions>
            <div class="sub-title">口令管理接口</div>
            <ul class="in-examples">
              <li><span class="mono">{{ data.change_password.path }}</span> — 仅改本人（需原口令校验）</li>
              <li><span class="mono">{{ data.reset_password.path }}</span> — 仅 admin 可重置他人</li>
            </ul>
            <p class="in-note">{{ data.jwt_note }}</p></details>
          </template>
          <el-empty v-else description="创新点数据加载中…" :image-size="56" />
        </el-card>
      </el-col>
    </el-row>

    <details class="lab-more"><summary>账号管理 · 修改与重置口令</summary>
    <el-row :gutter="14">
      <!-- 修改我的密码 -->
      <el-col :xs="24" :lg="12">
        <el-card shadow="never" class="in-card">
          <template #header><span class="card-title">修改我的密码（所有登录用户 · 仅本人）</span></template>
          <el-form label-width="98px" @submit.prevent>
            <el-form-item label="原密码">
              <el-input v-model="oldPwd" type="password" show-password autocomplete="current-password" placeholder="当前登录口令" />
            </el-form-item>
            <el-form-item label="新密码">
              <el-input v-model="newPwd" type="password" show-password autocomplete="new-password" placeholder="至少 8 位，且同时包含字母与数字" />
            </el-form-item>
            <el-form-item>
              <el-button type="primary" :loading="changing" :disabled="changing" @click="changeMyPassword">
                提交修改
              </el-button>
              <span class="muted in-hint">提交成功后输入框自动清空；审计仅记录「用户自助修改密码」，不含任何口令明文</span>
            </el-form-item>
          </el-form>
        </el-card>
      </el-col>

      <!-- 重置他人密码（admin） -->
      <el-col :xs="24" :lg="12">
        <el-card shadow="never" class="in-card">
          <template #header><span class="card-title">重置他人密码（仅管理员）</span></template>
          <el-form label-width="98px" @submit.prevent>
            <el-form-item label="目标用户">
              <el-select v-model="resetUserId" placeholder="选择要重置口令的用户" clearable :disabled="!isAdmin || resetting" class="in-select">
                <el-option v-for="u in users" :key="u.user_id" :label="`${u.username}（${u.display_name || u.role}）`" :value="u.user_id" />
              </el-select>
            </el-form-item>
            <el-form-item label="新密码">
              <el-input v-model="resetPwd" type="password" show-password autocomplete="new-password" placeholder="至少 8 位，且同时包含字母与数字" :disabled="!isAdmin || resetting" />
            </el-form-item>
            <el-form-item>
              <el-tooltip :content="isAdmin ? '二次确认后调用 POST /auth/users/{id}/reset-password' : '需管理员'" :disabled="isAdmin">
                <span>
                  <el-button type="danger" plain :loading="resetting" :disabled="!isAdmin || resetting" @click="resetOtherPassword">
                    重置所选用户口令
                  </el-button>
                </span>
              </el-tooltip>
              <span class="muted in-hint">审计 action=reset_password（detail 仅目标用户名与操作人，不含口令）</span>
            </el-form-item>
          </el-form>
          <el-alert v-if="!isAdmin" type="info" show-icon :closable="false" title="当前账号不是管理员，仅可使用左侧「修改我的密码」。" />
        </el-card>
      </el-col>
    </el-row>
    </details>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import api, { errorMessage } from '../../api'
import { ElMessage, ElMessageBox } from '../../plugins/services'
import { useUserStore } from '../../stores/user'
import Glyph from '../../components/Glyph.vue'
import { useLab } from './labBook'

const router = useRouter()
const account = useUserStore()
const isAdmin = computed(() => account.userInfo?.role === 'admin' && account.userInfo?.user_id != null)

const data = ref(null)
const users = ref([])
const errorMsg = ref('')
const oldPwd = ref('')
const newPwd = ref('')
const changing = ref(false)
const resetUserId = ref(null)
const resetPwd = ref('')
const resetting = ref(false)

/** GET /lab/innovations（+ admin 时 GET /auth/users 供下拉选择） */
async function loadAll() {
  errorMsg.value = ''
  try {
    const { data: res } = await api.get('/lab/innovations')
    data.value = res.data
  } catch (e) {
    errorMsg.value = errorMessage(e, '加载创新点数据失败')
  }
  if (isAdmin.value) {
    try {
      const { data: usersRes } = await api.get('/auth/users')
      users.value = usersRes.data || []
    } catch {
      users.value = []
    }
  }
}

/** POST /auth/change-password：仅改本人（原密码校验 + 强度校验 + bcrypt 重哈希） */
async function changeMyPassword() {
  if (!oldPwd.value || !newPwd.value) {
    ElMessage.warning('请输入原密码与新密码')
    return
  }
  changing.value = true
  errorMsg.value = ''
  try {
    await api.post('/auth/change-password', { old_password: oldPwd.value, new_password: newPwd.value })
    oldPwd.value = ''
    newPwd.value = ''
    ElMessage.success('口令已修改（bcrypt 重哈希）；下次登录请使用新口令')
  } catch (e) {
    errorMsg.value = errorMessage(e, '修改口令失败')
    ElMessage.error(errorMsg.value)
  } finally {
    changing.value = false
  }
}

/** POST /auth/users/{id}/reset-password（admin）：重置他人密码（二次确认） */
async function resetOtherPassword() {
  if (!isAdmin.value || resetting.value) return
  if (!resetUserId.value) {
    ElMessage.warning('请选择要重置口令的用户')
    return
  }
  if (!resetPwd.value) {
    ElMessage.warning('请输入新口令')
    return
  }
  try {
    await ElMessageBox.confirm(
      `将把用户 #${resetUserId.value} 的登录口令重置为新输入值（不展示、不记录原口令）。确认继续？`,
      '重置他人密码',
      { type: 'warning', confirmButtonText: '确认重置', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  resetting.value = true
  errorMsg.value = ''
  try {
    await api.post(`/auth/users/${resetUserId.value}/reset-password`, { new_password: resetPwd.value })
    resetPwd.value = ''
    resetUserId.value = null
    ElMessage.success('口令已重置（审计 action=reset_password，不含口令明文）')
  } catch (e) {
    errorMsg.value = errorMessage(e, '重置他人密码失败')
    ElMessage.error(errorMsg.value)
  } finally {
    resetting.value = false
  }
}

const { log,play } = useLab('h')
const checking = ref(false)
const verdict = ref(null)
async function verify() {
  checking.value=true
  errorMsg.value=''
  verdict.value=null
  try {
    const [stats,acl]=await Promise.all([api.get('/lab/innovations'),api.get('/lab/acl/ai-readonly-check')])
    data.value=stats.data.data
    const pw=data.value.password
    const check=acl.data.data
    const ok=check.denied && pw.all_bcrypt && pw.user_total>0
    const text=`${check.denied?'AI 只读账号访问用户表被拒绝（1142）':'未确认 AI 访问限制'}，${pw.bcrypt_count} / ${pw.user_total} 个账号使用 bcrypt。`
    verdict.value={ok,text}
    log('账号保护检查',text,ok,check)
    return ok
  } catch(e) {errorMsg.value=errorMessage(e,'检查失败')}
  finally {checking.value=false}
}
defineExpose({runDemo:()=>play([['检查访问范围和口令统计',verify]]),pending:computed(()=>checking.value || changing.value || resetting.value)})
onMounted(loadAll)
</script>

<style scoped>
.smart-question{display:flex;align-items:center;justify-content:space-between;width:100%;padding:10px 12px;gap:10px;color:var(--green);border:1px solid var(--line);border-radius:8px;text-align:left;margin-top:8px;font-size:13px}
.smart-question:hover{background:#ecf8f2}

.mb { margin-bottom: 12px; }
.mono { font-family: ui-monospace, SFMono-Regular, Consolas, 'Courier New', monospace; }
.in-card { margin-bottom: 14px; }
.in-card-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap; }
.card-title { font-weight: 600; font-size: 14px; }
.kv-line { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 8px; }
.in-note { font-size: 12px; color: var(--muted); line-height: 1.7; margin: 6px 0 8px; }
.sub-title { font-size: 13px; font-weight: 600; color: #405550; margin: 8px 0 4px; }
.in-examples { margin: 0 0 8px; padding-left: 18px; font-size: 13px; line-height: 1.9; color: #405550; }
.in-select { width: 260px; max-width: 100%; }
.in-hint { margin-left: 10px; line-height: 1.6; }
.muted { color: var(--muted); font-size: 12px; }
</style>
