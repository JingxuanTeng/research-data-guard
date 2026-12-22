<template>
  <div class="panel">
    <el-alert v-if="errorMsg" type="error" :title="errorMsg" show-icon :closable="false" class="mb" />

    <p class="lc-intro">
      三个并发场景均只操作 8 号脚本之外的实验表 <span class="mono">lab_lock_demo</span>（id=1 初始 balance=100），
      不触碰 <span class="mono">dataset_version</span> 等业务表；每次运行前后由后端复位为 100 / 100。
      隔离级别：<el-tag size="small" effect="plain">{{ isolationText }}</el-tag>
    </p>

    <div class="lc-actions">
      <el-tooltip
        v-for="s in SCENARIOS"
        :key="s.id"
        :content="isAdmin ? s.desc : '需管理员'"
        :disabled="isAdmin"
      >
        <span>
          <el-button
            :type="result && result.scenario === s.id ? 'primary' : 'default'"
            :disabled="!isAdmin || !!busyScenario"
            :loading="busyScenario === s.id"
            @click="run(s.id)"
          >{{ s.label }}</el-button>
        </span>
      </el-tooltip>
    </div>

    <el-empty v-if="!result" description="选择上方任一场景执行（场景 1 约 1.5s、场景 2 约 1s、场景 3 约 0.5s）" :image-size="64" />
    <template v-else>
      <div class="lc-head">
        <span class="lc-title">{{ result.title }}</span>
        <el-tag v-if="result.pass" type="success" effect="dark">预期验证通过 ✓</el-tag>
        <el-tag v-else type="danger" effect="dark">未通过</el-tag>
        <el-tag>终值 balance = {{ result.final.balance }}</el-tag>
        <el-tag effect="plain">{{ result.duration_ms }} ms</el-tag>
        <el-tag effect="plain">初始 {{ result.initial.balance }}</el-tag>
      </div>
      <p class="lc-note">{{ result.note }}</p>

      <!-- 场景 1：等待时长条 -->
      <div v-if="result.scenario === 1" class="lc-wait">
        <div class="lc-wait-fill" :style="{ width: Math.min(100, Math.round(result.waited_ms / 10)) + '%' }"></div>
        <span class="lc-wait-text">B 的 FOR UPDATE 等待 {{ result.waited_ms }} ms（预期 ≥ {{ result.expect.min_waited_ms }} ms；终值预期 {{ result.expect.final_balance }}）</span>
      </div>

      <!-- 场景 2：NOWAIT 立即失败 + 重试成功 -->
      <el-row v-if="result.scenario === 2" :gutter="12" class="mb">
        <el-col :xs="24" :sm="12">
          <div class="lc-mini lc-mini-bad">
            <div class="lc-mini-title">首次：<span class="mono">FOR UPDATE NOWAIT</span></div>
            <div class="kv-line">
              <el-tag type="danger" effect="dark">errno {{ result.first.errno }}</el-tag>
              <el-tag effect="plain">sqlstate {{ result.first.sqlstate }}</el-tag>
              <el-tag effect="plain">{{ result.first.duration_ms }} ms</el-tag>
            </div>
            <div class="mono lc-mini-msg">{{ result.first.message }}</div>
          </div>
        </el-col>
        <el-col :xs="24" :sm="12">
          <div class="lc-mini lc-mini-ok">
            <div class="lc-mini-title">A 提交后重试：<span class="mono">FOR UPDATE</span></div>
            <div class="kv-line">
              <el-tag :type="result.retry.ok ? 'success' : 'danger'" effect="dark">{{ result.retry.ok ? '重试成功 ✓' : '重试失败' }}</el-tag>
              <el-tag effect="plain">读到 balance {{ result.retry.balance }}</el-tag>
              <el-tag effect="plain">{{ result.retry.duration_ms }} ms</el-tag>
            </div>
            <div class="muted">立即失败证明 NOWAIT 不等待锁；重试成功证明原事务结束后锁被释放。</div>
          </div>
        </el-col>
      </el-row>

      <!-- 场景 3：两轮对照 -->
      <el-collapse v-if="result.scenario === 3" v-model="openRounds" class="mb">
        <el-collapse-item
          v-for="r in result.rounds"
          :key="r.round"
          :name="r.round"
          :title="`第 ${r.round} 轮 · ${r.mode} · 终值 ${r.final}（预期 ${r.mode === 'no_lock' ? 110 : 120}；${r.errors.length ? '有错误' : '无错误'}）`"
        >
          <div class="mono sql-box">{{ r.sql }}</div>
          <el-table :data="r.results" size="small" border>
            <el-table-column prop="conn" label="线程" width="70" />
            <el-table-column prop="read_balance" label="读到 balance" width="110" align="right" />
            <el-table-column prop="write_balance" label="写回 balance" width="110" align="right" />
            <el-table-column prop="errno" label="errno" width="76" align="right" />
            <el-table-column prop="duration_ms" label="ms" width="76" align="right" />
            <el-table-column prop="message" label="message" min-width="150" show-overflow-tooltip />
          </el-table>
        </el-collapse-item>
      </el-collapse>

      <!-- 执行明细（场景 1/2 的行锁 / NOWAIT 证据） -->
      <template v-if="result.scenario !== 3 && result.results">
        <div class="sub-title">执行结果</div>
        <el-table :data="result.results" size="small" border class="mb">
          <el-table-column prop="conn" label="连接" width="66" />
          <el-table-column prop="sql" label="SQL" min-width="250" show-overflow-tooltip />
          <el-table-column label="errno" width="76" align="right">
            <template #default="{ row }">
              <el-tag v-if="row.errno" type="danger" size="small" effect="plain">{{ row.errno }}</el-tag>
              <span v-else class="muted">0</span>
            </template>
          </el-table-column>
          <el-table-column prop="sqlstate" label="sqlstate" width="90" />
          <el-table-column prop="affected_rows" label="affected" width="80" align="right" />
          <el-table-column prop="duration_ms" label="ms" width="76" align="right" />
          <el-table-column prop="message" label="message" min-width="160" show-overflow-tooltip />
        </el-table>
      </template>

      <div class="sub-title">事件时序（{{ result.events.length }} 条 · t_ms 为相对本次实验起点的毫秒数，条形宽度按耗时等比）</div>
      <el-timeline class="lc-timeline">
        <el-timeline-item
          v-for="(e, i) in result.events"
          :key="i"
          :timestamp="`${e.t_ms} ms · 连接 ${e.conn}`"
          placement="top"
        >
          <div class="lc-ev">
            <div class="lc-ev-action mono">{{ e.action }}</div>
            <div v-if="e.note" class="lc-ev-note muted">{{ e.note }}</div>
            <div class="lc-ev-bar">
              <span :style="{ width: barPct(e.t_ms) + '%' }"></span>
            </div>
          </div>
        </el-timeline-item>
      </el-timeline>

      <p class="muted lc-foot">
        结论口径：场景 1 的 B 本次实际耗时 {{ result.results && result.results[1] ? result.results[1].duration_ms : '—' }} ms
        （InnoDB 行锁等待 ≥ 1s）；场景 2 的 NOWAIT 立即返回 3572（ER_LOCK_NOWAIT）；场景 3 无锁轮为丢失更新 110、FOR UPDATE 轮串行化 120。
      </p>
    </template>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import api, { errorMessage } from '../../api'
