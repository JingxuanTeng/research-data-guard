<template>
  <div class="panel">
    <el-alert v-if="errorMsg" type="error" :title="errorMsg" show-icon :closable="false" class="mb" />

    <ol class="view-steps">
      <li
        v-for="(item, i) in ['查询视图', '修改描述', '验证同步']"
        :key="item"
        :class="{ active: step === i, done: step > i || verified }"
      >
        <span
          ><Glyph v-if="step > i || verified" name="check" :size="15" /><template v-else>{{
            i + 1
          }}</template></span
        >{{ item }}
      </li>
    </ol>
    <template v-if="step === 0">
      <div class="query-line">
        <h3>选择一条实验记录</h3>
        <button :disabled="!!busy" @click="demoQuery()"><Glyph name="refresh" :size="15" />查询视图</button>
      </div>
      <div class="view-rows" v-loading="busy === 'query'">
        <div class="view-grid view-cols"><span>编号</span><span>数据集</span><span>当前描述</span></div>
        <label
          v-for="r in queryResult?.rows"
          :key="r.id"
          class="view-grid view-row"
          :class="{ chosen: rowId === r.id }"
        >
          <span
            ><input
              type="radio"
              v-model="rowId"
              :value="r.id"
              name="lab-record"
              :aria-label="r.dataset_code + r.name"
              :disabled="!!busy"
            />
            {{ r.dataset_code }}</span
          >
          <span>{{ r.name }}</span
          ><span>{{ r.description }}</span>
        </label>
        <p v-if="!queryResult?.rows.length" class="no-rows">
          {{ busy ? '正在读取实验记录…' : '暂无记录，请检查环境后重新查询。' }}
        </p>
      </div>
      <details v-if="queryResult" class="query-sql">
        <summary>查询 SQL · {{ queryResult.row_count }} 行 · {{ queryResult.duration_ms }} ms</summary>
        <pre class="mono sql-box">{{ queryResult.sql }}</pre>
        <el-table :data="queryResult.rows" size="small">
          <el-table-column
            v-for="col in queryResult.columns"
            :key="col"
            :prop="col"
            :label="col"
            min-width="110"
            show-overflow-tooltip
          />
        </el-table>
      </details>
      <div class="view-actions">
        <span>{{ isAdmin ? '可在实验表中修改，支持复原' : '当前账号可查询，修改需要管理员权限' }}</span>
        <el-button type="primary" plain :disabled="!isAdmin || !selected || !!busy" @click="edit"
          >下一步 · 修改描述 <Glyph name="arrow" :size="16"
        /></el-button>
      </div>
    </template>
    <template v-else-if="step === 1">
      <h3>{{ selected?.dataset_code }}　{{ selected?.name }}</h3>
      <div class="before"><small>当前描述</small>{{ selected?.description }}</div>
      <label for="view-description">新描述</label>
      <el-input
        id="view-description"
        v-model="desc"
        type="textarea"
        :rows="3"
        maxlength="200"
        show-word-limit
        :disabled="!!busy"
      />
      <p class="lab-note">执行更新会写入实验表。只想看看变化，可用上方「一键演示」试写并自动回滚。</p>
      <div class="view-actions">
        <el-button :disabled="!!busy" @click="step = 0">上一步</el-button>
        <el-button
          type="primary"
          :loading="busy === 'update'"
          :disabled="!!busy || !isAdmin || !desc.trim() || desc.trim() === selected?.description"
          @click="demoUpdate(false)"
          >执行更新并验证</el-button
        >
      </div>
    </template>
    <template v-else-if="updateResult">
      <div class="lab-feedback" role="status" :class="{ failed: !verified }">{{ conclusion }}</div>
      <h3>记录 {{ updateResult.view_row?.dataset_code }} · 描述对比</h3>
      <div class="change-grid">
        <div class="before"><small>修改前</small>{{ updateResult.old_description }}</div>
        <Glyph name="arrow" />
        <div class="before after">
          <small>{{ updateResult.rolled_back ? '事务内的视图' : '更新后的视图' }}</small
          >{{ updateResult.view_row?.description }} <small>对应基表</small>{{ updateResult.base_row?.description }}
        </div>
      </div>
      <details class="query-sql">
        <summary>更新 SQL · 影响 {{ updateResult.affected_rows }} 行 · {{ updateResult.duration_ms }} ms</summary>
        <pre class="mono sql-box">{{ updateResult.sql }}</pre>
      </details>
      <div class="view-actions">
        <el-button :disabled="!!busy" @click="demoQuery()">返回查询</el-button>
        <el-button v-if="!updateResult.rolled_back" :loading="busy === 'reset'" @click="demoReset"
          >复原本条记录</el-button
        >
        <el-button v-else plain type="primary" @click="edit">手动修改</el-button>
      </div>
    </template>
    <p v-if="resetResult" class="lab-feedback" :class="{ failed: !resetResult.synced }">
      已复原 ID {{ resetResult.reset_ids.join(', ') }} ·
      {{ resetResult.synced ? '视图与基表一致' : '视图与基表不一致' }} · {{ resetResult.duration_ms }} ms
    </p>

    <details class="lab-more" :open="!!errorMsg">
      <summary>视图管理 · 创建、重建与复原</summary>
      <p class="lab-note">
        已有视图可直接查询。重建会替换 v_lab_dataset_basic 的定义，复原会把选中记录的名称和描述恢复为种子值。
      </p>
      <div class="manage">
        <el-button :disabled="!isAdmin || !!busy" :loading="busy === 'ensure'" @click="ensureView"
          >创建 / 重建视图</el-button
        >
        <el-button :disabled="!isAdmin || !selected || !!busy" :loading="busy === 'reset'" @click="demoReset"
          >复原记录 {{ selected?.dataset_code }}</el-button
        >
      </div>
    </details>
    <details class="lab-more">
      <summary>视图清单与定义（{{ views.length }}）</summary>
      <div class="sec-head">
        <h3>视图清单（{{ views.length }} 个）</h3>
        <el-button size="small" :loading="loading" @click="loadViews">
          <Glyph name="refresh" :size="13" />&nbsp;刷新
        </el-button>
      </div>
      <el-table :data="views" v-loading="loading" stripe size="small">
        <el-table-column prop="name" label="视图名" min-width="190" />
        <el-table-column prop="row_count" label="行数" width="82" align="right" />
        <el-table-column label="来源 / 更新性" min-width="230">
          <template #default="{ row }">
            <el-tag v-if="row.is_lab_view" type="success" size="small">本轮新增 · 可更新</el-tag>
            <el-tag v-else-if="row.updatable" type="warning" size="small">可更新视图</el-tag>
            <el-tag v-else type="info" size="small">只读视图</el-tag>
            <span class="muted src-script">{{ row.source_script }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="summary" label="说明" min-width="260" show-overflow-tooltip />
        <el-table-column label="操作" width="96" fixed="right">
          <template #default="{ row }">
            <el-button
              size="small"
              link
              type="primary"
              :loading="defLoading === row.name"
              @click="loadDefinition(row.name)"
            >
              定义
            </el-button>
          </template>
        </el-table-column>
      </el-table>

      <el-collapse v-if="definition" v-model="defOpen" class="mt">
        <el-collapse-item :title="`SHOW CREATE VIEW ${definition.view}`" name="def">
          <div v-if="definition.error" class="err-text">{{ definition.error }}</div>
          <pre v-else class="mono ddl-box">{{ definition.ddl }}</pre>
        </el-collapse-item>
      </el-collapse>
    </details>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import api, { errorMessage } from '../../api'
import { ElMessage } from '../../plugins/services'
import { useUserStore } from '../../stores/user'
import Glyph from '../../components/Glyph.vue'
import { useLab } from './labBook'

const account = useUserStore()
const isAdmin = computed(() => account.userInfo?.role === 'admin' && account.userInfo?.user_id != null)

const views = ref([])
const loading = ref(false)
const busy = ref('')
const updateResult = ref(null)
const resetResult = ref(null)
const queryResult = ref(null)
const desc = ref('')
const step = ref(0)
const rowId = ref(1)
const selected = computed(() => queryResult.value?.rows.find((r) => r.id === rowId.value))
const verified = computed(() => {
  const d = updateResult.value
  return (
    step.value === 2 &&
    !!d?.changed &&
    d.synced &&
    d.view_row?.description === d.description &&
    (!d.rolled_back || d.restored)
  )
})
const conclusion = computed(() => {
  const d = updateResult.value
  if (!d) return ''
  if (!verified.value) return '未通过验证，请核对描述是否变化、两行是否同步以及回滚结果。'
  return d.rolled_back
    ? '验证通过，视图与基表同步变化。演示已回滚，原记录保持不变。'
    : '更新成功，视图与基表的描述已同步变化。'
})
function edit() {
  if (!selected.value) return
  desc.value = selected.value.description || ''
  resetResult.value = null
  step.value = 1
}
const { log, play } = useLab('a')
function runDemo() {
  const custom = step.value === 1 && desc.value.trim() !== selected.value?.description ? desc.value.trim() : ''
  return play([
    ['读取视图', () => demoQuery()],
    ['试写并比对两行', () => demoUpdate(true, custom)],
  ])
}
defineExpose({ runDemo, pending: computed(() => !!busy.value || loading.value) })
const errorMsg = ref('')
const definition = ref(null)
const defLoading = ref('')
const defOpen = ref(['def'])

/** GET /lab/views：14 个视图的行数 / 可更新性 / 来源脚本 */
async function loadViews() {
  loading.value = true
  errorMsg.value = ''
  try {
    const { data } = await api.get('/lab/views')
    views.value = data.data.items || []
  } catch (e) {
    errorMsg.value = errorMessage(e, '加载视图清单失败')
  } finally {
    loading.value = false
  }
}

/** POST /lab/views/ensure（admin）：CREATE OR REPLACE VIEW v_lab_dataset_basic */
async function ensureView() {
  busy.value = 'ensure'
  errorMsg.value = ''
  try {
    const { data } = await api.post('/lab/views/ensure')
    ElMessage.success(`视图已创建 / 重建：${data.data.view}（${data.data.duration_ms} ms）`)
    log('创建 / 重建视图', data.data.view, null, { ...data.data, sql: data.data.ddl })
    await loadViews()
    await demoQuery()
  } catch (e) {
    errorMsg.value = errorMessage(e, '创建视图失败')
  } finally {
    busy.value = ''
  }
}

/** POST /lab/views/demo/query：SELECT * FROM v_lab_dataset_basic */
async function demoQuery(record = true) {
  busy.value = 'query'
  errorMsg.value = ''
  try {
    const { data } = await api.post('/lab/views/demo/query')
    queryResult.value = data.data
    if (!selected.value) rowId.value = data.data.rows[0]?.id
    step.value = 0
    updateResult.value = null
    if (record) log('查询视图', `返回 ${data.data.row_count} 行`, null, data.data)
    if (!selected.value) errorMsg.value = '视图中没有可用记录。'
    return !!selected.value
  } catch (e) {
    errorMsg.value = errorMessage(e, '查询视图失败')
  } finally {
    busy.value = ''
  }
}

/** POST /lab/views/demo/update（admin）：通过视图更新所选行的描述 */
async function demoUpdate(preview, custom = '') {
  if (!isAdmin.value || !selected.value) return
  const sample = custom || '视图同步演示 · ' + selected.value.dataset_code
  const text = preview ? (selected.value.description === sample ? sample + ' 2' : sample) : desc.value.trim()
  if (!text) {
    ElMessage.warning('请先输入新的 description')
    return
  }
  busy.value = 'update'
  errorMsg.value = ''
  try {
    const { data } = await api.post(preview ? '/lab/views/demo/preview' : '/lab/views/demo/update', {
      id: rowId.value,
      description: text,
    })
    updateResult.value = data.data
    resetResult.value = null
    step.value = 2
    log(
      preview ? '视图试写并回滚' : '更新视图',
      `ID ${rowId.value} · ${conclusion.value}`,
      verified.value,
      data.data,
    )
    if (!preview) await loadViews()
    return verified.value
  } catch (e) {
    errorMsg.value = errorMessage(e, '更新视图失败')
  } finally {
    busy.value = ''
  }
}

/** POST /lab/views/demo/reset（admin）：把选中行复原为种子文本 */
async function demoReset() {
  if (busy.value || !isAdmin.value || !selected.value) return
  busy.value = 'reset'
  errorMsg.value = ''
  try {
    const { data } = await api.post('/lab/views/demo/reset', { id: rowId.value })
    resetResult.value = data.data
    step.value = 0
    updateResult.value = null
    log('复原记录', `ID ${rowId.value} · ${data.data.synced ? '视图与基表一致' : '未同步'}`, null, data.data)
    await demoQuery(false)
    await loadViews()
  } catch (e) {
    errorMsg.value = errorMessage(e, '复原视图数据失败')
  } finally {
    busy.value = ''
  }
}

/** GET /lab/views/{name}/definition：SHOW CREATE VIEW（高权连接；未配置 → 503 文案） */
async function loadDefinition(name) {
  defLoading.value = name
  try {
    const { data } = await api.get(`/lab/views/${encodeURIComponent(name)}/definition`)
    definition.value = { view: name, ddl: data.data.ddl || '', error: '' }
  } catch (e) {
    definition.value = { view: name, ddl: '', error: errorMessage(e, '读取视图定义失败') }
  } finally {
    defLoading.value = ''
    defOpen.value = ['def']
  }
}

onMounted(async () => {
  await loadViews()
  if (!errorMsg.value) await demoQuery(false)
})
</script>

<style scoped>
.mb {
  margin-bottom: 12px;
}
.mt {
  margin-top: 14px;
}
.view-steps,
.view-steps li,
.query-line,
.query-line button,
.view-actions,
.manage {
  display: flex;
  align-items: center;
  gap: 8px;
}
.view-steps {
  padding: 14px 5%;
  background: #f5f8f7;
  border-radius: 10px;
  margin-bottom: 22px;
  font-size: 13px;
  color: var(--muted);
  font-weight: 550;
}
.view-steps li {
  white-space: nowrap;
}
.view-steps li:not(:last-child) {
  flex: 1;
}
.view-steps li:not(:last-child)::after {
  content: '';
  flex: 1;
  background: #ceded8;
  height: 1px;
  margin-inline: 6px;
}
.view-steps span {
  display: grid;
  place-items: center;
  width: 24px;
  height: 24px;
  border: 1px solid #c9d8d3;
  background: white;
  border-radius: 50%;
}
.view-steps .active,
.view-steps .done {
  color: var(--green);
}
.view-steps :is(.active, .done) span {
  color: white;
  background: var(--green);
  border-color: var(--green);
}
.query-line,
.view-actions {
  justify-content: space-between;
  flex-wrap: wrap;
}
.query-line {
  margin-bottom: 12px;
}
.panel h3 {
  font-size: 15px;
  font-weight: 600;
}
.query-line button {
  color: var(--green);
  font-size: 13px;
}
.view-rows {
  border: 1px solid var(--line);
  border-radius: 10px;
  overflow: hidden;
}
.view-grid {
  display: grid;
  grid-template-columns: 96px 1fr 1.4fr;
  align-items: center;
  gap: 10px;
  padding: 13px 15px;
  font-size: 13px;
}
.view-cols {
  background: #f5f8f7;
  color: var(--muted);
  padding-block: 9px;
}
.view-cols span:first-child {
  padding-left: 23px;
}
.view-row {
  cursor: pointer;
  border-top: 1px solid var(--line);
  transition: background 0.16s;
}
.view-row:hover {
  background: #f6faf8;
}
.view-row.chosen {
  background: #edf9f4;
  box-shadow: inset 3px 0 var(--green);
  color: #096850;
}
.view-row span:first-child {
  display: flex;
  align-items: center;
  gap: 10px;
  font:
    13px Consolas,
    monospace;
}
.view-row span:last-child,
.view-actions span {
  color: var(--muted);
}
.view-row input {
  accent-color: var(--green);
  cursor: pointer;
  width: 14px;
  height: 14px;
}
.no-rows {
  padding: 16px;
  color: var(--muted);
}
.query-sql {
  font-size: 12px;
  color: var(--muted);
  margin-block: 12px;
}
summary {
  cursor: pointer;
}
.query-sql pre {
  margin-top: 10px;
}
.view-actions {
  margin: 18px 0 21px;
  font-size: 13px;
}
.view-actions :deep(svg) {
  margin-left: 6px;
}
.manage {
  flex-wrap: wrap;
}
.before {
  padding: 16px;
  border-radius: 9px;
  background: #f3f6f5;
  margin: 14px 0;
}
.before small {
  display: block;
  color: var(--muted);
  margin-bottom: 4px;
}
.before small:not(:first-child) {
  margin-top: 12px;
}
.after {
  background: #edf8f2;
  color: #00654e;
}
.change-grid {
  display: grid;
  grid-template-columns: 1fr 20px 1fr;
  align-items: center;
  gap: 12px;
}
.el-textarea {
  margin: 7px 0;
}
@container (max-width:600px) {
  .view-grid {
    grid-template-columns: 80px 1fr;
    padding: 11px;
    gap: 5px;
  }
  .view-grid span:last-child {
    grid-column: 2;
  }
  .view-cols span:last-child {
    display: none;
  }
  .view-steps {
    padding: 12px 8px;
    gap: 4px;
    font-size: 12px;
  }
  .view-steps li {
    gap: 4px;
  }
  .view-steps li:not(:last-child)::after {
    margin: 0;
  }
  .view-steps span {
    width: 19px;
    height: 19px;
  }
}
@container (max-width:400px) {
  .change-grid {
    display: block;
  }
  .change-grid svg {
    transform: rotate(90deg);
  }
  .view-steps li:not(:last-child)::after {
    display: none;
  }
  .view-steps {
    justify-content: space-around;
  }
  .view-steps li:not(:last-child) {
    flex: none;
  }
}
.sql-box {
  background: #f6f8f7;
  border: 1px solid var(--line);
  border-radius: 6px;
  padding: 8px 10px;
  font-size: 12px;
  color: #405550;
  margin-bottom: 10px;
  white-space: pre-wrap;
  word-break: break-all;
}
.lv-reset-line {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
}
.sec-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin: 6px 0 10px;
}
.sec-head h3 {
  margin: 0;
  font-size: 15px;
}
.src-script {
  font-size: 12px;
  margin-left: 6px;
}
.mono {
  font-family: ui-monospace, SFMono-Regular, Consolas, 'Courier New', monospace;
}
.ddl-box {
  background: #f6f8f7;
  border: 1px solid var(--line);
  border-radius: 6px;
  padding: 10px 12px;
  font-size: 12px;
  white-space: pre-wrap;
  word-break: break-all;
  max-height: 320px;
  overflow: auto;
}
.err-text {
  color: var(--el-color-danger);
  font-size: 13px;
}
.muted {
  color: var(--muted);
  font-size: 12px;
}
</style>
