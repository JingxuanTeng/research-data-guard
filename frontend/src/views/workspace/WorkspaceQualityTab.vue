<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import api, { errorMessage } from '../../api'
import { ElMessage, ElMessageBox } from '../../plugins/services'
import echarts from '../../utils/echarts'

const props = defineProps({
  dataset: { type: Object, required: true },
  versions: { type: Array, default: () => [] },
  versionId: { type: Number, default: null },
  refreshSeq: { type: Number, default: 0 },
})

const emit = defineEmits(['refresh-versions', 'switch-tab', 'trace-issue', 'inspect-sample'])

const RULE_TYPES = [
  { key: 'required', label: '必填' },
  { key: 'unique', label: '唯一' },
  { key: 'range', label: '数值范围' },
  { key: 'enum', label: '枚举' },
  { key: 'format', label: '格式' },
  { key: 'json_format', label: 'JSON格式' },
  { key: 'class_imbalance', label: '类别不平衡' },
  { key: 'referential_integrity', label: '引用完整性' },
]

const loading = ref(false)
const checking = ref(false)
const aiLoading = ref(false)
const publishing = ref(false)

// 结构化体检数据
const scoreInfo = ref({ score: null, sample_total: null, distinct_issue_samples: null, issue_count: null })
const structuredIssues = ref([])
const scoreRows = ref([])
const aiResult = ref(null)

// 非结构化（图像/文本/近重复）异常数据
const unstructuredSummary = ref({
  total_assets: 0,
  images: 0,
  texts: 0,
  total_issues: 0,
  open_count: 0,
  waived_count: 0,
  repaired_count: 0,
  image_open: 0,
  text_open: 0,
})
const unstructuredIssues = ref([])

// 统一明细筛选
const modalityFilter = ref('') // '' | 'structured' | 'image' | 'text'
const severityFilter = ref('')
const statusFilter = ref('')
const selectedOpen = ref([])

// 结构化单条修复弹窗
const repairDialog = ref(false)
const repairing = ref(false)
const activeIssue = ref(null)
const repairForm = ref({ new_version_no: '', field_name: 'label', new_value: '', repair_detail: '' })

// 结构化批量修复弹窗
const batchVisible = ref(false)
const batchLoading = ref(false)
const batchForm = ref({ new_version_no: '', field_name: 'label', new_value: '', repair_detail: '' })

// 非结构化修复弹窗（标注框修正 / PII 自动脱敏 / 文本编辑）
const uRepairDialog = ref(false)
const uRepairing = ref(false)
const activeUnstructured = ref(null)
const uRepairForm = ref({
  x: 0,
  y: 0,
  w: 100,
  h: 100,
  content: '',
  repair_note: '',
})

const gaugeRef = ref(null)
const radarRef = ref(null)
let gaugeChart = null
let radarChart = null

const currentVersion = computed(
  () => props.versions.find((v) => Number(v.version_id) === Number(props.versionId)) || null,
)
const isDraft = computed(() => currentVersion.value?.status === 'draft')

// 合并结构化 + 非结构化异常，统一展平为同构行
const unifiedIssues = computed(() => {
  const sRows = structuredIssues.value.map((i) => ({
    issue_uid: `s:${i.issue_id}`,
    source: 'structured',
    modality: 'structured',
    issue_id: i.issue_id,
    version_id: i.version_id,
    sample_no: i.sample_no || `规则#${i.rule_id}`,
    title: '',
    rule_label: '结构化规则',
    severity: i.severity,
    status: i.status,
    detail: i.detail,
    metrics_text: `MySQL 规则 #${i.rule_id} · 版本 ${currentVersion.value?.version_no || ''}`,
    detected_at: i.detected_at,
    raw: i,
  }))
  const uRows = unstructuredIssues.value.map((u) => ({
    ...u,
    raw: u,
  }))
  return [...sRows, ...uRows]
})

const modalityCounts = computed(() => ({
  all: unifiedIssues.value.length,
  structured: unifiedIssues.value.filter((x) => x.modality === 'structured').length,
  image: unifiedIssues.value.filter((x) => x.modality === 'image').length,
  text: unifiedIssues.value.filter((x) => x.modality === 'text').length,
}))

const filteredIssues = computed(() =>
  unifiedIssues.value.filter((i) => {
    if (modalityFilter.value && i.modality !== modalityFilter.value) return false
    if (severityFilter.value && i.severity !== severityFilter.value) return false
    if (statusFilter.value && i.status !== statusFilter.value) return false
    return true
  }),
)

const openCount = computed(() => structuredIssues.value.filter((i) => i.status === 'open').length)
const unstructuredOpenCount = computed(() => Number(unstructuredSummary.value.open_count || 0))

const scoreColor = computed(() => {
  const n = Number(scoreInfo.value.score)
  if (!Number.isFinite(n)) return '#19342e'
  if (n >= 95) return '#169e80'
  if (n >= 80) return '#de8b31'
  return '#df6560'
})

const latestBreakdown = computed(() => {
  const rows = scoreRows.value.filter((r) => r.run_id != null)
  if (!rows.length) return null
  const sorted = rows.slice().sort((a, b) => Number(b.run_id) - Number(a.run_id))
  let bd = sorted[0].rule_breakdown
  if (typeof bd === 'string') {
    try {
      bd = JSON.parse(bd)
    } catch {
      return null
    }
  }
  return bd && typeof bd === 'object' ? bd : null
})

const radarValues = computed(() => {
  const bd = latestBreakdown.value || {}
  return RULE_TYPES.map((r) => Number(bd[r.key] || 0))
})

