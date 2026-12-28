<template>
  <section class="trial">
    <div class="line">
      <strong>父子表关联 <small>子表 pid → 父表 pid</small></strong>
      <el-button size="small" :disabled="!!busy" @click="refresh">刷新数据</el-button>
    </div>
    <div v-if="error" role="alert" class="bad">{{ error }}</div>
    <div v-if="tables" class="pair">
      <article v-for="t in defs" :key="t.key">
        <header>
          <b>{{ t.title }}</b> <code>lab_ref_{{ t.key }}</code
          ><small>{{ tables[t.key].length }} 行</small>
        </header>
        <table :aria-label="t.title">
          <thead>
            <tr>
              <th v-for="f in t.fields" :key="f">
                {{ f }} <small>{{ role(t.key, f) }}</small>
              </th>
              <th>状态</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in tables[t.key]" :key="row[t.fields[0]]">
              <td v-for="f in t.fields" :key="f" :class="mark(t.key, row, f)">{{ row[f] }}</td>
              <td>
                <small>{{ rowState(t, row) }}</small>
              </td>
            </tr>
            <tr v-if="t.key === target && !result?.case_id" class="candidate" :class="{ success: inserted }">
              <td
                v-for="f in t.fields"
                :key="f"
                :class="{ bad: conflict?.key === f || (f === 'pid' && conflict?.key === 'fk') }"
              >
                {{ candidate[f] ?? '—' }}
              </td>
              <td>{{ inserted ? '已插入 · 已回滚' : result ? '已拒绝' : '待插入' }}</td>
            </tr>
          </tbody>
        </table>
      </article>
    </div>
    <div class="lab-options">
      <button
        v-for="(item, i) in presets"
        :key="i"
        :disabled="!!busy"
        :aria-pressed="chosen === i"
        @click="choose(i)"
      >
        {{ item.label }} <span v-if="checks[i] !== undefined">{{ checks[i] ? '✓' : '×' }}</span>
      </button>
    </div>
    <form @submit.prevent="execute()">
      <label
        >目标表<select v-model="target" :disabled="!!busy" @change="edit">
          <option value="parent">父表</option>
          <option value="child">子表</option>
        </select></label
      >
      <label v-for="f in fields" :key="f"
        >{{ f }} · {{ role(target, f) }}
        <input
          v-model="draft[f]"
          :aria-label="f"
          :disabled="!!busy"
          :inputmode="f === 'name' ? 'text' : 'numeric'"
          :maxlength="f === 'name' ? 64 : 12"
          @input="edit"
        />
      </label>
      <el-button
        native-type="submit"
        type="primary"
        :loading="busy === 'trial'"
        :disabled="!!busy || !tables || !!invalid || !isAdmin"
        >执行插入</el-button
      >
      <el-button :disabled="!!busy" @click="reset">重置实验</el-button>
    </form>
    <p v-if="!isAdmin" class="lab-note">仅管理员可执行试插。</p>
    <div v-if="invalid && !result" class="bad">{{ invalid }}</div>
    <code v-else class="sql">{{ result?.sql || preview }}</code>
    <div v-if="result" class="lab-feedback" :class="{ failed: !passed(result) }" role="status">
      <b>{{ summary(result) }}</b>
      <div v-for="r in counts" :key="r.label">
        {{ r.label }}　执行前 {{ r.a }} 行 → <template v-if="r.b != null">事务内 {{ r.b }} 行 → </template>回滚后
        {{ r.c }} 行
      </div>
      <details>
        <summary>执行明细 · {{ result.conn_scope }} · {{ result.duration_ms }} ms</summary>
        预期码 {{ result.expect_errno }} · 实际码
        {{ result.normalized_from_1216 ? '1216（归一为 1452）' : result.errno }} · SQLSTATE
        {{ result.sqlstate || '—' }}
        <div>{{ result.message }}</div>
      </details>
    </div>
    <p v-else class="hint" :class="{ warn: conflict }">
      {{ invalid ? '请检查输入' : reason(conflict) || '未发现冲突' }}。试插后自动回滚，表中原始记录保留。
    </p>
    <details class="lab-more">
      <summary>业务表约束验证 · 仅手动执行</summary>
      <div class="line business" v-for="b in business" :key="b.id">
        <span
          >{{ b.label }} · 预期 {{ b.code }}
          {{ checks[b.id] === undefined ? '' : checks[b.id] ? '✓ 已通过' : '未通过' }}</span
        >
        <el-button size="small" :loading="busy === b.id" :disabled="!isAdmin || !!busy" @click="execute(b)"
          >执行</el-button
        >
      </div>
    </details>
  </section>
</template>
<script setup>
import { ref, computed, onActivated } from 'vue'
import api, { errorMessage } from '../../api'
import { useUserStore } from '../../stores/user'
import { useLab } from './labBook'

