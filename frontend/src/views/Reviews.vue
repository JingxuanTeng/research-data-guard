<template>
  <div class="review-workspace">
    <header class="heading">
      <div>
        <h2>实验复核</h2>
        <p>检查数据修复前使用过原始快照的实验，记录复核依据。</p>
      </div>
      <el-button :loading="loading" @click="refresh()"><Glyph name="refresh" :size="16" /> 刷新</el-button>
    </header>

    <div class="summary">
      <button v-for="(label, key) in labels" :key="key" :class="[key, { selected: filter === key }]"
              :aria-pressed="filter === key" @click="chooseStatus(key)">
        <i></i><span>{{ label }}</span><strong>{{ counts[key] || 0 }}</strong>
      </button>
    </div>
    <div class="toolbar">
      <el-input v-model="search" placeholder="搜索样本、项目、数据集或实验" clearable
                @clear="reload" @keyup.enter="reload" />
      <el-button type="primary" @click="reload">查询</el-button>
      <el-checkbox v-model="mine" @change="reload">分派给我</el-checkbox>
      <el-checkbox v-model="overdue" @change="reload">仅看逾期</el-checkbox>
      <el-button link @click="reset">清空筛选</el-button>
      <el-tag v-if="targetVersion" closable @close="clearTarget">修复版本 #{{ targetVersion }}</el-tag>
    </div>

    <el-alert v-if="listError" type="error" :title="listError" :closable="false" />
    <div class="split-view">
      <section class="queue" v-loading="loading">
        <div class="queue-title">
          <strong>{{ labels[filter] || '全部任务' }}</strong>
          <span>{{ total }} 项</span>
        </div>
        <button v-for="entry in items" :key="keyOf(entry)" class="entry" :class="{active: selected === keyOf(entry)}"
                @click="select(entry)">
          <span class="entry-header">
            <b>{{ entry.sample_no || '数据集异常' }}</b>
            <span :class="['stage', entry.status]">{{ labels[entry.status] }}</span>
          </span>
          <strong>{{ entry.experiment_name }}</strong>
          <span>{{ entry.version_no }} → {{ entry.target_no }} · {{ entry.rule_name }}</span>
          <span class="owner">{{ entry.assignee || '尚未分派' }}
            <span :class="{ late: entry.overdue }">{{ entry.overdue ? '已逾期 ' : '' }}{{ entry.due_date || '' }}</span>
          </span>
        </button>
        <el-empty v-if="!loading && !items.length" description="暂无匹配的复核任务" :image-size="68" />
        <div class="pager" v-if="total > pageSize">
          <el-button size="small" :disabled="page === 1" @click="move(-1)">上一页</el-button>
          {{ page }} / {{ Math.ceil(total / pageSize) }}
          <el-button size="small" :disabled="page * pageSize >= total" @click="move(1)">下一页</el-button>
        </div>
      </section>

      <section class="inspector" v-loading="reading">
        <el-alert v-if="readError" type="error" :title="readError" :closable="false" />
        <template v-if="item">
          <div class="meta">
            {{ item.project_name }} · {{ item.dataset_name }}
            <span class="stage" :class="item.status">{{ labels[item.status] }}</span>
          </div>
          <h3>{{ item.experiment_name }} <small>#{{ item.experiment_id }}</small></h3>
          <p class="issue">
            <el-tag size="small" :type="item.severity === 'high' ? 'danger' : 'warning'">{{ item.rule_name }}</el-tag>
            {{ item.detail || item.sample_no }} · {{ item.purpose }} 输入
          </p>
          <div class="owner-line">
            <span>负责人 <b>{{ item.assignee || '待分派' }}</b></span>
            <span v-if="item.due_date" :class="{late: item.overdue}">截止 {{ item.due_date }}</span>
            <span v-if="item.decision">结论 <b>{{ decisions[item.decision] }}</b></span>
          </div>
          <div class="actions">
            <template v-if="canManage">
              <el-button v-if="item.status === 'closed'" @click="openAction('reopen')">重新打开</el-button>
              <template v-else>
                <el-button :type="item.review_id ? 'default' : 'primary'" @click="openAction('assign')">
                  {{ item.review_id ? '调整分派' : '分派复核' }}
                </el-button>
                <template v-if="item.review_id">
                  <el-button v-if="detail.candidates.length" @click="openAction('link')">
                    {{ item.comparison_id ? '更换对照' : '关联对照' }}
                  </el-button>
                  <el-button v-if="canRerun && !item.comparison_id" @click="openAction('rerun')">登记复跑</el-button>
                  <el-button @click="openAction('comment')">写批注</el-button>
                  <el-button v-if="canClose" type="primary" @click="openAction('close')">结案</el-button>
                </template>
              </template>
            </template>
            <el-button :loading="explaining" @click="explain">
              <Glyph name="ai" :size="15"/> 解读影响
            </el-button>
          </div>
          <div v-if="explanation" class="explanation">
            <b>{{ explanation.mode === 'deepseek' ? 'AI 解读' : explanation.mode === 'fallback' ? '模型暂不可用 · 本地解读' : '本地规则解读' }}</b>
            <p>{{ explanation.summary }}</p>
            <ul><li v-for="fact in explanation.facts" :key="fact">{{ fact }}</li></ul>
          </div>

          <el-tabs v-model="tab">
            <el-tab-pane label="样本证据" name="sample">
              <div class="pair">
                <div>
                  <span>原始快照</span>
                  <router-link :to="`/versions/${item.version_id}/issues`">{{ item.version_no }} ↗</router-link>
                  <p>异常 #{{ item.issue_id }} · {{ item.sample_no }}</p>
                </div>
                <Glyph name="arrow" />
                <div>
                  <span>修复快照</span>
                  <router-link :to="`/versions/${item.target_id}/issues`">{{ item.target_no }} ↗</router-link>
                  <p>{{ item.still_open ? '仍有未解决异常' : item.run_id ? '质检批次 #' + item.run_id : '暂无质检批次' }}</p>
                </div>
              </div>
              <p class="repair">修复 #{{ item.repair_id }} · {{ item.repair_detail || '未填写修复说明' }}</p>
              <el-alert v-if="!detail.sample.source_present || !detail.sample.target_present" type="warning"
                        title="部分版本未找到该样本，请核对样本编号。" :closable="false" />
              <table>
                <thead><tr><th>字段</th><th>原始值</th><th>修复后</th></tr></thead>
                <tbody>
                  <tr v-for="field in detail.sample.fields" :key="field.field" :class="{changed:field.changed}">
                    <td>{{ fieldNames[field.field] }}</td>
                    <td>{{ format(field.before) }}</td><td>{{ format(field.after) }}</td>
                  </tr>
                </tbody>
              </table>
            </el-tab-pane>
            <el-tab-pane label="复跑对照" name="metrics">
              <p v-if="!item.comparison_id" class="repair">
                当前有 {{ detail.candidates.length }} 个输入匹配的对照实验。分派后可关联已有实验或登记复跑。
              </p>
              <template v-else>
                <h4>对照实验 #{{ item.comparison_id }} · {{ comparison?.name }}</h4>
                <p class="repair">差值取对照值减去原实验值，仅匹配同名指标与相同数据划分。</p>
                <table v-if="detail.metrics.length">
                  <thead><tr><th>指标</th><th>划分</th><th>原实验</th><th>对照</th><th>差值</th></tr></thead>
                  <tbody>
                    <tr v-for="metric in detail.metrics" :key="metric.metric_name + metric.split">
                      <td>{{ metric.metric_name }}</td><td>{{ metric.split }}</td>
                      <td>{{ metric.original.toFixed(4) }}</td><td>{{ metric.revised.toFixed(4) }}</td>
                      <td><b>{{ metric.delta > 0 ? '+' : '' }}{{ metric.delta.toFixed(4) }}</b></td>
                    </tr>
                  </tbody>
                </table>
                <el-empty v-else description="暂无同口径指标" :image-size="65"/>
                <h4 class="checks-heading">实验条件核对</h4>
                <p v-if="detail.config_checks.some(c => c.state !== '一致')" class="repair">
                  配置有变化或缺失。解释指标差异时，请同时考虑这些因素。
                </p>
                <table>
                  <thead><tr><th>条件</th><th>原实验</th><th>对照实验</th><th>核对</th></tr></thead>
                  <tbody>
                    <tr v-for="check in detail.config_checks" :key="check.field">
                      <td>{{ check.field }}</td>
                      <td>{{ format(check.before) }}</td>
                      <td>{{ format(check.after) }}</td>
                      <td>{{ check.state }}</td>
                    </tr>
                  </tbody>
                </table>
                <div class="actions">
                  <el-button v-if="comparison?.status === 'running' && canRerun" type="primary"
                    @click="$router.push({path:'/experiments', query:{id:item.comparison_id,metrics:1}})">录入实测指标</el-button>
                  <el-button v-if="detail.metrics.length"
                    @click="$router.push({path:'/experiments/compare',query:{a:item.experiment_id,b:item.comparison_id}})">查看对比图</el-button>
                </div>
              </template>
            </el-tab-pane>
            <el-tab-pane :label="`处理记录 · ${detail.events.length}`" name="history">
              <el-empty v-if="!detail.events.length" description="分派后可查看处理记录" :image-size="65"/>
              <article v-for="event in detail.events" :key="event.revision" class="event">
                <strong>{{ actionNames[event.action] }}</strong> · {{ event.operator }}
                <small>{{ event.created_at.replace('T', ' ') }}</small>
                <p>{{ event.note }}</p>
                <small>负责人 #{{ event.evidence.assignee_id }} · {{ labels[event.evidence.status] }}
                  {{ decisions[event.evidence.decision] || '' }}
                  {{ event.evidence.comparison_id ? ' · 对照 #' + event.evidence.comparison_id : '' }}
                  {{ event.evidence.due_date ? ' · 截止 ' + event.evidence.due_date : '' }}
                </small>
                <details v-if="event.evidence.metrics.length">
                  <summary>结案时的指标快照</summary>
                  <p v-for="m in event.evidence.metrics" :key="m.metric_name + m.split">
                    {{ m.split }} / {{ m.metric_name }}　{{ m.original }} → {{ m.revised }}
                  </p>
                </details>
              </article>
            </el-tab-pane>
          </el-tabs>
          <footer>
            <el-button link type="primary" @click="downloadExperiment(item.experiment_id)">原实验复现包 ↓</el-button>
            <el-button v-if="item.comparison_id" link type="primary" @click="downloadExperiment(item.comparison_id)">对照复现包 ↓</el-button>
          </footer>
        </template>
        <el-empty v-else-if="!reading && !readError" description="选择复核任务查看证据" />
      </section>
    </div>
    <el-dialog v-model="editing" :title="actionNames[form.action]" width="min(480px, 92vw)" :close-on-click-modal="false">
      <el-form v-if="item" label-position="top">
        <template v-if="form.action === 'assign'">
          <el-form-item label="复核人">
            <el-select v-model="form.assignee_id">
              <el-option v-for="m in detail.members" :key="m.user_id" :value="m.user_id"
                         :label="`${m.display_name} · ${m.role}`"/>
            </el-select>
          </el-form-item>
          <el-form-item label="截止日期（选填）">
            <input type="date" v-model="form.due_date"/>
          </el-form-item>
        </template>
        <el-form-item v-if="form.action === 'link'" label="使用修复版本且其余输入与用途一致的实验">
          <el-select v-model="form.comparison_id" placeholder="选择对照实验">
            <el-option v-for="c in detail.candidates" :key="c.experiment_id" :value="c.experiment_id"
                       :label="`#${c.experiment_id} · ${c.name} (${c.status})`" />
          </el-select>
        </el-form-item>
        <p v-if="form.action === 'rerun'" class="repair">
          将复制实验 #{{ item.experiment_id }} 的配置，把 {{ item.purpose }} 输入从 {{ item.version_no }}
          换为 {{ item.target_no }}，创建待录入指标的实验。请在原训练环境运行后填写结果。
        </p>
        <el-form-item v-if="form.action === 'close'" label="处理结论">
          <el-select v-model="form.decision" placeholder="选择处理结论">
            <el-option v-for="(label, key) in decisions" :key="key" :value="key" :label="label"
                       :disabled="key === 'confirmed' && (!detail.metrics.length || !!item.still_open || !item.target_has_sample)"/>
          </el-select>
          <small>完成对照需有同口径指标，且修复版本包含目标样本并无未解决的异常。</small>
        </el-form-item>
        <el-form-item :label="needNote ? '处理依据（必填）' : '备注（选填）'">
          <el-input v-model="form.note" type="textarea" :rows="3" maxlength="500" show-word-limit/>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="editing = false" :disabled="saving">取消</el-button>
        <el-button type="primary" @click="save" :loading="saving" :disabled="incomplete">确认</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import Glyph from '../components/Glyph.vue'
