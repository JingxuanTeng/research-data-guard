<template>
  <div class="panel">
    <el-alert v-if="errorMsg" type="error" :title="errorMsg" show-icon :closable="false" class="mb" />

    <div class="sec-head">
      <h3>函数（{{ routines.counts.functions }}）与过程（{{ routines.counts.procedures }}）</h3>
      <el-button size="small" :loading="busy === 'load'" @click="loadAll">
        <Glyph name="refresh" :size="13" />&nbsp;刷新
      </el-button>
    </div>
    <p class="muted rt-intro">
      仅白名单内的 3 个只读函数与 2 个只读过程可经<strong>参数化</strong>方式调用；写 / 维护过程（如 sp_publish_version）只展示定义、不开放调用。
      参数均为非负整数，后端按 <span class="mono">%s</span> 绑定，不拼接 SQL。
    </p>

    <div class="sub-title">函数（{{ routines.counts.functions }}）</div>
    <el-table :data="routines.functions" v-loading="busy === 'load'" size="small" stripe class="mb">
      <el-table-column prop="name" label="函数名" min-width="160" />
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
      <el-table-column label="调用" width="120">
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

    <div class="sub-title">过程（{{ routines.counts.procedures }}）</div>
    <el-table :data="routines.procedures" v-loading="busy === 'load'" size="small" stripe class="mb">
      <el-table-column prop="name" label="过程名" min-width="200" />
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
      <el-table-column label="调用" width="120">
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

    <el-card v-if="routineResult" shadow="never" class="res-card">
      <template #header><span class="card-title">调用结果 · {{ routineResult.name }}（{{ routineResult.kind === 'function' ? '函数' : '过程' }}）</span></template>
      <div class="kv-line">
        <el-tag type="success">{{ routineResult.row_count }} 行</el-tag>
        <el-tag effect="plain">{{ routineResult.duration_ms }} ms</el-tag>
        <el-tag effect="plain">extra_result_sets {{ routineResult.extra_result_sets }}</el-tag>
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

    <el-card shadow="never" class="res-card">
      <template #header><span class="card-title">防篡改触发器拦截演示（trg_version_before_update）</span></template>
      <div class="demo-row">
        <span class="muted">目标已发布版本：</span>
        <el-input-number v-model="demoVersion" :min="1" :max="2" :step="1" size="small" :disabled="!isAdmin || !!busy" />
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
          <el-tag>version_before：{{ demoResult.version_before }}</el-tag>
          <el-tag>version_after：{{ demoResult.version_after }}</el-tag>
          <el-tag :type="demoResult.unchanged ? 'success' : 'danger'">unchanged：{{ demoResult.unchanged }}</el-tag>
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
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import api, { errorMessage } from '../../api'
import { useUserStore } from '../../stores/user'
import Glyph from '../../components/Glyph.vue'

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
const routineResult = ref(null)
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
  const args = raw.map((v) => Number(v) || 0)
  busy.value = 'run'
  runningName.value = item.name
  errorMsg.value = ''
  try {
    const { data } = await api.post('/lab/routines/run', { name: item.name, args })
    routineResult.value = data.data
  } catch (e) {
    routineResult.value = null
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
  } catch (e) {
    demoResult.value = null
    errorMsg.value = errorMessage(e, '触发器演示执行失败')
  } finally {
    busy.value = ''
  }
}

onMounted(loadAll)
</script>

<style scoped>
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