const defs = [
  { key: 'parent', title: '父表', fields: ['pid', 'name'] },
  { key: 'child', title: '子表', fields: ['cid', 'pid'] },
]
const role = (t, f) => (f === 'name' ? '唯一键' : t === 'child' && f === 'pid' ? '外键' : '主键')
const presets = [
  { label: '主键重复', table: 'parent', pid: '1', name: 'dup-pk' },
  { label: '唯一键重复', table: 'parent', pid: '99', name: 'L-001' },
  { label: '外键缺失', table: 'child', cid: '999', pid: '42' },
  { label: '正常插入', table: 'parent', pid: '4', name: 'L-004' },
]
const business = [
  { id: 'biz_pk_dup', label: 'dataset_version 主键重复', code: 1062 },
  { id: 'biz_fk_missing', label: 'sample_record 外键缺失', code: 1452 },
]
const user = useUserStore()
const isAdmin = computed(() => user.userInfo?.role === 'admin' && user.userInfo?.user_id != null)
const { play, log } = useLab('c')
const tables = ref(null),
  result = ref(null),
  busy = ref(''),
  error = ref(''),
  checks = ref({})
const chosen = ref(0),
  draft = ref({}),
  target = ref('parent')
const fields = computed(() => defs.find((t) => t.key === target.value).fields)
function edit() {
  result.value = null
  chosen.value = -1
  error.value = ''
}
function choose(i) {
  edit()
  chosen.value = i
  target.value = presets[i].table
  draft.value = { cid: '3', name: 'L-004', ...presets[i] }
}
choose(0)
function reset() {
  checks.value = {}
  choose(0)
  refresh()
}
async function refresh() {
  if (busy.value) return
  busy.value = 'read'
  error.value = ''
  result.value = null
  try {
    tables.value = (await api.get('/lab/integrity/tables')).data.data
  } catch (e) {
    tables.value = null
    error.value = errorMessage(e, '读取关联表失败')
  } finally {
    busy.value = ''
  }
}
onActivated(refresh)
const invalid = computed(() => {
  for (const f of fields.value) {
    const v = draft.value[f]
    if (f === 'name') {
      if (!v.trim() || Array.from(v).length > 32) return 'name 需要 1 至 32 个字符，不能全为空白'
    } else if (!/^\d+$/.test(v) || Number(v) > 4294967295) return f + ' 需要 0 至 4294967295 的整数'
  }
  return ''
})
const row = computed(() =>
  Object.fromEntries(fields.value.map((f) => [f, f === 'name' ? draft.value[f] : Number(draft.value[f])])),
)
const inserted = computed(() => result.value?.during && result.value.errno === 0)
const candidate = computed(() =>
  inserted.value
    ? result.value.during[target.value].find((r) => r[fields.value[0]] === row.value[fields.value[0]]) || {}
    : draft.value,
)
const preview = computed(
  () =>
    'INSERT INTO lab_ref_' +
    target.value +
    ' (' +
    fields.value.join(', ') +
    ') VALUES (' +
    fields.value
      .map((f) =>
        f === 'name' ? "'" + row.value.name.replaceAll('\\', '\\\\').replaceAll("'", "''") + "'" : row.value[f],
      )
      .join(', ') +
    ');',
)
const conflict = computed(() => {
  if (result.value) return result.value.conflict
  if (!tables.value || invalid.value) return null
  const { parent, child } = tables.value,
    { pid, cid, name } = row.value
  const found = parent.some((r) => r.pid === pid)
  if (target.value === 'parent') {
    if (found) return { key: 'pid', id: pid }
    const hit = parent.find((r) => r.name.localeCompare(name, 'zh-CN', { sensitivity: 'base' }) === 0)
    if (hit) return { key: 'name', id: hit.pid }
  } else {
    if (child.some((r) => r.cid === cid)) return { key: 'cid', id: cid }
    if (!found) return { key: 'fk', id: pid }
  }
  return null
})
function mark(t, r, f) {
  if (result.value?.case_id || invalid.value) return ''
  const c = conflict.value
  if (t === target.value && c?.key === f && r[t === 'parent' ? 'pid' : 'cid'] === c.id) return 'bad'
  if (target.value === 'child' && t === 'parent' && f === 'pid' && r.pid === row.value.pid) return 'success'
  return ''
}
function rowState(t, r) {
  const m = t.fields.map((f) => mark(t.key, r, f))
  return m.includes('bad') ? '冲突' : m.includes('success') ? '关联父行' : '已存在'
}
function reason(c) {
  if (!c) return ''
  if (c.key === 'fk') return '父表中不存在 pid = ' + c.id + '，子表无法引用'
  if (c.key === 'name') return '名称已被父表 pid = ' + c.id + ' 占用'
  return '主键 ' + c.key + ' = ' + c.id + ' 已存在'
}
function passed(d) {
  return d.ok && d.rolled_back && d.unchanged
}
function summary(d) {
  if (!passed(d)) return '验证未通过，请核对执行明细和表数据'
  return (
    (d.errno ? '约束生效 · ' + (d.normalized_from_1216 ? '1216（对应 1452）' : d.errno) + ' · ' + (reason(d.conflict) || d.title) : '插入成功 · 事务内新增 1 行') +
    '。已回滚，原数据不变。'
  )
}
const counts = computed(() => {
  const d = result.value
  if (!d) return []
  if (d.case_id)
    return Object.keys(d.rows_before).map((label) => ({ label, a: d.rows_before[label], c: d.rows_after[label] }))
  const k = d.table
  return [
    { label: k === 'parent' ? '父表' : '子表', a: d.before[k].length, b: d.during[k].length, c: d.after[k].length },
  ]
})
async function execute(b) {
  if (!isAdmin.value || busy.value || (!b && (invalid.value || !tables.value))) return false
  if (b) edit()
  busy.value = b?.id || 'trial'
  result.value = null
  error.value = ''
  try {
    const {
      data: { data: d },
    } = b
      ? await api.post('/lab/integrity/run', { case_id: b.id })
      : await api.post('/lab/integrity/trial', { table: target.value, ...row.value })
    if (d.after) tables.value = d.after
    if (!b && chosen.value >= 0) {
      const expected = ['pid', 'name', 'fk', undefined][chosen.value]
      d.ok = d.ok && d.conflict?.key === expected
    }
    result.value = d
    if (b || chosen.value >= 0) checks.value[b?.id ?? chosen.value] = passed(d)
    const label =
      b?.label || presets[chosen.value]?.label || (target.value === 'parent' ? '父表' : '子表') + '手动插入'
    log(label, summary(d), passed(d), d)
    return passed(d)
  } catch (e) {
    error.value = errorMessage(e, '完整性实验执行失败')
    return false
  } finally {
    busy.value = ''
  }
}
function runDemo() {
  return play(
    presets.slice(0, 3).map((p, i) => [
      p.label,
      () => {
        choose(i)
        return execute()
      },
    ]),
  )
}
defineExpose({ runDemo, pending: busy })
</script>
<style scoped>
.trial {
  font-size: 14px;
  line-height: 1.55;
}
.line,
header,
form {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.line {
  justify-content: space-between;
}
small,
header code {
  font-size: 12px;
  color: var(--muted);
  font-weight: 400;
}
strong small {
  margin-left: 12px;
}
.pair {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
  margin: 10px 0 16px;
}
article {
  border: 1px solid var(--line);
  border-radius: 12px;
  overflow: hidden;
  min-width: 0;
}
header {
  padding: 9px 14px;
  background: #eef7f4;
  color: #105f50;
}
header small {
  margin-left: auto;
}
table {
  width: 100%;
  border-collapse: collapse;
  table-layout: fixed;
  text-align: left;
}
td,
th {
  padding: 6px 14px;
  border-top: 1px solid #e7eeeb;
  overflow-wrap: anywhere;
}
th {
  font-size: 13px;
  background: #f8faf9;
}
td {
  font-variant-numeric: tabular-nums;
}
td:last-child {
  font-size: 12px;
}
.candidate {
  background: #fff7e9;
  color: #92570c;
}
.bad,
.bad small {
  background: #ffebe8;
  color: #aa322a;
  font-weight: 600;
}
.success,
.lab-options span {
  background: #dff5eb;
  color: #086047;
  font-weight: 600;
}
form {
  align-items: flex-end;
  margin: 12px 0;
}
label {
  font-size: 12px;
  color: var(--muted);
  flex: 1;
  min-width: 110px;
}
input,
select {
  width: 100%;
  box-sizing: border-box;
  display: block;
  font-family: inherit;
  font-size: 14px;
  color: #213c36;
  background: white;
  padding: 0 10px;
  border-radius: 7px;
  height: 34px;
  border: 1px solid #c9d9d3;
  margin-top: 4px;
}
input:focus,
select:focus {
  outline: 2px solid #15866b;
}
.sql {
  display: block;
  background: #f3f6f6;
  border-radius: 7px;
  padding: 9px 12px;
  font-size: 13px;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.hint {
  color: #32675b;
  font-size: 13px;
  margin: 10px 0;
}
.warn {
  color: #97500e;
}
.lab-feedback {
  display: block !important;
  overflow-wrap: anywhere;
  margin: 10px 0;
}
summary {
  cursor: pointer;
}
.business {
  padding: 9px;
}
@media (max-width: 760px) {
  .pair {
    grid-template-columns: 1fr;
  }
  td,
  th {
    padding: 6px;
  }
  form label {
    flex-basis: 40%;
  }
}
.trial { container-type: inline-size; }
@container (max-width: 620px) {
  .pair { gap: 10px; }
  td, th { padding: 6px; }
  header { padding: 8px; gap: 6px; }
  th small { display: block; }
  form { gap: 6px; }
  form label { min-width: 78px; }
  form .el-button { padding-inline: 10px; }
  td:last-child { line-height: 1.35; }
}
@container (max-width: 425px) {
  .pair { grid-template-columns: 1fr; }
}
</style>