const formatDate = (d) => (d ? new Date(String(d).replace(' ', 'T')).toLocaleString('zh-CN') : '-')
const formatScore = (v) => (v == null ? '—' : Number(v).toFixed(2))
const severityTag = (s) => (s === 'high' ? 'danger' : s === 'medium' ? 'warning' : 'info')
const severityLabel = (s) => ({ high: '高', medium: '中', low: '低' })[s] || s
const statusTag = (s) => (s === 'open' ? 'danger' : s === 'repaired' ? 'success' : 'info')
const statusLabel = (s) => ({ open: '待处理', repaired: '已修复', waived: '已豁免' })[s] || s
const modalityLabel = (m) => ({ structured: '结构化', image: '图像', text: '文本' })[m] || m
const modalityTag = (m) => (m === 'image' ? 'success' : m === 'text' ? 'warning' : 'info')

const uBboxOutOfBounds = computed(() => {
  const u = activeUnstructured.value
  if (!u || u.modality !== 'image' || !u.width || !u.height) return false
  const { x, y, w, h } = uRepairForm.value
  return x < 0 || y < 0 || w <= 0 || h <= 0 || x + w > u.width || y + h > u.height
})

function suggestNextVersionNo() {
  const nos = props.versions.map((v) => v.version_no)
  const base = currentVersion.value?.version_no || 'V1.0'
  const m = /^V(\d+)\.(\d+)$/.exec(base)
  let major = m ? Number(m[1]) : 1
  let minor = m ? Number(m[2]) + 1 : 1
  while (nos.includes(`V${major}.${minor}`)) minor += 1
  return `V${major}.${minor}`
}

function guessField(issue) {
  const d = issue?.detail || ''
  if (d.includes('numeric_value')) return 'numeric_value'
  if (d.includes('bbox_json')) return 'bbox_json'
  if (d.includes('image_path')) return 'image_path'
  if (d.includes('sample_no')) return 'sample_no'
  return 'label'
}

async function renderCharts() {
  if (gaugeRef.value) {
    if (!gaugeChart) gaugeChart = echarts.init(gaugeRef.value)
    const val = scoreInfo.value.score == null ? 0 : Number(scoreInfo.value.score)
    gaugeChart.setOption({
      series: [{
        type: 'gauge',
        min: 0,
        max: 100,
        startAngle: 205,
        endAngle: -25,
        radius: '92%',
        progress: { show: true, width: 12, itemStyle: { color: scoreColor.value } },
        axisLine: { lineStyle: { width: 12, color: [[1, '#ebf1ef']] } },
        pointer: { show: false },
        axisTick: { show: false },
        splitLine: { show: false },
        axisLabel: { show: false },
        detail: {
          valueAnimation: true,
          fontSize: 28,
          fontWeight: 700,
          color: scoreColor.value,
          offsetCenter: [0, '8%'],
          formatter: () => (scoreInfo.value.score == null ? '—' : `${val.toFixed(1)}`),
        },
        title: { show: true, offsetCenter: [0, '42%'], fontSize: 12, color: '#6b7d79' },
        data: [{ value: val, name: '版本质量分' }],
      }],
    })
  }
  if (radarRef.value) {
    if (!radarChart) radarChart = echarts.init(radarRef.value)
    const vals = radarValues.value
    const maxVal = Math.max(3, ...vals)
    radarChart.setOption({
      tooltip: {},
      radar: {
        radius: '64%',
        indicator: RULE_TYPES.map((r) => ({ name: r.label, max: maxVal })),
      },
      series: [{
        type: 'radar',
        data: [{
          value: vals,
          name: '规则命中次数',
          areaStyle: { color: 'rgba(7, 129, 107, 0.18)' },
          lineStyle: { color: '#07816b', width: 2 },
          itemStyle: { color: '#07816b' },
        }],
      }],
    })
  }
}

async function loadUnstructuredIssues() {
  if (!props.dataset?.dataset_id) return
  try {
    const uRes = await api.get(`/vectors/datasets/${props.dataset.dataset_id}/issues`)
    const d = uRes.data.data || {}
    unstructuredSummary.value = d.summary || {
      total_assets: 0, images: 0, texts: 0, total_issues: 0, open_count: 0,
      waived_count: 0, repaired_count: 0, image_open: 0, text_open: 0,
    }
    unstructuredIssues.value = d.items || []
  } catch {
    unstructuredIssues.value = []
  }
}

async function loadData() {
  aiResult.value = null
  selectedOpen.value = []
  loading.value = true
  try {
    const tasks = [loadUnstructuredIssues()]
    if (props.versionId) {
      tasks.push(
        Promise.all([
          api.get(`/versions/${props.versionId}/quality-score`),
          api.get(`/issues/version/${props.versionId}`),
          api.get('/stats/quality-score', { params: { version_id: props.versionId } }),
        ]).then(([sRes, iRes, rRes]) => {
          scoreInfo.value = sRes.data.data || {}
          structuredIssues.value = iRes.data.data || []
          scoreRows.value = rRes.data.data || []
        }),
      )
    } else {
      scoreInfo.value = { score: null, sample_total: null, distinct_issue_samples: null, issue_count: null }
      structuredIssues.value = []
      scoreRows.value = []
    }
    await Promise.all(tasks)
    if (props.versionId) {
      await nextTick()
      await renderCharts()
    }
  } catch (e) {
    ElMessage.error(errorMessage(e, '加载质检体检数据失败'))
  } finally {
    loading.value = false
  }
}

async function runQualityCheck() {
  if (!props.versionId || !isDraft.value) return
  checking.value = true
  try {
    const res = await api.post(`/imports/${props.dataset.dataset_id}/quality-check/${props.versionId}`)
    const d = res.data.data
    ElMessage.success(`质检完成：质量分 ${d.score ?? '-'}，检出 ${d.issues?.length ?? 0} 条结构化异常，已同步刷新非结构化告警`)
    emit('refresh-versions', props.versionId)
    await loadData()
  } catch (e) {
    ElMessage.error(errorMessage(e, '执行质检失败'))
  } finally {
    checking.value = false
  }
}

