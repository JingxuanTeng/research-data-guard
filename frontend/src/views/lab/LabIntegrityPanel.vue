<template>
  <div class="panel">
    <el-alert v-if="errorMsg" type="error" :title="errorMsg" show-icon :closable="false" class="mb" />
    <p class="li-intro">
      每个用例都在<strong>显式事务</strong>中执行一条故意违反约束的语句，捕获 MySQL 原生错误码后立即 <span class="mono">ROLLBACK</span>；
      对比执行前后行数（<span class="mono">rows_before == rows_after</span>）证明<strong>约束拦截 + 零副作用</strong>。
    </p>

    <el-row :gutter="14">
      <el-col :xs="24" :lg="10">
        <div class="li-case-list">
          <div v-for="c in CASES" :key="c.id" class="li-case-item">
            <div class="li-case-meta">
              <strong>{{ c.label }}</strong>
              <span class="muted">{{ c.desc }}</span>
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
          <el-empty v-if="!result" description="选择左侧任一完整性用例" :image-size="56" />
          <template v-else>
            <div class="li-err-box" :class="result.ok ? 'is-ok' : 'is-bad'">
              <div class="li-err-line">
                <el-tag :type="result.ok ? 'success' : 'danger'" effect="dark">
                  {{ result.ok ? '预期报错 ✓' : '未按预期' }}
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
              <el-table-column prop="before" label="rows_before" width="110" align="right" />
              <el-table-column prop="after" label="rows_after" width="110" align="right" />
              <el-table-column label="行数未变" width="92" align="center">
                <template #default="{ row }">
                  <el-tag v-if="row.before === row.after" type="success" size="small" effect="plain">✓</el-tag>
                  <el-tag v-else type="danger" size="small">变更</el-tag>
                </template>
              </el-table-column>
            </el-table>

            <div class="kv-line">
              <el-tag :type="result.unchanged ? 'success' : 'danger'">unchanged：{{ result.unchanged }}</el-tag>
              <el-tag effect="plain">rolled_back：{{ result.rolled_back }}</el-tag>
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
  } catch (e) {
    errorMsg.value = errorMessage(e, '完整性演示执行失败')
  } finally {
    running.value = ''
  }
}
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
