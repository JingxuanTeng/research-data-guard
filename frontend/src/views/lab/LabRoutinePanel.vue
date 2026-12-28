<template>
  <div class="panel">
    <el-alert v-if="errorMsg" type="error" :title="errorMsg" show-icon :closable="false" class="mb" />

    <div class="lab-options">
      <button v-for="opt in modes" :key="opt.id" :aria-pressed="mode===opt.id" :disabled="!!busy" @click="mode=opt.id">{{ opt.name }} · {{ opt.count }}</button>
      <el-button style="margin-left:auto" :loading="busy==='load'" @click="loadAll">刷新</el-button>
    </div>
    <template v-if="mode!=='trigger'">
      <p class="lab-note">选择只读{{ mode==='function' ? '函数计算一个版本的指标' : '过程比较两个版本或实验' }}。可选用示例，也可输入其他非负整数 ID。</p>
      <div class="rt-pick">
        <label>选择{{ mode==='function' ? '函数' : '过程' }}
          <el-select v-model="picked[mode]" placeholder="选择可调用项" :disabled="!!busy">
            <el-option v-for="r in choices" :key="r.name" :value="r.name" :label="labels[r.name] || r.name"/>
          </el-select>
        </label>
        <template v-if="choice">
          <label v-for="(arg,i) in choice.params" :key="choice.name+i">{{ argLabel(i) }}
            <el-select v-model="argsMap[choice.name][i]" filterable allow-create default-first-option :disabled="!!busy || !isAdmin">
              <el-option v-for="val in candidates" :key="val.id" :label="val.name + ' · ID ' + val.id" :value="val.id"/>
            </el-select>
          </label>
          <el-button type="primary" :disabled="!isAdmin || !!busy" :loading="!!runningName" @click="runRoutine(choice)">执行调用</el-button>
        </template>
      </div>
      <p class="lab-note" v-if="choice">{{ choice.name }}　{{ choice.expect }}</p>
    <el-card v-if="routineResult?.kind === mode" shadow="never" class="res-card">
      <template #header><span class="card-title">调用结果 · {{ routineResult.name }}（{{ routineResult.kind === 'function' ? '函数' : '过程' }}）</span></template>
      <div class="kv-line">
        <el-tag :type="routineResult.row_count ? 'success' : 'info'">返回 {{ routineResult.row_count }} 行</el-tag>
        <span>实际参数 {{ routineResult.args.join('，') }}</span>
        <el-tag effect="plain">{{ routineResult.duration_ms }} ms</el-tag>
        <el-tag effect="plain">其他结果集 {{ routineResult.extra_result_sets }}</el-tag>
        <el-tag v-if="routineResult.expect_note" type="info" effect="plain" class="rt-expect">{{ routineResult.expect_note }}</el-tag>
      </div>
      <div class="mono sql-box">{{ routineResult.sql }}</div>
      <el-table :data="routineResult.rows" size="small" border max-height="280">
        <el-table-column
          v-for="col in routineResult.columns"
          :key="col"
          :prop="col"
          :label="col"
          min-width="120"
          show-overflow-tooltip
        />
      </el-table>
    </el-card>

      <details class="lab-more">
        <summary>查看全部{{ mode==='function' ? '函数' : '过程' }}、类型与参数</summary>
        <p class="lab-note">只读白名单内的例程可参数化调用，写入和维护过程只展示定义。</p>
    <template v-if="mode==='function'">
    <div class="sub-title">函数（{{ routines.counts.functions }}）</div>
    <el-table :data="routines.functions" v-loading="busy === 'load'" size="small" stripe class="mb">
      <el-table-column label="函数名" min-width="175">
        <template #default="{ row }"><button class="routine-link" @click="definition=row">{{ row.name }}</button></template>
      </el-table-column>
      <el-table-column label="参数" min-width="190">
        <template #default="{ row }">
          <span v-if="!row.params.length" class="muted">（无参数）</span>
          <el-tag v-for="p in row.params" :key="p.name" size="small" effect="plain" class="arg-tag">
            {{ p.name }} {{ p.type }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="return_type" label="返回类型" width="120" />
      <el-table-column label="调用参数" min-width="210">
        <template #default="{ row }">
          <span v-if="!row.params.length" class="muted">—</span>
          <el-input-number
            v-for="(p, i) in row.params"
            :key="i"
            v-model="argsMap[row.name][i]"
            :min="0"
            :step="1"
            size="small"
            controls-position="right"
            class="arg-num"
            :disabled="!isAdmin || !!busy"
          />
        </template>
      </el-table-column>
      <el-table-column label="调用" width="88" fixed="right">
        <template #default="{ row }">
          <el-tooltip :content="isAdmin ? (row.expect || '白名单参数化调用') : '需管理员'" :disabled="isAdmin">
            <span>
              <el-button
                size="small"
                type="primary"
                :disabled="!isAdmin || !!busy || !row.callable"
                :loading="runningName === row.name"
                @click="runRoutine(row)"
              >调用</el-button>
            </span>
          </el-tooltip>
        </template>
      </el-table-column>
    </el-table>

    </template><template v-else>
    <div class="sub-title">过程（{{ routines.counts.procedures }}）</div>
    <el-table :data="routines.procedures" v-loading="busy === 'load'" size="small" stripe class="mb">
      <el-table-column label="过程名" min-width="200">
        <template #default="{ row }"><button class="routine-link" @click="definition=row">{{ row.name }}</button></template>
      </el-table-column>
      <el-table-column label="参数" min-width="190">
        <template #default="{ row }">
          <span v-if="!row.params.length" class="muted">（无参数）</span>
          <el-tag v-for="p in row.params" :key="p.name" size="small" effect="plain" class="arg-tag">
            {{ p.mode }} {{ p.name }} {{ p.type }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="可调用性" min-width="150">
        <template #default="{ row }">
          <el-tag v-if="row.callable" type="success" size="small">白名单可调用</el-tag>
          <el-tag v-else type="info" size="small">仅展示（写过程）</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="调用参数" min-width="210">
        <template #default="{ row }">
          <span v-if="!row.callable" class="muted">—</span>
          <el-input-number
            v-for="(p, i) in row.callable ? row.params : []"
            :key="i"
            v-model="argsMap[row.name][i]"
            :min="0"
            :step="1"
            size="small"
            controls-position="right"
            class="arg-num"
            :disabled="!isAdmin || !!busy"
          />
        </template>
      </el-table-column>
      <el-table-column label="调用" width="88" fixed="right">
        <template #default="{ row }">
          <el-tooltip :content="row.callable ? (isAdmin ? (row.expect || '白名单参数化调用') : '需管理员') : (row.reason || '仅展示定义，不开放调用')" :disabled="isAdmin && row.callable">
            <span>
              <el-button
                size="small"
                type="primary"
                :disabled="!isAdmin || !!busy || !row.callable"
                :loading="runningName === row.name"
                @click="runRoutine(row)"
              >调用</el-button>
            </span>
          </el-tooltip>
        </template>
      </el-table-column>
    </el-table>

        </template>
      </details>
    </template>
    <template v-else>
    <el-card shadow="never" class="res-card">
      <template #header><span class="card-title">防篡改触发器拦截演示（trg_version_before_update）</span></template>
      <div class="demo-row">
        <span class="muted">目标已发布版本：</span>
        <el-select v-model="demoVersion" style="width:145px" :disabled="!isAdmin || !!busy">
          <el-option v-for="i in [1,2]" :key="i" :label="'V1.'+(i-1)+' · ID '+i" :value="i"/>
        </el-select>
        <el-tooltip :content="isAdmin ? '事务内 UPDATE dataset_version SET version_no=\'V9.9\'，随后 ROLLBACK' : '需管理员'" :disabled="isAdmin">
          <span>
            <el-button type="primary" :disabled="!isAdmin || !!busy" :loading="busy === 'demo'" @click="runTriggerDemo">
              执行演示
            </el-button>
          </span>
        </el-tooltip>
        <span class="muted">对照：同语句对 draft 版本（{{ draftVersionId ? `id=${draftVersionId}` : 'V1.2' }}）在回滚事务内允许通过</span>
      </div>
      <template v-if="demoResult">
        <div class="rt-err-box" :class="demoResult.ok ? 'is-ok' : 'is-bad'">
          <div class="rt-err-line">
            <el-tag :type="demoResult.ok ? 'success' : 'danger'" effect="dark">
              {{ demoResult.ok ? '触发器拦截 ✓' : '未按预期' }}
            </el-tag>
            <span class="rt-errno">errno <strong>{{ demoResult.errno }}</strong></span>
            <span class="muted">sqlstate {{ demoResult.sqlstate || '—' }} · 期望 {{ demoResult.expect_errno }}</span>
            <el-tag effect="plain">{{ demoResult.duration_ms }} ms</el-tag>
          </div>
          <div class="rt-err-msg mono">{{ demoResult.message }}</div>
        </div>
        <div class="kv-line">
          <el-tag>执行前 {{ demoResult.version_before }}</el-tag>
          <el-tag>回滚后 {{ demoResult.version_after }}</el-tag>
          <el-tag :type="demoResult.unchanged ? 'success' : 'danger'">{{ demoResult.unchanged ? '版本未变' : '版本有变更' }}</el-tag>
          <el-tag effect="plain">{{ demoResult.trigger_hint }}</el-tag>
        </div>
        <div v-if="demoResult.control" class="kv-line">
          <el-tag type="info" effect="plain">
            对照 draft（version_id={{ demoResult.control.version_id }} · {{ demoResult.control.status }}）：
            allowed={{ demoResult.control.allowed }} · affected_rows={{ demoResult.control.affected_rows }} ·
            version_no_after_rollback={{ demoResult.control.version_no_after_rollback }}
          </el-tag>
        </div>
      </template>
    </el-card>
    <div class="sec-head">
      <h3>触发器（{{ triggers.total }} 个）· 按表分组</h3>
      <span class="muted">来源：information_schema.TRIGGERS（高权连接）</span>
    </div>
    <div class="tr-by-table">
      <el-tag v-for="g in triggers.by_table" :key="g.table" size="small" effect="plain" class="arg-tag">
        {{ g.table }} × {{ g.count }}
      </el-tag>
    </div>
    <el-collapse v-model="openTables" class="mb">
      <el-collapse-item
        v-for="g in triggers.by_table"
        :key="g.table"
        :name="g.table"
        :title="`${g.table}（${g.count} 个触发器）`"
      >
        <el-table :data="itemsByTable(g.table)" size="small" stripe>
          <el-table-column prop="name" label="触发器名" min-width="220" />
          <el-table-column prop="timing" label="时机" width="84" />
          <el-table-column prop="event" label="事件" width="80" />
          <el-table-column prop="source_script" label="来源脚本" min-width="160" />
          <el-table-column prop="summary" label="说明" min-width="230" show-overflow-tooltip />
          <el-table-column label="操作" width="88" fixed="right">
            <template #default="{ row }">
              <el-button size="small" link type="primary" :loading="detailLoading === row.name" @click="loadTriggerDetail(row.name)">
                定义
              </el-button>
            </template>
          </el-table-column>
        </el-table>
      </el-collapse-item>
    </el-collapse>

    <el-card v-if="triggerDetail" shadow="never" class="res-card">
      <template #header>
        <span class="card-title">触发器定义 · {{ triggerDetail.name }}（{{ triggerDetail.table }} · {{ triggerDetail.source_script }}）</span>
      </template>
      <p class="muted rt-intro">{{ triggerDetail.summary }}</p>
      <pre class="mono ddl-box">{{ triggerDetail.ddl }}</pre>
    </el-card>

    </template>
    <el-dialog v-model="showDefinition" append-to-body width="min(720px,94vw)" :title="definition?.name + ' · 数据库定义'">
      <pre class="mono ddl-box">{{ definition?.definition || '当前连接未返回定义。' }}</pre>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import api, { errorMessage } from '../../api'
import { useUserStore } from '../../stores/user'
import Glyph from '../../components/Glyph.vue'
import { useLab } from './labBook'

// 后端未提供 default_args 时的静态兜底参数
const FALLBACK_ARGS = {
  sp_version_diff: [1, 2],
  sp_compare_experiment: [1, 2],
}

const account = useUserStore()
const isAdmin = computed(() => account.userInfo?.role === 'admin' && account.userInfo?.user_id != null)

const routines = ref({ counts: { functions: 0, procedures: 0 }, functions: [], procedures: [] })
const draftVersionId = ref(null)
const triggers = ref({ total: 0, by_table: [], items: [] })
const argsMap = ref({})
const busy = ref('')
const runningName = ref('')
const routineResults = ref({})
const routineResult = computed(() => routineResults.value[picked.value[mode.value]])
const demoResult = ref(null)
const triggerDetail = ref(null)
const detailLoading = ref('')
const demoVersion = ref(1)
const openTables = ref([])
const errorMsg = ref('')

/** 为每个例程初始化参数输入框默认值（优先采用后端动态解析的 default_args） */
function initArgs(functions, procedures, draftId) {
  const map = {}
  for (const item of [...functions, ...procedures]) {
    const n = (item.params || []).length
    if (Array.isArray(item.default_args) && item.default_args.length === n) {
      map[item.name] = [...item.default_args]
    } else if (FALLBACK_ARGS[item.name] && FALLBACK_ARGS[item.name].length === n) {
      map[item.name] = [...FALLBACK_ARGS[item.name]]
    } else if (n === 1 && draftId != null) {
      map[item.name] = [draftId]
    } else {
      map[item.name] = Array.from({ length: n }, () => 0)
    }
  }
  argsMap.value = map
}

function itemsByTable(table) {
  return (triggers.value.items || []).filter((t) => t.table === table)
}

/** GET /lab/routines + GET /lab/triggers */
async function loadAll() {
  busy.value = 'load'
  errorMsg.value = ''
  try {
    const [rtRes, trRes] = await Promise.all([
      api.get('/lab/routines'),
      api.get('/lab/triggers'),
    ])
    const rt = rtRes.data.data
    draftVersionId.value = rt.draft_version_id ?? null
    initArgs(rt.functions || [], rt.procedures || [], draftVersionId.value)
    routines.value = rt
    triggers.value = trRes.data.data
    if (!openTables.value.length && triggers.value.by_table.length) {
      openTables.value = [triggers.value.by_table[0].table]
    }
  } catch (e) {
    errorMsg.value = errorMessage(e, '加载过程 / 触发器清单失败')
  } finally {
    busy.value = ''
  }
}

/** POST /lab/routines/run（admin）：白名单 + 参数化调用 */
async function runRoutine(item) {
  if (!isAdmin.value || busy.value) return
  const raw = argsMap.value[item.name] || []
  if (raw.some(v => !/^\d+$/.test(String(v)) || !Number.isSafeInteger(Number(v)))) {
    errorMsg.value = '调用参数请填写非负整数。'
    return false
  }
  const args = raw.map(Number)
  busy.value = 'run'
  runningName.value = item.name
  errorMsg.value = ''
  try {
    const { data } = await api.post('/lab/routines/run', { name: item.name, args })
    routineResults.value[item.name] = data.data
    picked.value[mode.value] = item.name
    const r = data.data
    const value = r.kind === 'function' && r.rows[0] ? Object.values(r.rows[0])[0] : undefined
    log(labels[item.name] || item.name, `参数 ${args.join(', ')}，返回 ${r.row_count} 行` + (value != null ? `，结果 ${value}` : ''), r.row_count > 0, r)
    return r.row_count > 0
  } catch (e) {
    routineResults.value[item.name] = null
    errorMsg.value = errorMessage(e, `调用 ${item.name} 失败`)
  } finally {
    busy.value = ''
    runningName.value = ''
  }
}

/** GET /lab/triggers/{name}：SHOW CREATE TRIGGER 源码 */
async function loadTriggerDetail(name) {
  detailLoading.value = name
  errorMsg.value = ''
  try {
    const { data } = await api.get(`/lab/triggers/${encodeURIComponent(name)}`)
    triggerDetail.value = data.data
  } catch (e) {
    errorMsg.value = errorMessage(e, '读取触发器定义失败')
  } finally {
    detailLoading.value = ''
  }
}

/** POST /lab/triggers/demo（admin）：对已发布版本 UPDATE → 1644 + 回滚复原 */
async function runTriggerDemo() {
  if (!isAdmin.value || busy.value) return
  busy.value = 'demo'
  errorMsg.value = ''
  try {
    const { data } = await api.post('/lab/triggers/demo', { version_id: Number(demoVersion.value) || 1 })
    demoResult.value = data.data
    const r = data.data
    log('防篡改触发器', `错误码 ${r.errno}，回滚前后版本 ${r.version_before} → ${r.version_after}`, r.ok && r.unchanged, r)
    return r.ok
  } catch (e) {
    demoResult.value = null
    errorMsg.value = errorMessage(e, '触发器演示执行失败')
  } finally {
    busy.value = ''
  }
}

const definition = ref(null)
const showDefinition = computed({get:()=>!!definition.value,set:open=>{if(!open) definition.value=null}})
const props = defineProps({versions:Array})
const { log, play } = useLab('d')
const mode = ref('function')
const modes = computed(() => [
  {id:'function', name:'函数', count:routines.value.functions.length},
  {id:'procedure', name:'存储过程', count:routines.value.procedures.length},
  {id:'trigger', name:'触发器', count:triggers.value.total},
])
const picked = ref({ function:'fn_quality_score', procedure:'sp_version_diff' })
const labels = {fn_quality_score:'版本质量分',fn_issue_rate:'异常率',fn_version_root:'根版本',sp_compare_experiment:'实验指标对比',sp_version_diff:'版本差异'}
const choices = computed(() => (mode.value==='function' ? routines.value.functions : routines.value.procedures).filter(r=>r.callable))
const choice = computed(() => choices.value.find(r=>r.name===picked.value[mode.value]))
const experiment = computed(() => choice.value?.name === 'sp_compare_experiment')
const candidates = computed(() => experiment.value ? [1,2].map(id=>({id,name:'示例实验 '+id})) : props.versions)
function argLabel(i) {
  return (experiment.value ? '实验' : '版本') + (mode.value === 'procedure' ? (i ? ' B' : ' A') : '')
}
function demoCall(kind,name) {
  mode.value=kind
  picked.value[kind]=name
  if (!choice.value) {errorMsg.value='未找到可调用例程，请刷新后重试。'; return false}
  return runRoutine(choice.value)
}
function runDemo() {
  return play([
    ['计算质量分',()=>demoCall('function','fn_quality_score')],
    ['比较版本',()=>demoCall('procedure','sp_version_diff')],
    ['验证触发器',()=>{mode.value='trigger';return runTriggerDemo()}],
  ])
}
defineExpose({runDemo, pending:busy})
onMounted(loadAll)
</script>

<style scoped>
.routine-link{color:var(--green);text-decoration:underline;text-underline-offset:3px}
.rt-pick{display:flex;align-items:end;flex-wrap:wrap;gap:12px;padding:16px;background:#f4f8f6;border-radius:10px;margin-bottom:12px}
.rt-pick label{flex:1;min-width:128px;font-size:13px}
.rt-pick .el-select{display:block;margin-top:6px}
.is-ok .rt-errno strong,.is-ok .rt-err-msg{color:var(--green)}

.mb { margin-bottom: 12px; }
.mono { font-family: ui-monospace, SFMono-Regular, Consolas, 'Courier New', monospace; }
.sec-head { display: flex; justify-content: space-between; align-items: center; margin: 4px 0 8px; gap: 10px; flex-wrap: wrap; }
.sec-head h3 { margin: 0; font-size: 15px; }
.sub-title { font-size: 13px; font-weight: 600; color: #405550; margin: 10px 0 6px; }
.rt-intro { margin: 0 0 8px; font-size: 12px; line-height: 1.7; }
.arg-tag { margin: 0 4px 4px 0; }
.arg-num { width: 96px; margin-right: 6px; }
.res-card { margin: 12px 0 14px; }
.card-title { font-weight: 600; font-size: 14px; }
.kv-line { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 8px; }
.rt-expect { max-width: 100%; white-space: normal; height: auto; padding-top: 2px; padding-bottom: 2px; }
.sql-box {
  background: #f6f8f7; border: 1px solid var(--line); border-radius: 6px;
  padding: 8px 10px; font-size: 12px; color: #405550; margin-bottom: 10px;
  white-space: pre-wrap; word-break: break-all;
}
.tr-by-table { margin-bottom: 8px; }
.demo-row { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-bottom: 10px; }
.rt-err-box { border-radius: 10px; padding: 10px 12px; margin-bottom: 8px; background: #fdf1f1; border: 1px solid #f3c9c9; }
.rt-err-box.is-ok { background: #f1faf5; border-color: #c4e6d3; }
.rt-err-line { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-bottom: 4px; }
.rt-errno strong { font-size: 17px; color: #b83b3b; }
.rt-err-msg { font-size: 12px; color: #7a2f2f; word-break: break-all; white-space: pre-wrap; }
.ddl-box {
  background: #f6f8f7; border: 1px solid var(--line); border-radius: 6px;
  padding: 10px 12px; font-size: 12px; white-space: pre-wrap; word-break: break-all;
  max-height: 280px; overflow: auto; margin: 0;
}
.muted { color: var(--muted); font-size: 12px; }
</style>