async function generateAi() {
  if (!props.versionId) return
  aiLoading.value = true
  try {
    const res = await api.post('/ai/quality-report', { version_id: props.versionId })
    aiResult.value = res.data.data
  } catch (e) {
    ElMessage.error(errorMessage(e, '生成 AI 诊断失败'))
  } finally {
    aiLoading.value = false
  }
}

function openSingleRepair(row) {
  activeIssue.value = row.raw || row
  repairForm.value = {
    new_version_no: suggestNextVersionNo(),
    field_name: guessField(activeIssue.value),
    new_value: '',
    repair_detail: `修复样本 ${activeIssue.value.sample_no} 异常 #${activeIssue.value.issue_id}`,
  }
  repairDialog.value = true
}

async function submitSingleRepair() {
  if (!activeIssue.value) return
  if (!/^V\d+\.\d+$/.test(repairForm.value.new_version_no.trim())) {
    return ElMessage.warning('新版本号格式应为 V1.3 这样的形式')
  }
  if (!repairForm.value.new_value.trim()) {
    return ElMessage.warning('请填写修复后的新值')
  }
  repairing.value = true
  try {
    const res = await api.post('/repairs', {
      issue_id: activeIssue.value.issue_id,
      sample_no: activeIssue.value.sample_no,
      field_name: repairForm.value.field_name,
      new_value: repairForm.value.new_value.trim(),
      new_version_no: repairForm.value.new_version_no.trim(),
      repair_detail: repairForm.value.repair_detail || null,
    })
    const newVer = res.data.data.new_version
    repairDialog.value = false
    ElMessage.success(`修复成功，已自动生成新版本 ${newVer.version_no} 并完成复检`)
    emit('refresh-versions', newVer.version_id)
  } catch (e) {
    ElMessage.error(errorMessage(e, '修复失败'))
  } finally {
    repairing.value = false
  }
}

function openBatchRepair() {
  batchForm.value = {
    new_version_no: suggestNextVersionNo(),
    field_name: selectedOpen.value.every((i) => i.detail?.includes('numeric_value')) ? 'numeric_value' : 'label',
    new_value: '',
    repair_detail: '',
  }
  batchVisible.value = true
}

async function submitBatchRepair() {
  if (!/^V\d+\.\d+$/.test(batchForm.value.new_version_no.trim())) {
    return ElMessage.warning('新版本号格式应为 V1.3 这样的形式')
  }
  if (!batchForm.value.new_value.trim()) {
    return ElMessage.warning('请填写修复后的新值')
  }
  batchLoading.value = true
  try {
    const res = await api.post('/repairs/batch', {
      new_version_no: batchForm.value.new_version_no.trim(),
      repair_detail: batchForm.value.repair_detail || null,
      items: selectedOpen.value.map((i) => ({
        issue_id: i.issue_id,
        field_name: batchForm.value.field_name,
        new_value: batchForm.value.new_value.trim(),
      })),
    })
    const d = res.data.data
    batchVisible.value = false
    selectedOpen.value = []
    ElMessage.success(`已批量修复 ${d.repaired_count} 条异常，生成版本 ${d.new_version.version_no}`)
    emit('refresh-versions', d.new_version.version_id)
  } catch (e) {
    ElMessage.error(errorMessage(e, '批量修复失败'))
  } finally {
    batchLoading.value = false
  }
}

async function waiveStructuredIssue(row) {
  try {
    const { value } = await ElMessageBox.prompt(
      `确认豁免结构化样本 ${row.sample_no} 的异常 #${row.issue_id}？请填写豁免原因（需审核员及以上权限）：`,
      '豁免异常',
      { inputPlaceholder: '如：经人工复核该样本符合业务预期', confirmButtonText: '确认豁免', cancelButtonText: '取消' },
    )
    if (!value || !value.trim()) return ElMessage.warning('请填写豁免原因')
    await api.post(`/issues/${row.issue_id}/waive`, null, { params: { reason: value.trim() } })
    ElMessage.success('异常已豁免')
    emit('refresh-versions', props.versionId)
    await loadData()
  } catch (e) {
    if (e !== 'cancel' && e !== 'close') {
      ElMessage.error(errorMessage(e, '豁免失败'))
    }
  }
}

// ---------------- 非结构化修复 / 脱敏 / 豁免 / 去重 ----------------
function openUnstructuredRepair(row) {
  activeUnstructured.value = row
  const b = row.bbox || { x: 0, y: 0, w: Math.min(100, row.width || 100), h: Math.min(100, row.height || 100) }
  uRepairForm.value = {
    x: Number(b.x ?? 0),
    y: Number(b.y ?? 0),
    w: Number(b.w ?? 100),
    h: Number(b.h ?? 100),
    content: row.text_preview || '',
    repair_note: '',
  }
  uRepairDialog.value = true
}

function clampBboxInForm() {
  const u = activeUnstructured.value
  if (!u || !u.width || !u.height) return
  const nx = Math.max(0, Math.min(Math.round(Number(uRepairForm.value.x || 0)), u.width - 1))
  const ny = Math.max(0, Math.min(Math.round(Number(uRepairForm.value.y || 0)), u.height - 1))
  const nw = Math.max(1, Math.min(Math.round(Number(uRepairForm.value.w || 1)), u.width - nx))
  const nh = Math.max(1, Math.min(Math.round(Number(uRepairForm.value.h || 1)), u.height - ny))
  uRepairForm.value.x = nx
  uRepairForm.value.y = ny
  uRepairForm.value.w = nw
  uRepairForm.value.h = nh
}