import api, { errorMessage } from '../api'
import { ElMessage } from '../plugins/services'
import { useUserStore } from '../stores/user'
import { downloadExperiment } from '../utils/experimentPackage'

const labels = { pending: '待分派', reviewing: '复核中', comparing: '对照中', closed: '已结案' }
const decisions = { confirmed: '已完成对照', excluded: '排除影响' }
const fieldNames = { label: '标签', numeric_value: '数值', is_valid: '有效性', image_path: '图像路径', bbox_json: '标注框' }
const actionNames = {
  assign: '分派复核', comment: '补充批注', link: '关联对照实验',
  rerun: '登记复跑实验', close: '复核结案', reopen: '重新打开',
}
const route = useRoute()
const router = useRouter()
const targetVersion = computed(() => Number(route.query.target) || undefined)
const account = useUserStore()
const items = ref([])
const counts = ref({})
const total = ref(0)
const page = ref(1)
const pageSize = 12
const filter = ref('')
const search = ref('')
const mine = ref(false)
const overdue = ref(false)
const loading = ref(false)
const listError = ref('')
const reading = ref(false)
const readError = ref('')
const selected = ref('')
const detail = ref(null)
const item = computed(() => detail.value?.item)
const tab = ref('sample')
const explanation = ref(null)
const explaining = ref(false)
const editing = ref(false)
const saving = ref(false)
const form = ref({})
const canManage = computed(() => ['reviewer', 'editor', 'owner'].includes(item.value?.my_role))
const canRerun = computed(() => ['editor', 'owner'].includes(item.value?.my_role))
const canClose = computed(() => item.value?.my_role === 'owner' || item.value?.assignee_id === account.userInfo?.user_id)
const comparison = computed(() => detail.value?.candidates.find(c => c.experiment_id === item.value.comparison_id))