import { useUserStore } from '../../stores/user'

const SCENARIOS = [
  { id: 1, label: '场景 1 · FOR UPDATE 阻塞时序', desc: 'A 持锁 1s；B 的 FOR UPDATE 等待 ≥1000ms 后读到 110' },
  { id: 2, label: '场景 2 · NOWAIT 立即失败（3572）', desc: 'B 用 FOR UPDATE NOWAIT 立即失败（3572）；A 提交后 B 重试成功' },
  { id: 3, label: '场景 3 · 丢失更新 vs FOR UPDATE', desc: '无锁轮终值 110（丢失更新）；FOR UPDATE 轮串行化终值 120' },
]

const account = useUserStore()
const isAdmin = computed(() => account.userInfo?.role === 'admin' && account.userInfo?.user_id != null)

const busyScenario = ref(0)
const result = ref(null)
const errorMsg = ref('')
const openRounds = ref([1, 2])
const isolationText = 'REPEATABLE-READ'

const totalMs = computed(() => (result.value ? Math.max(1, result.value.duration_ms) : 1))
function barPct(tMs) {
  return Math.max(2, Math.min(100, Math.round((Number(tMs) || 0) / totalMs.value * 100)))
}

/** POST /lab/concurrency/run（admin）：一次只跑一个场景 */
async function run(scenario) {
  if (!isAdmin.value || busyScenario.value) return
  busyScenario.value = scenario
  errorMsg.value = ''
  try {
    const { data } = await api.post('/lab/concurrency/run', { scenario })
    result.value = data.data
  } catch (e) {
    errorMsg.value = errorMessage(e, '并发演示执行失败')
  } finally {
    busyScenario.value = 0
  }
}
</script>

