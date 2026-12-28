<template>
  <div class="panel">
    <el-alert v-if="errorMsg" type="error" :title="errorMsg" show-icon :closable="false" class="mb" />
    <p class="lab-note">选择一个用例执行，系统会立即回滚。自动演示仅运行前三个实验表用例，后两个业务表用例需手动选择。</p>
    <div v-if="result" role="status" class="lab-feedback" :class="{failed:!passed(result)}">
      {{ result.title }} · {{ describe(result) }}
    </div>
    <el-row :gutter="14">
      <el-col :xs="24" :lg="10">
        <div class="li-case-list">
          <div v-for="c in CASES" :key="c.id" class="li-case-item" :class="{chosen:result?.case_id===c.id}">
            <div class="li-case-meta">
              <strong>{{ c.label.split("（")[0] }}</strong> <span class="case-log" v-if="checks[c.id]">{{ passed(checks[c.id]) ? "已通过" : "未通过" }} · 实际 {{ checks[c.id].errno }}</span>
              <span class="muted">{{ c.label.split("（")[1].slice(0,-1) }} · 预期 {{ c.desc.split("MySQL ")[1] }}</span>
            </div>
            <el-tooltip :content="isAdmin ? c.sql : '需管理员'" :disabled="isAdmin">
              <span>
                <el-button
                  size="small"
                  :type="result && result.case_id === c.id ? 'primary' : 'default'"
                  :disabled="!isAdmin || !!running"
                  :loading="running === c.id"
                  @click="runCase(c.id)"
                >执行</el-button>
              </span>
            </el-tooltip>
          </div>
        </div>
      </el-col>

      <el-col :xs="24" :lg="14">
        <el-card shadow="never" class="li-result-card">
          <template #header><span class="card-title">执行结果（事务内执行 → 立即 ROLLBACK）</span></template>
          <el-empty v-if="!result" description="选择一个用例查看行数和回滚结果" :image-size="56" />
          <template v-else>
            <div class="li-err-box" :class="result.ok ? 'is-ok' : 'is-bad'">
              <div class="li-err-line">
                <el-tag :type="result.ok ? 'success' : 'danger'" effect="dark">
                  {{ result.ok ? '符合预期' : '未按预期' }}
                </el-tag>
                <span class="li-errno">errno <strong>{{ result.errno }}</strong></span>
                <span class="muted">期望 {{ result.expect_errno }} · sqlstate {{ result.sqlstate || '—' }}</span>
                <el-tag effect="plain">{{ result.duration_ms }} ms</el-tag>
              </div>
              <div class="li-err-msg mono">{{ result.message }}</div>
            </div>

            <div class="li-sql-line mono"><span class="muted">SQL：</span>{{ result.sql }}</div>

            <el-table :data="rowsRows" size="small" border class="mb">
              <el-table-column prop="table" label="表" min-width="160" />
              <el-table-column prop="before" label="执行前" width="110" align="right" />
              <el-table-column prop="after" label="回滚后" width="110" align="right" />
              <el-table-column label="行数未变" width="92" align="center">
                <template #default="{ row }">
                  <el-tag v-if="row.before === row.after" type="success" size="small" effect="plain">✓</el-tag>
                  <el-tag v-else type="danger" size="small">变更</el-tag>
                </template>
              </el-table-column>
            </el-table>

            <div class="kv-line">
              <el-tag :type="result.unchanged ? 'success' : 'danger'">{{ result.unchanged ? '行数未变' : '行数变化' }}</el-tag>
              <el-tag effect="plain">{{ result.rolled_back ? '已回滚' : '未回滚' }}</el-tag>
              <el-tag effect="plain">连接：{{ result.conn_scope }}</el-tag>
            </div>
          </template>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import api, { errorMessage } from '../../api'
import { useUserStore } from '../../stores/user'
import { useLab } from './labBook'