const keyOf = entry => entry.experiment_id + '/' + entry.repair_id
function format(value) {
  if (value == null) return '空值'
  return typeof value === 'object' ? JSON.stringify(value) : String(value)
}

let queueRequest = 0
let detailRequest = 0

async function refresh(prefer = selected.value) {
  const seq = ++queueRequest
  loading.value = true
  listError.value = ''
  try {
    const params = {
      status: filter.value || undefined, mine: mine.value, overdue: overdue.value,
      page: page.value, size: pageSize, search: search.value, target_version_id: targetVersion.value,
    }
    const { data } = await api.get('/reviews', { params })
    if (seq !== queueRequest) return
    const result = data.data
    if (page.value > 1 && !result.items.length) {
      page.value = Math.max(1, Math.ceil(result.total / pageSize))
      return refresh(prefer)
    }
    items.value = result.items
    counts.value = result.counts
    total.value = result.total
    const entry = result.items.find(entry => keyOf(entry) === prefer) || result.items[0]
    await select(entry)
  } catch (error) {
    if (seq === queueRequest) listError.value = errorMessage(error, '读取复核队列失败')
  } finally {
    if (seq === queueRequest) loading.value = false
  }
}

async function select(entry) {
  const seq = ++detailRequest
  const key = entry ? keyOf(entry) : ''
  if (selected.value !== key) tab.value = 'sample'
  selected.value = key
  detail.value = null
  readError.value = ''
  explanation.value = null
  explaining.value = false
  reading.value = Boolean(key)
  if (!key) return
  try {
    const { data } = await api.get('/reviews/' + key)
    if (seq === detailRequest) detail.value = data.data
  } catch (error) {
    if (seq === detailRequest) readError.value = errorMessage(error)
  } finally {
    if (seq === detailRequest) reading.value = false
  }
}