function previewRedactPii() {
  let t = uRepairForm.value.content || ''
  t = t.replace(/(?<!\d)1[3-9]\d{9}(?!\d)/g, (m) => `${m.slice(0, 3)}****${m.slice(-4)}`)
  t = t.replace(/(?<!\d)\d{17}[\dXx](?!\d)/g, (m) => `${m.slice(0, 6)}********${m.slice(-4)}`)
  t = t.replace(/[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g, '[已脱敏邮箱]')
  uRepairForm.value.content = t
}

async function submitUnstructuredRepair(autoRedact = false) {
  const u = activeUnstructured.value
  if (!u) return
  uRepairing.value = true
  try {
    const payload = { repair_note: uRepairForm.value.repair_note.trim() }
    if (u.modality === 'image') {
      payload.bbox = {
        x: Number(uRepairForm.value.x),
        y: Number(uRepairForm.value.y),
        w: Number(uRepairForm.value.w),
        h: Number(uRepairForm.value.h),
      }
    } else {
      payload.content = uRepairForm.value.content
      payload.redact_pii = autoRedact
    }
    const res = await api.post(
      `/vectors/datasets/${props.dataset.dataset_id}/assets/${encodeURIComponent(u.asset_id)}/repair`,
      payload,
    )
    const updated = res.data.data
    uRepairDialog.value = false
    const left = updated?.issues?.length || 0
    if (left === 0) {
      ElMessage.success(`非结构化样本 ${u.sample_no} 已修复并通过复检，向量索引已同步更新`)
    } else {
      ElMessage.warning(`样本 ${u.sample_no} 已更新，当前仍余 ${left} 条其他告警`)
    }
    emit('refresh-versions', props.versionId)
    await loadData()
  } catch (e) {
    ElMessage.error(errorMessage(e, '修复非结构化样本失败'))
  } finally {
    uRepairing.value = false
  }
}

async function waiveUnstructuredIssue(row) {
  try {
    const { value } = await ElMessageBox.prompt(
      `确认豁免 ${modalityLabel(row.modality)} 样本 ${row.sample_no} 的「${row.rule_label}」告警？请填写豁免原因（需审核员及以上权限）：`,
      '豁免非结构化告警',
      { inputPlaceholder: '如：夜间低照度样本为业务必需负样本', confirmButtonText: '确认豁免', cancelButtonText: '取消' },
    )
    if (!value || !value.trim()) return ElMessage.warning('请填写豁免原因')
    await api.post(
      `/vectors/datasets/${props.dataset.dataset_id}/assets/${encodeURIComponent(row.asset_id)}/waive`,
      { code: row.waive_code || row.code, reason: value.trim() },
    )
    ElMessage.success('非结构化告警已豁免')
    emit('refresh-versions', props.versionId)
    await loadData()
  } catch (e) {
    if (e !== 'cancel' && e !== 'close') {
      ElMessage.error(errorMessage(e, '豁免失败'))
    }
  }
}

async function deleteDuplicatePeer(row) {
  if (!row.peer_asset_id) return
  try {
    await ElMessageBox.confirm(
      `确认从向量库移除近重复副本「${row.peer_sample_no}」以消除重复告警？不会影响 MySQL 关系表基线。`,
      '移除近重复副本',
      { type: 'warning', confirmButtonText: '确认删除副本', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  try {
    await api.delete(
      `/vectors/datasets/${props.dataset.dataset_id}/assets/${encodeURIComponent(row.peer_asset_id)}`,
    )
    ElMessage.success(`已移除近重复副本 ${row.peer_sample_no}`)
    emit('refresh-versions', props.versionId)
    await loadData()
  } catch (e) {
    ElMessage.error(errorMessage(e, '移除重复副本失败'))
  }
}

async function publishCurrent() {
  if (!props.versionId || !isDraft.value) return
  try {
    await ElMessageBox.confirm(
      `确认发布版本 ${currentVersion.value.version_no}？发布后快照将被数据库触发器锁定，不可再篡改。`,
      '发布版本',
      { type: 'warning', confirmButtonText: '确认发布', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  publishing.value = true
  try {
    await api.post(`/versions/${props.versionId}/publish`)
    ElMessage.success(`版本 ${currentVersion.value.version_no} 已发布并锁定`)
    emit('refresh-versions', props.versionId)
    await loadData()
  } catch (e) {
    ElMessage.error(errorMessage(e, '发布失败'))
  } finally {
    publishing.value = false
  }
}

function onSelectionChange(rows) {
  selectedOpen.value = rows.filter((r) => r.source === 'structured' && r.status === 'open')
}

function onResize() {
  gaugeChart?.resize()
  radarChart?.resize()
}

watch(
  () => [props.dataset?.dataset_id, props.versionId, props.refreshSeq],
  () => loadData(),
)

onMounted(() => {
  loadData()
  window.addEventListener('resize', onResize)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', onResize)
  gaugeChart?.dispose()
  radarChart?.dispose()
})
</script>

<template>
  <div class="wq-wrap">
    <!-- 尚无结构化版本时：提示可上传 CSV，但若存在图像/文本非结构化样本仍继续展示异常明细 -->
    <div v-if="!versionId && !unstructuredSummary.total_assets" class="wq-empty">
      <el-empty description="该数据集还没有导入任何 CSV 数据或图像/文本样本" :image-size="76" />
      <div class="wq-empty-btns">
        <el-button type="primary" @click="emit('switch-tab', 'import')">上传 CSV 开始首次体检</el-button>
        <el-button plain @click="emit('switch-tab', 'samples')">前往「样本与向量」上传图像/文本</el-button>
      </div>
    </div>

    <template v-else>
      <!-- 顶部行动条 -->
      <div class="wq-action-bar">
        <div class="wq-action-info">
          <el-alert
            v-if="!versionId"
            type="info"
            show-icon
            :closable="false"
            :title="`暂未导入结构化 CSV 版本；当前已检出 ${unstructuredOpenCount} 条图像/文本非结构化告警，可在下方直接处置。`"
          />
          <el-alert
            v-else-if="currentVersion && !isDraft"
            type="info"
            show-icon
            :closable="false"
            :title="`${currentVersion.version_no} 已锁定（${currentVersion.status === 'released' ? '已发布' : '已归档'}），结构化快照只读；${unstructuredOpenCount > 0 ? `另有 ${unstructuredOpenCount} 条图像/文本非结构化告警可在下方处置。` : '非结构化样本无待处理告警。'}`"
          />
          <el-alert
            v-else-if="openCount > 0"
            type="warning"
            show-icon
            :closable="false"
            :title="`当前草稿 ${currentVersion?.version_no || ''} 有 ${openCount} 条结构化待修异常（归零后可发布冻结）${unstructuredOpenCount > 0 ? `，另有 ${unstructuredOpenCount} 条图像/文本非结构化告警可同屏处置。` : '。'}`"
          />
          <el-alert
            v-else
            type="success"
            show-icon
            :closable="false"
            :title="`当前草稿 ${currentVersion?.version_no || ''} 结构化异常已归零，满足发布门禁！${unstructuredOpenCount > 0 ? `（提示：仍有 ${unstructuredOpenCount} 条图像/文本告警建议复核）` : ''}`"
          />
        </div>
        <div class="wq-action-btns">
          <el-button v-if="isDraft" type="primary" :loading="checking" @click="runQualityCheck">
            重新质检
          </el-button>
          <el-button
            v-if="isDraft && openCount === 0"
            type="success"
            :loading="publishing"
            @click="publishCurrent"
          >
            发布版本
          </el-button>
          <el-button v-if="versionId" plain :loading="aiLoading" @click="generateAi">
            生成 AI 建议
          </el-button>
          <el-button plain @click="emit('switch-tab', 'samples')">
            进入样本画廊
          </el-button>
        </div>
      </div>

      <!-- 4 项全模态核心指标 -->
      <el-row :gutter="14" class="wq-stats">
        <el-col :span="6">
          <div class="qr-stat wq-stat">
            <div class="stat-value" :style="{ color: scoreColor }">{{ formatScore(scoreInfo.score) }}</div>
            <div class="stat-label">结构化质量分</div>
            <div class="stat-sub">基于 8 类规则单一口径</div>
          </div>
        </el-col>
        <el-col :span="6">
          <div class="qr-stat wq-stat">
            <div class="stat-value">{{ (scoreInfo.sample_total ?? 0) + unstructuredSummary.total_assets }}</div>
            <div class="stat-label">全模态样本总量</div>
            <div class="stat-sub">
              结构化 {{ scoreInfo.sample_total ?? 0 }} · 图像 {{ unstructuredSummary.images }} · 文本 {{ unstructuredSummary.texts }}
            </div>
          </div>
        </el-col>
        <el-col :span="6">
          <div class="qr-stat wq-stat wq-stat-click" @click="modalityFilter = 'structured'">
            <div class="stat-value" :style="{ color: openCount > 0 ? '#df6560' : '#169e80' }">{{ openCount }}</div>
            <div class="stat-label">结构化待处理</div>
            <div class="stat-sub">影响版本发布门禁 · 点此筛选</div>
          </div>
        </el-col>
        <el-col :span="6">
          <div class="qr-stat wq-stat wq-stat-click" @click="modalityFilter = unstructuredSummary.image_open > 0 ? 'image' : 'text'">
            <div class="stat-value" :style="{ color: unstructuredOpenCount > 0 ? '#de8b31' : '#169e80' }">
              {{ unstructuredOpenCount }}
            </div>
            <div class="stat-label">非结构化告警（图像/文本）</div>
            <div class="stat-sub">
              图像 {{ unstructuredSummary.image_open }} · 文本 {{ unstructuredSummary.text_open }} · 点此筛选
            </div>
          </div>
        </el-col>
      </el-row>

      <!-- 仪表盘 + 8 类规则雷达图（存在版本时渲染） -->
      <el-row v-if="versionId" :gutter="14" class="wq-charts">
        <el-col :span="9">
          <div class="wq-panel">
            <h4>健康分仪表盘</h4>
            <div ref="gaugeRef" class="wq-chart"></div>
          </div>
        </el-col>
        <el-col :span="15">
          <div class="wq-panel">
            <h4>8 类结构化规则命中分布 <small>{{ latestBreakdown ? '最近一次质检' : '暂无质检运行记录' }}</small></h4>
            <div ref="radarRef" class="wq-chart"></div>
          </div>
        </el-col>
      </el-row>

      <!-- AI 诊断建议（点击后展示） -->
      <div v-if="aiResult" class="wq-panel wq-ai">
        <div class="wq-panel-head">
          <h4>AI 治理建议</h4>
          <el-tag size="small" :type="aiResult.mode === 'deepseek' ? 'success' : 'info'">
            {{ aiResult.mode === 'deepseek' ? 'DeepSeek 生成' : '本地规则兜底' }}
          </el-tag>
        </div>
        <p class="wq-ai-sum">{{ aiResult.summary }}</p>
        <ul v-if="aiResult.recommendations?.length" class="wq-ai-list">
          <li v-for="(rec, idx) in aiResult.recommendations" :key="idx">{{ rec }}</li>
        </ul>
      </div>

      <!-- 统一异常明细与直接处置（结构化 + 图像 + 文本） -->
      <div class="wq-panel">
        <div class="wq-panel-head">
          <div class="wq-head-left">
            <h4>异常样本明细（{{ filteredIssues.length }} / {{ unifiedIssues.length }}）</h4>
            <div class="wq-mod-seg">
              <button :class="['wq-seg-btn', { active: modalityFilter === '' }]" type="button" @click="modalityFilter = ''">
                全部 <span>{{ modalityCounts.all }}</span>
              </button>
              <button :class="['wq-seg-btn', { active: modalityFilter === 'structured' }]" type="button" @click="modalityFilter = 'structured'">
                结构化 <span>{{ modalityCounts.structured }}</span>
              </button>
              <button :class="['wq-seg-btn', { active: modalityFilter === 'image' }]" type="button" @click="modalityFilter = 'image'">
                图像 <span>{{ modalityCounts.image }}</span>
              </button>
              <button :class="['wq-seg-btn', { active: modalityFilter === 'text' }]" type="button" @click="modalityFilter = 'text'">
                文本 <span>{{ modalityCounts.text }}</span>
              </button>
            </div>
          </div>

          <div class="wq-filters">
            <el-select v-model="severityFilter" placeholder="严重度" clearable size="small" style="width:100px">
              <el-option label="全部" value="" />
              <el-option label="高" value="high" />
              <el-option label="中" value="medium" />
              <el-option label="低" value="low" />
            </el-select>
            <el-select v-model="statusFilter" placeholder="状态" clearable size="small" style="width:104px">
              <el-option label="全部" value="" />
              <el-option label="待处理" value="open" />
              <el-option label="已修复" value="repaired" />
              <el-option label="已豁免" value="waived" />
            </el-select>
            <el-button
              v-if="isDraft"
              size="small"
              type="warning"
              :disabled="selectedOpen.length === 0"
              @click="openBatchRepair"
            >
              批量修复结构化（{{ selectedOpen.length }}）
            </el-button>
          </div>
        </div>

        <el-table
          :data="filteredIssues"
          row-key="issue_uid"
          v-loading="loading"
          stripe
          size="small"
          @selection-change="onSelectionChange"
        >
          <el-table-column
            v-if="isDraft"
            type="selection"
            width="38"
            :selectable="(row) => row.source === 'structured' && row.status === 'open'"
          />
          <el-table-column label="模态与类型" width="126">
            <template #default="{ row }">
              <div class="wq-stack-tags">
                <el-tag :type="modalityTag(row.modality)" size="small" effect="light">
                  {{ modalityLabel(row.modality) }}
                </el-tag>
                <span class="wq-rule-text">{{ row.rule_label }}</span>
              </div>
            </template>
          </el-table-column>
          <el-table-column label="样本" width="168">
            <template #default="{ row }">
              <div class="wq-sample-cell">
                <img
                  v-if="row.modality === 'image' && row.preview_data_url"
                  :src="row.preview_data_url"
                  class="wq-mini-thumb"
                  @click="row.can_repair && row.status === 'open'
                    ? openUnstructuredRepair(row)
                    : emit('inspect-sample', { modality: row.modality, assetId: row.asset_id, sampleNo: row.sample_no, code: row.code })"
                />
                <div class="wq-sample-text">
                  <strong>{{ row.sample_no }}</strong>
                  <span v-if="row.source === 'structured'" class="wq-sample-sub">#{{ row.issue_id }}</span>
                  <span v-else-if="row.title" class="wq-sample-sub" :title="row.title">{{ row.title }}</span>
                </div>
              </div>
            </template>
          </el-table-column>
          <el-table-column label="级别 / 状态" width="94" align="center">
            <template #default="{ row }">
              <div class="wq-stack-tags center">
                <el-tag :type="severityTag(row.severity)" size="small">{{ severityLabel(row.severity) }}</el-tag>
                <el-tag :type="statusTag(row.status)" size="small" effect="plain">{{ statusLabel(row.status) }}</el-tag>
              </div>
            </template>
          </el-table-column>
          <el-table-column label="异常原因与分析指标" min-width="260">
            <template #default="{ row }">
              <div class="wq-detail-main">{{ row.detail }}</div>
              <div v-if="row.metrics_text" class="wq-detail-metrics">{{ row.metrics_text }}</div>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="188">
            <template #default="{ row }">
              <!-- 结构化行操作 -->
              <template v-if="row.source === 'structured'">
                <el-button
                  v-if="isDraft && row.status === 'open'"
                  size="small"
                  type="primary"
                  @click="openSingleRepair(row)"
                >
                  修复
                </el-button>
                <el-button
                  v-if="isDraft && row.status === 'open'"
                  size="small"
                  link
                  type="warning"
                  @click="waiveStructuredIssue(row)"
                >
                  豁免
                </el-button>
                <el-button
                  v-if="row.sample_no"
                  size="small"
                  link
                  type="primary"
                  @click="emit('trace-issue', { versionId: row.version_id, issueId: row.issue_id })"
                >
                  查血缘
                </el-button>
              </template>

              <!-- 非结构化（图像/文本/近重复）行操作 -->
              <template v-else>
                <el-button
                  v-if="row.status === 'open' && row.code === 'bbox_out_of_bounds'"
                  size="small"
                  type="primary"
                  @click="openUnstructuredRepair(row)"
                >
                  修正框
                </el-button>
                <el-button
                  v-else-if="row.status === 'open' && row.code === 'pii_leak'"
                  size="small"
                  type="primary"
                  @click="openUnstructuredRepair(row)"
                >
                  一键脱敏
                </el-button>
                <el-button
                  v-else-if="row.status === 'open' && row.can_repair"
                  size="small"
                  type="primary"
                  @click="openUnstructuredRepair(row)"
                >
                  编辑修复
                </el-button>
                <el-button
                  v-else-if="row.status === 'open' && row.code === 'near_duplicate' && row.peer_asset_id"
                  size="small"
                  link
                  type="danger"
                  @click="deleteDuplicatePeer(row)"
                >
                  删副本
                </el-button>
                <el-button
                  v-if="row.status === 'open'"
                  size="small"
                  link
                  type="warning"
                  @click="waiveUnstructuredIssue(row)"
                >
                  豁免
                </el-button>
                <el-button
                  size="small"
                  link
                  type="primary"
                  @click="emit('inspect-sample', { modality: row.modality, assetId: row.asset_id, sampleNo: row.sample_no, code: row.code })"
                >
                  看样本
                </el-button>
              </template>
            </template>
          </el-table-column>
        </el-table>
      </div>
    </template>

    <!-- 弹窗 1：结构化单条修复 -->
    <el-dialog v-model="repairDialog" :title="`修复结构化异常 #${activeIssue?.issue_id || ''}（样本 ${activeIssue?.sample_no || ''}）`" width="500px">
      <el-alert
        v-if="activeIssue"
        type="info"
        show-icon
        :closable="false"
        style="margin-bottom:14px"
        :title="`原异常：${activeIssue.detail}`"
      />
      <el-form :model="repairForm" label-width="96px">
        <el-form-item label="生成新版本" required>
          <el-input v-model="repairForm.new_version_no" placeholder="如 V1.3" />
        </el-form-item>
        <el-form-item label="修复字段" required>
          <el-select v-model="repairForm.field_name" style="width:100%">
            <el-option label="数值（numeric_value）" value="numeric_value" />
            <el-option label="标签（label）" value="label" />
            <el-option label="标注框（bbox_json）" value="bbox_json" />
            <el-option label="图片路径（image_path）" value="image_path" />
            <el-option label="样本编号（sample_no）" value="sample_no" />
          </el-select>
        </el-form-item>
        <el-form-item label="修复后新值" required>
          <el-input v-model="repairForm.new_value" placeholder="填写修正后的合法值，如 0.90 或 car" />
        </el-form-item>
        <el-form-item label="修复说明">
          <el-input v-model="repairForm.repair_detail" type="textarea" :rows="2" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="repairDialog = false">取消</el-button>
        <el-button type="primary" :loading="repairing" @click="submitSingleRepair">确认修复并生成新版</el-button>
      </template>
    </el-dialog>

    <!-- 弹窗 2：结构化批量修复 -->
    <el-dialog v-model="batchVisible" title="批量修复结构化异常并生成新版本" width="540px">
      <el-alert
        type="info"
        :closable="false"
        show-icon
        style="margin-bottom:14px"
        :title="`已勾选 ${selectedOpen.length} 条结构化待处理异常，将在单事务内批量修正并生成新草稿版本`"
      />
      <el-form :model="batchForm" label-width="96px">
        <el-form-item label="新版本号" required>
          <el-input v-model="batchForm.new_version_no" placeholder="如 V1.3" />
        </el-form-item>
        <el-form-item label="修复字段" required>
          <el-select v-model="batchForm.field_name" style="width:100%">
            <el-option label="数值（numeric_value）" value="numeric_value" />
            <el-option label="标签（label）" value="label" />
            <el-option label="标注框（bbox_json）" value="bbox_json" />
            <el-option label="图片路径（image_path）" value="image_path" />
          </el-select>
        </el-form-item>
        <el-form-item label="新值" required>
          <el-input v-model="batchForm.new_value" placeholder="填写修正后的合法值" />
        </el-form-item>
        <el-form-item label="修复说明">
          <el-input v-model="batchForm.repair_detail" placeholder="选填" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="batchVisible = false">取消</el-button>
        <el-button type="primary" :loading="batchLoading" @click="submitBatchRepair">确认批量修复</el-button>
      </template>
    </el-dialog>

    <!-- 弹窗 3：非结构化样本在线修复（标注框裁剪 / PII 一键脱敏 / 文本修正） -->
    <el-dialog
      v-model="uRepairDialog"
      :title="`修复${activeUnstructured ? modalityLabel(activeUnstructured.modality) : ''}异常 · ${activeUnstructured?.sample_no || ''}`"
      width="580px"
    >
      <template v-if="activeUnstructured">
        <el-alert
          type="warning"
          show-icon
          :closable="false"
          style="margin-bottom:12px"
          :title="`${activeUnstructured.rule_label}：${activeUnstructured.detail}`"
        />

        <!-- 图像标注框实时叠加修正 -->
        <template v-if="activeUnstructured.modality === 'image'">
          <div class="wq-bbox-stage">
            <img v-if="activeUnstructured.preview_data_url" :src="activeUnstructured.preview_data_url" class="wq-bbox-img" />
            <svg
              v-if="activeUnstructured.width > 0 && activeUnstructured.height > 0"
              class="wq-bbox-svg"
              :viewBox="`0 0 ${activeUnstructured.width} ${activeUnstructured.height}`"
              preserveAspectRatio="xMidYMid meet"
            >
              <rect
                :x="uRepairForm.x"
                :y="uRepairForm.y"
                :width="uRepairForm.w"
                :height="uRepairForm.h"
                :class="['wq-bbox-rect', { oob: uBboxOutOfBounds }]"
              />
            </svg>
          </div>
          <div class="wq-bbox-meta">
            <span>图像画幅：<b>{{ activeUnstructured.width }} × {{ activeUnstructured.height }}</b></span>
            <el-tag size="small" :type="uBboxOutOfBounds ? 'danger' : 'success'">
              {{ uBboxOutOfBounds ? '当前坐标仍越界' : '坐标在画幅内合法' }}
            </el-tag>
            <el-button size="small" type="primary" plain @click="clampBboxInForm">
              一键自动裁剪至画幅内
            </el-button>
          </div>
          <div class="wq-bbox-grid">
            <el-form label-position="top">
              <el-row :gutter="10">
                <el-col :span="6"><el-form-item label="x"><el-input-number v-model="uRepairForm.x" :controls="false" style="width:100%" /></el-form-item></el-col>
                <el-col :span="6"><el-form-item label="y"><el-input-number v-model="uRepairForm.y" :controls="false" style="width:100%" /></el-form-item></el-col>
                <el-col :span="6"><el-form-item label="宽 w"><el-input-number v-model="uRepairForm.w" :controls="false" style="width:100%" /></el-form-item></el-col>
                <el-col :span="6"><el-form-item label="高 h"><el-input-number v-model="uRepairForm.h" :controls="false" style="width:100%" /></el-form-item></el-col>
              </el-row>
            </el-form>
          </div>
        </template>

        <!-- 文本内容编辑 / PII 脱敏 -->
        <template v-else>
          <div v-if="activeUnstructured.code === 'pii_leak'" class="wq-pii-bar">
            <span>检测到手机号、邮箱或 18 位证件号敏感隐私：</span>
            <el-button size="small" type="warning" plain @click="previewRedactPii">
              一键预览脱敏替换
            </el-button>
          </div>
          <el-form label-position="top">
            <el-form-item label="文本内容（保存后将重新质检并更新 ChromaDB 向量）">
              <el-input v-model="uRepairForm.content" type="textarea" :rows="5" />
            </el-form-item>
            <el-form-item label="修复备注（选填）">
              <el-input v-model="uRepairForm.repair_note" placeholder="如：已对敏感手机号和邮箱完成脱敏处理" />
            </el-form-item>
          </el-form>
        </template>
      </template>

      <template #footer>
        <el-button @click="uRepairDialog = false">取消</el-button>
        <el-button
          v-if="activeUnstructured?.code === 'pii_leak'"
          type="warning"
          :loading="uRepairing"
          @click="submitUnstructuredRepair(true)"
        >
          一键自动脱敏并入库
        </el-button>
        <el-button type="primary" :loading="uRepairing" @click="submitUnstructuredRepair(false)">
          保存并重新质检
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.wq-wrap {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.wq-empty {
  padding: 24px 0 32px;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
}
.wq-empty-btns {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
}
.wq-action-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.wq-action-info {
  flex: 1;
  min-width: 260px;
}
.wq-action-btns {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.wq-stat {
  padding: 14px 16px;
  border-radius: 12px;
}
.wq-stat-click {
  cursor: pointer;
  transition: border-color 0.15s, box-shadow 0.15s;
}
.wq-stat-click:hover {
  border-color: #93cfbe;
  box-shadow: 0 4px 14px rgba(7, 129, 107, 0.08);
}
.stat-sub {
  margin-top: 4px;
  font-size: 11.5px;
  color: var(--muted);
}
.wq-panel {
  border: 1px solid var(--line);
  border-radius: 12px;
  padding: 16px;
  background: #ffffff;
}
.wq-panel h4 {
  margin: 0 0 10px;
  font-size: 15px;
  color: var(--ink);
}
.wq-panel h4 small {
  font-weight: 400;
  color: var(--muted);
  margin-left: 6px;
  font-size: 12px;
}
.wq-panel-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 12px;
  flex-wrap: wrap;
}
.wq-panel-head h4 {
  margin: 0;
}
.wq-head-left {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}
.wq-mod-seg {
  display: inline-flex;
  padding: 2px;
  border-radius: 8px;
  background: #edf3f0;
  gap: 2px;
}
.wq-seg-btn {
  padding: 4px 10px;
  border: none;
  border-radius: 6px;
  background: transparent;
  color: #466058;
  font-size: 12px;
  font-weight: 550;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
.wq-seg-btn span {
  font-size: 11px;
  padding: 0 5px;
  border-radius: 99px;
  background: rgba(0, 0, 0, 0.06);
}
.wq-seg-btn.active {
  background: #fff;
  color: var(--green);
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.08);
}
.wq-filters {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.wq-chart {
  width: 100%;
  height: 230px;
}
.wq-ai {
  background: #f6fbf9;
}
.wq-ai-sum {
  margin: 0 0 8px;
  font-size: 13.5px;
  color: var(--ink);
  line-height: 1.6;
}
.wq-ai-list {
  margin: 0;
  padding-left: 18px;
  font-size: 13px;
  color: #465d58;
  line-height: 1.7;
}
.wq-sample-cell {
  display: flex;
  align-items: center;
  gap: 8px;
}
.wq-stack-tags {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 4px;
}
.wq-stack-tags.center {
  align-items: center;
}
.wq-rule-text {
  font-size: 11.5px;
  color: #466058;
  font-weight: 550;
  line-height: 1.25;
}
.wq-mini-thumb {
  width: 44px;
  height: 28px;
  border-radius: 4px;
  object-fit: cover;
  background: #101618;
  flex-shrink: 0;
  cursor: pointer;
  border: 1px solid #d8e5df;
}
.wq-sample-text {
  min-width: 0;
  display: flex;
  flex-direction: column;
  line-height: 1.3;
}
.wq-sample-sub {
  font-size: 11px;
  color: var(--muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 130px;
}
.wq-detail-main {
  font-size: 12.5px;
  color: var(--ink);
  line-height: 1.45;
}
.wq-detail-metrics {
  margin-top: 3px;
  font-size: 11.5px;
  color: #3f6a5e;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  background: #f2f8f5;
  display: inline-block;
  padding: 1px 7px;
  border-radius: 5px;
}
.wq-bbox-stage {
  position: relative;
  width: 100%;
  aspect-ratio: 420 / 260;
  background: #101618;
  border-radius: 10px;
  overflow: hidden;
}
.wq-bbox-img {
  width: 100%;
  height: 100%;
  object-fit: contain;
}
.wq-bbox-svg {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  pointer-events: none;
}
.wq-bbox-rect {
  fill: rgba(16, 185, 129, 0.14);
  stroke: #10b981;
  stroke-width: 3;
}
.wq-bbox-rect.oob {
  fill: rgba(220, 38, 38, 0.18);
  stroke: #ef4444;
  stroke-width: 3.5;
  stroke-dasharray: 8 5;
}
.wq-bbox-meta {
  margin: 10px 0 12px;
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  font-size: 12.5px;
}
.wq-pii-bar {
  margin-bottom: 10px;
  padding: 8px 12px;
  border-radius: 8px;
  background: #fffbeb;
  border: 1px solid #fde68a;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 12.5px;
  color: #92400e;
}
</style>