const CASES = [
  {
    id: 'pk_dup',
    label: '主键重复插入（lab_ref_parent）',
    desc: '显式 PRIMARY KEY 冲突 → MySQL 1062',
    sql: "INSERT INTO lab_ref_parent (pid, name) VALUES (1, '重复主键')",
  },
  {
    id: 'uk_dup',
    label: '唯一键重复插入（lab_ref_parent）',
    desc: 'UNIQUE uk_lab_ref_name 冲突 → MySQL 1062',
    sql: "INSERT INTO lab_ref_parent (pid, name) VALUES (99, 'L-001')",
  },
  {
    id: 'fk_missing',
    label: '外键引用缺失（lab_ref_child）',
    desc: 'fk_lab_child_parent 无父行 → MySQL 1452',
    sql: 'INSERT INTO lab_ref_child (cid, pid) VALUES (99, 999)',
  },
  {
    id: 'biz_pk_dup',
    label: '业务表主键重复（dataset_version）',
    desc: '现有业务表 PRIMARY KEY 冲突 → MySQL 1062',
    sql: 'INSERT INTO dataset_version (version_id, dataset_id, version_no, status) VALUES (1, 1, …)',
  },
  {
    id: 'biz_fk_missing',
    label: '业务表外键缺失（sample_record）',
    desc: '现有业务表外键 fk_sample_ver → MySQL 1452',
    sql: 'INSERT INTO sample_record (…, version_id=999999) → 1452',
  },
]

const account = useUserStore()
const isAdmin = computed(() => account.userInfo?.role === 'admin' && account.userInfo?.user_id != null)

const running = ref('')
const result = ref(null)
const errorMsg = ref('')

const rowsRows = computed(() => {
  const r = result.value
  if (!r) return []
  const before = r.rows_before || {}
  const after = r.rows_after || {}
  return Object.keys(before).map((table) => ({ table, before: before[table], after: after[table] }))
})

/** POST /lab/integrity/run（admin）：事务内触发约束冲突并回滚 */
async function runCase(caseId) {
  if (!isAdmin.value || running.value) return
  running.value = caseId
  errorMsg.value = ''
  try {
    const { data } = await api.post('/lab/integrity/run', { case_id: caseId })
    result.value = data.data
    checks.value[caseId] = data.data
    log(data.data.title, describe(data.data), passed(data.data), data.data)
    return passed(data.data)
  } catch (e) {
    errorMsg.value = errorMessage(e, '完整性演示执行失败')
  } finally {
    running.value = ''
  }
}
const { log, play } = useLab('c')
const checks = ref({})
function passed(d) { return d.ok && d.unchanged && d.rolled_back }
function describe(d) {
  return `预期错误码 ${d.expect_errno}，实际 ${d.errno}${d.normalized_from_1216 ? '（由 1216 归一化）' : ''}。` +
    (passed(d) ? '约束生效，已回滚，行数不变。' : '验证未通过，请查看执行明细。')
}
defineExpose({runDemo: () => play(CASES.slice(0,3).map(c=>[c.label.split('（')[0],()=>runCase(c.id)])), pending:running})
</script>

<style scoped>
.mb { margin-bottom: 12px; }
.mono { font-family: ui-monospace, SFMono-Regular, Consolas, 'Courier New', monospace; }
.li-intro { font-size: 13px; color: var(--muted); margin: 0 0 12px; }
.li-case-list { display: flex; flex-direction: column; gap: 8px; }
.li-case-item {
  display: flex; justify-content: space-between; align-items: center; gap: 10px;
  padding: 10px 12px; border: 1px solid var(--line); border-radius: 10px; background: #fafcfb;
}
.li-case-meta { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.li-case-item.chosen{border-color:#79bba7;background:#f1faf6}
.case-log,.is-ok .li-errno strong,.is-ok .li-err-msg{color:var(--green);font-size:13px}
.li-case-list{margin-bottom:16px}
.li-case-meta strong { font-size: 13px; }
.li-result-card { margin-bottom: 14px; }
.card-title { font-weight: 600; font-size: 14px; }
.li-err-box {
  border-radius: 10px; padding: 12px 14px; margin-bottom: 10px;
  background: #fdf1f1; border: 1px solid #f3c9c9;
}
.li-err-box.is-ok { background: #f1faf5; border-color: #c4e6d3; }
.li-err-line { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-bottom: 6px; }
.li-errno { font-size: 14px; }
.li-errno strong { font-size: 18px; color: #b83b3b; }
.li-err-msg { font-size: 12px; color: #7a2f2f; word-break: break-all; white-space: pre-wrap; }
.li-sql-line {
  font-size: 12px; background: #f6f8f7; border: 1px solid var(--line);
  border-radius: 6px; padding: 8px 10px; margin-bottom: 10px; word-break: break-all;
}
.kv-line { display: flex; flex-wrap: wrap; gap: 6px; }
.muted { color: var(--muted); font-size: 12px; }
</style>