async function explain() {
  const seq = detailRequest
  explaining.value = true
  try {
    const { data } = await api.post('/reviews/' + selected.value + '/explain')
    if (seq !== detailRequest) return
    if (data.data.revision !== item.value.revision) {
      ElMessage.warning('记录已变动，请刷新再解读')
      return
    }
    explanation.value = data.data
  } catch (error) {
    if (seq === detailRequest) ElMessage.error(errorMessage(error))
  } finally {
    if (seq === detailRequest) explaining.value = false
  }
}

const needNote = computed(() => ['comment', 'close', 'reopen'].includes(form.value.action))
const incomplete = computed(() => {
  const f = form.value
  return (needNote.value && !f.note.trim()) || (f.action === 'assign' && !f.assignee_id)
    || (f.action === 'link' && !f.comparison_id) || (f.action === 'close' && !f.decision)
})

function openAction(action) {
  form.value = { action, revision: item.value.revision, note: '' }
  if (action === 'assign') {
    form.value.assignee_id = item.value.assignee_id
    form.value.due_date = item.value.due_date || ''
  }
  editing.value = true
}

async function save() {
  if (saving.value || incomplete.value) return
  saving.value = true
  const key = selected.value
  try {
    const payload = { ...form.value, due_date: form.value.due_date || null }
    await api.post('/reviews/' + key + '/actions', payload)
    editing.value = false
    ElMessage.success('已保存复核记录')
    tab.value = ['rerun', 'link'].includes(payload.action) ? 'metrics' : 'history'
    await refresh(key)
  } catch (error) {
    ElMessage.error(errorMessage(error))
    if (error.response?.status === 409) {
      editing.value = false
      await refresh(key)
    }
  } finally {
    saving.value = false
  }
}