<style scoped>
.mb { margin-bottom: 12px; }
.mono { font-family: ui-monospace, SFMono-Regular, Consolas, 'Courier New', monospace; }
.lc-intro { font-size: 13px; color: var(--muted); margin: 0 0 12px; line-height: 1.7; }
.lc-actions { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 14px; }
.lc-head { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-bottom: 6px; }
.lc-title { font-weight: 700; font-size: 15px; }
.lc-note { font-size: 12px; color: var(--muted); margin: 0 0 10px; }
.lc-wait {
  position: relative; height: 30px; border-radius: 8px; background: #eef4f1;
  border: 1px solid var(--line); overflow: hidden; margin-bottom: 12px;
}
.lc-wait-fill { position: absolute; left: 0; top: 0; bottom: 0; background: #b9e3d4; }
.lc-wait-text { position: relative; z-index: 1; font-size: 12px; line-height: 28px; padding: 0 10px; color: var(--ink); font-weight: 600; }
.lc-mini { border-radius: 10px; padding: 10px 12px; border: 1px solid var(--line); background: #fafcfb; min-height: 84px; margin-bottom: 8px; }
.lc-mini-bad { background: #fdf3f3; border-color: #f3cdcd; }
.lc-mini-ok { background: #f1faf5; border-color: #c4e6d3; }
.lc-mini-title { font-size: 13px; font-weight: 600; margin-bottom: 6px; }
.lc-mini-msg { font-size: 12px; color: #7a2f2f; word-break: break-all; }
.kv-line { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 6px; }
.sub-title { font-size: 13px; font-weight: 600; color: #405550; margin: 10px 0 6px; }
.sql-box {
  background: #f6f8f7; border: 1px solid var(--line); border-radius: 6px;
  padding: 8px 10px; font-size: 12px; color: #405550; margin-bottom: 8px; white-space: pre-wrap; word-break: break-all;
}
.lc-timeline { padding-left: 4px; margin-top: 4px; }
.lc-ev { display: flex; flex-direction: column; gap: 2px; }
.lc-ev-action { font-size: 12px; color: var(--ink); word-break: break-all; }
.lc-ev-note { font-size: 12px; }
.lc-ev-bar { height: 6px; border-radius: 4px; background: #eef4f1; overflow: hidden; margin-top: 3px; max-width: 520px; }
.lc-ev-bar span { display: block; height: 100%; background: var(--green); border-radius: 4px; }
.lc-foot { font-size: 12px; margin-top: 10px; line-height: 1.7; }
.muted { color: var(--muted); font-size: 12px; }
</style>