function reload() {
  page.value = 1
  return refresh()
}
function chooseStatus(key) {
  filter.value = filter.value === key ? '' : key
  reload()
}
function move(step) {
  page.value += step
  refresh()
}
function clearTarget() {
  const { target, ...query } = route.query
  router.replace({ query })
}
function reset() {
  search.value = filter.value = ''
  mine.value = overdue.value = false
  if (targetVersion.value) clearTarget()
  else reload()
}

watch(() => route.query, async query => {
  page.value = 1
  const experiment_id = Number(query.experiment)
  const repair_id = Number(query.repair)
  await refresh()
  if (experiment_id && repair_id && selected.value !== experiment_id + '/' + repair_id) {
    await select({ experiment_id, repair_id })
  }
}, { immediate: true })
</script>

<style scoped>
.review-workspace { --panel: var(--rdg-surface, white); color: var(--rdg-text); }
.heading, .toolbar, .queue-title, .entry-header, .owner, .actions, .pager, .owner-line, .meta {
  display:flex; align-items:center; gap:12px; flex-wrap:wrap;
}
.heading, .queue-title, .entry-header, .owner, .pager, .meta { justify-content: space-between; }
.heading p, small, .meta, .owner-line, .repair, .queue-title span, .entry, .event small {
  color:var(--rdg-text-muted); font-size:13px; line-height:1.65;
}
.heading p { margin-top:4px; }
.heading :deep(.el-button span), .actions :deep(.el-button span) { gap:6px; }
.summary { display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:14px; margin:20px 0; }
.pending { --stage:#b46917; --wash:#fdf0db; }
.reviewing { --stage:#2761b3; --wash:#e7effe; }
.comparing { --stage:#7045ab; --wash:#f0e9fc; }
.closed { --stage:#087961; --wash:#dcf5ed; }
.summary button, .queue, .inspector {
  background: var(--panel); border:1px solid var(--rdg-border); border-radius:14px;
}
.summary button { padding:16px 18px; display:flex; align-items:center; gap:10px; }
.summary i { width:9px; height:9px; background:var(--stage); border-radius:50%; }
.summary strong { margin-left:auto; font-size:25px; line-height:1.25; }
.summary button:hover, .summary button.selected { border-color:var(--stage); }
.summary button.selected { box-shadow:inset 0 -3px 0 var(--stage); }
.toolbar { margin-bottom:16px; }
.toolbar .el-input { width:min(315px,100%); }
.toolbar .el-checkbox { margin-right:8px; }
.split-view { display:grid; grid-template-columns:minmax(230px, 28%) minmax(0,1fr); gap:16px; align-items:start; }
.queue { overflow:auto; max-height:82vh; }
.queue-title { padding:15px 18px; }
.entry { display:grid; text-align:left; gap:5px; width:100%; padding:16px 18px; border-top:1px solid var(--rdg-border); overflow-wrap:anywhere; }
.entry.active, .entry:hover { background:var(--rdg-primary-soft); }
.entry.active { box-shadow:inset 3px 0 var(--rdg-primary); }
.entry strong, .entry b { color:var(--rdg-text); }
.entry strong { font-size:15px; }
.stage { padding:2px 9px; font-weight:600; font-size:12px; color:var(--stage); background:var(--wash); border-radius:6px; }
.owner { margin-top:6px; font-size:12px; }
.late { color:var(--rdg-danger); }
.pager { padding:12px; }
.inspector { padding:22px 24px; min-width:0; min-height:340px; overflow-wrap:anywhere; }
.inspector h3 { font-size:21px; margin:8px 0; }
.issue { margin:10px 0; }
.owner-line { margin:10px 0; }
.actions { gap:8px; margin:16px 0; }
.actions .el-button, .toolbar .el-button { margin:0; }
.explanation { background:var(--rdg-primary-soft); border-radius:10px; padding:16px 18px; margin:16px 0; line-height:1.7; }
.explanation ul { margin:8px 0 0 18px; font-size:13px; }
.pair { display:grid; grid-template-columns:1fr auto 1fr; gap:12px; align-items:center; }
.pair div { border-radius:10px; padding:12px 16px; background:var(--rdg-surface-muted); }
.pair p { font-size:13px; margin-top:6px; }
.pair a { color:var(--rdg-primary); font-weight:600; margin-left:10px; }
.checks-heading { margin:22px 0 8px; }
.repair { padding:12px 0; }
table { width:100%; border-collapse:collapse; table-layout:fixed; font-size:13px; }
th, td { text-align:left; padding:10px; border-bottom:1px solid var(--rdg-border); }
th { color:var(--rdg-text-muted); }
tr.changed { background:var(--rdg-primary-soft); }
tr.changed td:last-child { font-weight:600; color:var(--rdg-primary); }
.event { padding:12px 0; border-bottom:1px solid var(--rdg-border); }
.event small { display:block; }
.event p { white-space:pre-wrap; margin:6px 0; }
.event summary { cursor:pointer; color:var(--rdg-primary); }
footer { margin-top:18px; }
input[type=date] { border:1px solid var(--rdg-border); padding:6px 10px; width:100%; border-radius:6px; }
@media(max-width:980px) {
  .summary { grid-template-columns:repeat(2,minmax(0,1fr)); gap:8px; }
  .summary button { padding:12px; }
  .split-view { grid-template-columns:1fr; }
  .queue { max-height:315px; }
  .inspector { padding:14px; }
  .pair { gap:6px; }
  .pair div { padding:8px; }
  th, td { padding:6px 4px; }
}
</style>
