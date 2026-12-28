<script setup>
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import api, { errorMessage } from '../../api'
import { ElMessage, ElMessageBox } from '../../plugins/services'
import Glyph from '../../components/Glyph.vue'

const props = defineProps({
  dataset: { type: Object, required: true },
  versionId: { type: Number, default: null },
  versions: { type: Array, default: () => [] },
  refreshSeq: { type: Number, default: 0 },
  focusSample: { type: Object, default: null },
})

// 引擎状态与非结构化资产
const loading = ref(false)
const engineStatus = ref(null)
const summary = ref({ total: 0, images: 0, texts: 0, structured: 0, with_issues: 0 })
const assets = ref([])
const seeding = ref(false)
const syncing = ref(false)

// 子视图：images / texts / structured；质量快速筛选与精准跳转高亮
const subTab = ref('images')
const qualityFilter = ref('') // '' | 'issue' | 'ok'
const highlightedAssetId = ref('')
let highlightTimer = null

// 结构化样本表（来自 MySQL sample_record）
const structLoading = ref(false)
const structSamples = ref([])
const structTotal = ref(0)
const structPage = ref(1)
const structSize = 20
const structFilter = ref('')

// 向量智能检索 / 近重复 / 离群检测
const queryText = ref('')
const searchModality = ref('all')
const dupThreshold = ref(0.7)
const vectorBusy = ref(false)
const panelMode = ref('') // '' | 'search' | 'similar' | 'duplicates' | 'outliers'
const panelTitle = ref('')
const searchResults = ref([])
const duplicatePairs = ref([])
const outlierItems = ref([])

// 上传图像弹窗
const imgDialogVisible = ref(false)
const imgUploading = ref(false)
const imgFile = ref(null)
const imgForm = ref({
  sample_no: '',
  label: '',
  caption: '',
  bbox_x: '',
  bbox_y: '',
  bbox_w: '',
  bbox_h: '',
})

// 上传/录入文本弹窗
const txtDialogVisible = ref(false)
const txtUploading = ref(false)
const txtInputMode = ref('paste') // 'paste' | 'file'
const txtFile = ref(null)
const txtForm = ref({
  title: '',
  sample_no: '',
  label: '',
  content: '',
})

// 大图预览弹窗
const previewAsset = ref(null)

const QUICK_QUERIES = ['夜间行人', '晴天小轿车', '手机号隐私', '雨雾卡车', '施工锥桶']

const imageAssets = computed(() => assets.value.filter((a) => a.modality === 'image'))
const textAssets = computed(() => assets.value.filter((a) => a.modality === 'text'))

function matchQualityFilter(a) {
  if (!qualityFilter.value) return true
  if (qualityFilter.value === 'issue') return a.quality_status !== 'ok'
  return a.quality_status === 'ok'
}

const filteredImageAssets = computed(() => imageAssets.value.filter(matchQualityFilter))
const filteredTextAssets = computed(() => textAssets.value.filter(matchQualityFilter))

const selectedVersion = computed(
  () => props.versions.find((v) => Number(v.version_id) === Number(props.versionId)) || null,
)

const filteredStructSamples = computed(() => {
  const kw = structFilter.value.trim().toLowerCase()
  if (!kw) return structSamples.value
  return structSamples.value.filter((s) =>
    [s.sample_no, s.label, s.image_path, s.numeric_value]
      .map((x) => String(x ?? '').toLowerCase())
      .some((t) => t.includes(kw)),
  )
})

const structTotalPages = computed(() => Math.max(1, Math.ceil(structTotal.value / structSize)))

const qualityTagType = (s) => (s === 'ok' ? 'success' : s === 'warning' ? 'warning' : 'danger')
const qualityLabel = (s) => ({ ok: '质检通过', warning: '质量告警', error: '严重异常' }[s] || s)
const modalityLabel = (m) => ({ image: '图像', text: '文本', structured: '结构化' }[m] || m)
const modalityTagType = (m) => (m === 'image' ? 'success' : m === 'text' ? 'warning' : 'info')
const pct = (v) => `${(Math.max(0, Math.min(1, Number(v || 0))) * 100).toFixed(1)}%`

function isBboxOutOfBounds(asset) {
  return (asset.issues || []).some((i) => i.code === 'bbox_out_of_bounds')
}

function formatBbox(bbox) {
  if (!bbox || typeof bbox !== 'object') return '-'
  if ('x' in bbox && 'y' in bbox && 'w' in bbox && 'h' in bbox) {
    return `x:${bbox.x}, y:${bbox.y}, w:${bbox.w}, h:${bbox.h}`
  }
  return JSON.stringify(bbox)
}

async function loadVectorData() {
  if (!props.dataset?.dataset_id) return
  loading.value = true
  try {
    const [stRes, aRes] = await Promise.all([
      api.get('/vectors/status'),
      api.get(`/vectors/datasets/${props.dataset.dataset_id}/assets`, { params: { modality: 'all' } }),
    ])
    engineStatus.value = stRes.data.data
    const payload = aRes.data.data || {}
    summary.value = payload.summary || { total: 0, images: 0, texts: 0, structured: 0, with_issues: 0 }
    assets.value = payload.items || []
  } catch (e) {
    ElMessage.error(errorMessage(e, '加载向量库与非结构化样本失败'))
  } finally {
    loading.value = false
  }
}

async function loadStructuredSamples(page = 1) {
  if (!props.versionId) {
    structSamples.value = []
    structTotal.value = 0
    return
  }
  structLoading.value = true
  try {
    const res = await api.get(`/versions/${props.versionId}/samples`, {
      params: { page, size: structSize },
    })
    const d = res.data.data || {}
    structSamples.value = d.items || []
    structTotal.value = Number(d.total || 0)
    structPage.value = Number(d.page || page)
  } catch (e) {
    ElMessage.error(errorMessage(e, '加载结构化样本失败'))
  } finally {
    structLoading.value = false
  }
}

async function seedDemoAssets() {
  seeding.value = true
  try {
    const res = await api.post(`/vectors/datasets/${props.dataset.dataset_id}/seed-demo`)
    const d = res.data.data || {}
    ElMessage.success(`已加载 ${d.images_seeded || 0} 张演示图像与 ${d.texts_seeded || 0} 条中文科研文本至 ChromaDB`)
    await loadVectorData()
  } catch (e) {
    ElMessage.error(errorMessage(e, '加载演示图像与文本失败'))
  } finally {
    seeding.value = false
  }
}

async function syncStructuredToVector() {
  if (!props.versionId) {
    ElMessage.warning('当前数据集尚无版本可同步')
    return
  }
  syncing.value = true
  try {
    const res = await api.post(`/vectors/datasets/${props.dataset.dataset_id}/sync-structured`, {
      version_id: props.versionId,
    })
    const cnt = res.data.data?.synced_count ?? 0
    ElMessage.success(`已将 ${selectedVersion.value?.version_no || '当前版本'} 的 ${cnt} 条结构化样本同步写入 ChromaDB`)
    await loadVectorData()
  } catch (e) {
    ElMessage.error(errorMessage(e, '同步结构化样本到向量库失败'))
  } finally {
    syncing.value = false
  }
}

async function runSemanticSearch(customQuery = null) {
  const q = (customQuery ?? queryText.value).trim()
  if (customQuery != null) queryText.value = q
  if (!q) {
    ElMessage.warning('请输入自然语言检索词，例如“夜间行人”或“手机号隐私”')
    return
  }
  vectorBusy.value = true
  try {
    const res = await api.post(`/vectors/datasets/${props.dataset.dataset_id}/search`, {
      query_text: q,
      modality: searchModality.value,
      top_k: 8,
    })
    searchResults.value = res.data.data?.results || []
    panelMode.value = 'search'
    panelTitle.value = `语义检索「${q}」命中 ${searchResults.value.length} 条（按余弦相似度排序）`
  } catch (e) {
    ElMessage.error(errorMessage(e, '向量语义检索失败'))
  } finally {
    vectorBusy.value = false
  }
}

async function findSimilar(asset) {
  vectorBusy.value = true
  try {
    const res = await api.post(`/vectors/datasets/${props.dataset.dataset_id}/search`, {
      similar_to_asset_id: asset.asset_id,
      modality: asset.modality,
      top_k: 6,
    })
    searchResults.value = res.data.data?.results || []
    panelMode.value = 'similar'
    panelTitle.value = `与「${asset.sample_no} · ${asset.title}」最相似的 ${modalityLabel(asset.modality)} 样本`
    previewAsset.value = null
  } catch (e) {
    ElMessage.error(errorMessage(e, '相似样本检索失败'))
  } finally {
    vectorBusy.value = false
  }
}

async function runDuplicateCheck() {
  vectorBusy.value = true
  try {
    const res = await api.get(`/vectors/datasets/${props.dataset.dataset_id}/duplicates`, {
      params: { threshold: dupThreshold.value, modality: searchModality.value },
    })
    duplicatePairs.value = res.data.data?.pairs || []
    panelMode.value = 'duplicates'
    panelTitle.value = `近重复检测（阈值 ${(dupThreshold.value * 100).toFixed(0)}%）：发现 ${duplicatePairs.value.length} 对重复/近重复样本`
  } catch (e) {
    ElMessage.error(errorMessage(e, '近重复检测失败'))
  } finally {
    vectorBusy.value = false
  }
}

async function runOutlierCheck() {
  vectorBusy.value = true
  try {
    const res = await api.get(`/vectors/datasets/${props.dataset.dataset_id}/outliers`, {
      params: { modality: searchModality.value },
    })
    outlierItems.value = res.data.data?.items || []
    panelMode.value = 'outliers'
    panelTitle.value = `离群与异常样本诊断：检出 ${outlierItems.value.length} 条建议复核`
  } catch (e) {
    ElMessage.error(errorMessage(e, '离群检测失败'))
  } finally {
    vectorBusy.value = false
  }
}

function closePanel() {
  panelMode.value = ''
  panelTitle.value = ''
}

function openImageDialog() {
  imgFile.value = null
  imgForm.value = { sample_no: '', label: '', caption: '', bbox_x: '', bbox_y: '', bbox_w: '', bbox_h: '' }
  imgDialogVisible.value = true
}

function onImageFileChange(uploadFile) {
  imgFile.value = uploadFile.raw || null
}

async function submitImageUpload() {
  if (!imgFile.value) {
    ElMessage.warning('请先选择一张图片文件（PNG/JPG/WEBP）')
    return
  }
  const fd = new FormData()
  fd.append('file', imgFile.value)
  fd.append('sample_no', imgForm.value.sample_no.trim())
  fd.append('label', imgForm.value.label.trim())
  fd.append('caption', imgForm.value.caption.trim())
  const { bbox_x, bbox_y, bbox_w, bbox_h } = imgForm.value
  if ([bbox_x, bbox_y, bbox_w, bbox_h].some((v) => String(v).trim() !== '')) {
    const vals = [bbox_x, bbox_y, bbox_w, bbox_h].map((v) => Number(v))
    if (vals.some((n) => Number.isNaN(n))) {
      ElMessage.warning('标注框坐标 x/y/w/h 必须为数字')
      return
    }
    fd.append('bbox_json', JSON.stringify({ x: vals[0], y: vals[1], w: vals[2], h: vals[3] }))
  }

  imgUploading.value = true
  try {
    const res = await api.post(`/vectors/datasets/${props.dataset.dataset_id}/upload-image`, fd, {
      headers: { 'Content-Type': 'multipart/form-data' },
    })
    const created = res.data.data
    const issueCnt = created?.issues?.length || 0
    if (issueCnt > 0) {
      ElMessage.warning(`图像已入库并向量化，但检出 ${issueCnt} 条质量告警，请在画廊中复核`)
    } else {
      ElMessage.success(`图像 ${created?.sample_no || ''} 已通过质检并写入 ChromaDB`)
    }
    imgDialogVisible.value = false
    subTab.value = 'images'
    await loadVectorData()
  } catch (e) {
    ElMessage.error(errorMessage(e, '上传图像失败'))
  } finally {
    imgUploading.value = false
  }
}

function openTextDialog() {
  txtInputMode.value = 'paste'
  txtFile.value = null
  txtForm.value = { title: '', sample_no: '', label: '', content: '' }
  txtDialogVisible.value = true
}

function onTextFileChange(uploadFile) {
  txtFile.value = uploadFile.raw || null
}

async function submitTextUpload() {
  txtUploading.value = true
  try {
    let created = null
    if (txtInputMode.value === 'file') {
      if (!txtFile.value) {
        ElMessage.warning('请先选择 .txt / .md / .jsonl 文本文件')
        txtUploading.value = false
        return
      }
      const fd = new FormData()
      fd.append('file', txtFile.value)
      fd.append('title', txtForm.value.title.trim())
      fd.append('sample_no', txtForm.value.sample_no.trim())
      fd.append('label', txtForm.value.label.trim())
      const res = await api.post(`/vectors/datasets/${props.dataset.dataset_id}/upload-text-file`, fd, {
        headers: { 'Content-Type': 'multipart/form-data' },
      })
      created = res.data.data
    } else {
      if (!txtForm.value.content.trim()) {
        ElMessage.warning('请输入文本内容')
        txtUploading.value = false
        return
      }
      const res = await api.post(`/vectors/datasets/${props.dataset.dataset_id}/upload-text`, {
        title: txtForm.value.title.trim(),
        sample_no: txtForm.value.sample_no.trim(),
        label: txtForm.value.label.trim(),
        content: txtForm.value.content,
      })
      created = res.data.data
    }
    const issueCnt = created?.issues?.length || 0
    if (issueCnt > 0) {
      ElMessage.warning(`文本已向量化入库，但检出 ${issueCnt} 条异常（如 PII 隐私/过短/格式异常）`)
    } else {
      ElMessage.success(`文本 ${created?.sample_no || ''} 已通过质检并写入 ChromaDB`)
    }
    txtDialogVisible.value = false
    subTab.value = 'texts'
    await loadVectorData()
  } catch (e) {
    ElMessage.error(errorMessage(e, '录入文本失败'))
  } finally {
    txtUploading.value = false
  }
}

async function removeAsset(asset) {
  try {
    await ElMessageBox.confirm(
      `确认从 ChromaDB 向量库删除「${asset.sample_no} · ${asset.title}」？此操作不会影响 MySQL 关系表基线。`,
      '删除非结构化样本',
      { type: 'warning', confirmButtonText: '确认删除', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  try {
    await api.delete(`/vectors/datasets/${props.dataset.dataset_id}/assets/${encodeURIComponent(asset.asset_id)}`)
    ElMessage.success('已从向量库移除')
    if (previewAsset.value?.asset_id === asset.asset_id) previewAsset.value = null
    await loadVectorData()
  } catch (e) {
    ElMessage.error(errorMessage(e, '删除样本失败'))
  }
}

async function applyFocusSample(target) {
  if (!target) return
  qualityFilter.value = ''
  if (target.modality === 'image') subTab.value = 'images'
  else if (target.modality === 'text') subTab.value = 'texts'

  if (target.code === 'near_duplicate') {
    searchModality.value = target.modality === 'image' || target.modality === 'text' ? target.modality : 'all'
    await runDuplicateCheck()
  }

  if (target.assetId) {
    highlightedAssetId.value = target.assetId
    if (highlightTimer) clearTimeout(highlightTimer)
    highlightTimer = setTimeout(() => {
      highlightedAssetId.value = ''
    }, 4500)
    await nextTick()
    const el = document.querySelector(`[data-asset-id="${CSS.escape(target.assetId)}"]`)
    if (el) el.scrollIntoView({ behavior: 'smooth', block: 'center' })
  }
}

watch(() => [props.dataset?.dataset_id, props.refreshSeq], async () => {
  closePanel()
  await loadVectorData()
  if (props.focusSample) await applyFocusSample(props.focusSample)
})

watch(() => props.focusSample, (val) => {
  if (val) applyFocusSample(val)
})

watch(() => [props.versionId, props.refreshSeq], () => {
  loadStructuredSamples(1)
})

onMounted(async () => {
  await loadVectorData()
  loadStructuredSamples(1)
  if (props.focusSample) await applyFocusSample(props.focusSample)
})
</script>

<template>
  <div class="vs-wrap" v-loading="loading">
    <!-- 1. ChromaDB 引擎状态与快捷操作 -->
    <div class="vs-engine-bar">
      <div class="vs-engine-meta">
        <div class="vs-engine-title">
          <span class="vs-dot" />
          <strong>ChromaDB 向量引擎</strong>
          <el-tag size="small" type="success" effect="light">
            {{ engineStatus?.version ? `v${engineStatus.version}` : '已连接' }} · 本地持久化
          </el-tag>
          <el-tag size="small" type="info" effect="plain">
            {{ engineStatus?.embedding_mode === 'external_api' ? `外部 API (${engineStatus.embedding_model})` : '本地多模态 256d 引擎' }}
          </el-tag>
        </div>
        <div class="vs-engine-stats">
          <span>图像 <b>{{ summary.images }}</b> 张</span>
          <span class="vs-sep">·</span>
          <span>文本 <b>{{ summary.texts }}</b> 条</span>
          <span class="vs-sep">·</span>
          <span>已同步结构化向量 <b>{{ summary.structured }}</b> 条</span>
          <span class="vs-sep">·</span>
          <span :class="{ 'vs-warn-text': summary.with_issues > 0 }">
            非结构化质量告警 <b>{{ summary.with_issues }}</b> 条
          </span>
        </div>
      </div>

      <div class="vs-engine-actions">
        <el-button type="primary" size="small" @click="openImageDialog">
          <Glyph name="upload" :size="14" />&nbsp;上传图像
        </el-button>
        <el-button type="primary" plain size="small" @click="openTextDialog">
          <Glyph name="plus" :size="14" />&nbsp;上传/录入文本
        </el-button>
        <el-button size="small" :loading="syncing" :disabled="!versionId" @click="syncStructuredToVector">
          同步当前版本至向量库
        </el-button>
        <el-button size="small" plain :loading="seeding" @click="seedDemoAssets">
          <Glyph name="star" :size="14" />&nbsp;加载演示图像与文本
        </el-button>
      </div>
    </div>

    <!-- 2. 向量检索与异常发现工具栏 -->
    <div class="vs-search-box">
      <div class="vs-search-row">
        <el-input
          v-model="queryText"
          placeholder="输入自然语言跨模态检索图像/文本/结构化样本（如：夜间行人、晴天小轿车、手机号隐私）"
          clearable
          class="vs-search-input"
          @keyup.enter="runSemanticSearch()"
        />
        <el-select v-model="searchModality" style="width:128px">
          <el-option label="全部模态" value="all" />
          <el-option label="仅图像" value="image" />
          <el-option label="仅文本" value="text" />
          <el-option label="仅结构化" value="structured" />
        </el-select>
        <el-button type="primary" :loading="vectorBusy" @click="runSemanticSearch()">
          <Glyph name="search" :size="14" />&nbsp;向量检索
        </el-button>
        <el-button :loading="vectorBusy" @click="runDuplicateCheck">检测近重复</el-button>
        <el-button :loading="vectorBusy" @click="runOutlierCheck">检测离群样本</el-button>
      </div>
      <div class="vs-quick-row">
        <span class="vs-quick-label">快捷试搜：</span>
        <button
          v-for="q in QUICK_QUERIES"
          :key="q"
          class="vs-chip"
          type="button"
          @click="runSemanticSearch(q)"
        >
          {{ q }}
        </button>
      </div>
    </div>

    <!-- 3. 向量检索 / 近重复 / 离群结果面板 -->
    <div v-if="panelMode" class="vs-result-panel" v-loading="vectorBusy">
      <div class="vs-panel-head">
        <div class="vs-panel-title">
          <el-tag size="small" :type="panelMode === 'duplicates' ? 'warning' : panelMode === 'outliers' ? 'danger' : 'success'">
            {{ panelMode === 'duplicates' ? '向量去重' : panelMode === 'outliers' ? '离群诊断' : 'ChromaDB 召回' }}
          </el-tag>
          <strong>{{ panelTitle }}</strong>
        </div>
        <div class="vs-panel-tools">
          <template v-if="panelMode === 'duplicates'">
            <span class="vs-th-label">相似度阈值</span>
            <el-select v-model="dupThreshold" size="small" style="width:92px" @change="runDuplicateCheck">
              <el-option label="65%" :value="0.65" />
              <el-option label="70%" :value="0.7" />
              <el-option label="80%" :value="0.8" />
              <el-option label="90%" :value="0.9" />
            </el-select>
          </template>
          <el-button size="small" text @click="closePanel">关闭结果</el-button>
        </div>
      </div>

      <!-- 3A. 语义检索 / 以图搜相似结果 -->
      <template v-if="panelMode === 'search' || panelMode === 'similar'">
        <el-empty v-if="!searchResults.length" description="未找到匹配的向量样本，可先点击右上角「加载演示图像与文本」" :image-size="64" />
        <div v-else class="vs-hit-grid">
          <div v-for="hit in searchResults" :key="hit.asset_id" class="vs-hit-card">
            <div class="vs-hit-top">
              <el-tag size="small" :type="modalityTagType(hit.modality)" effect="light">{{ modalityLabel(hit.modality) }}</el-tag>
              <strong class="vs-hit-no">{{ hit.sample_no }}</strong>
              <span class="vs-sim-pill">相似度 {{ pct(hit.similarity) }}</span>
            </div>
            <div v-if="hit.modality === 'image' && hit.preview_data_url" class="vs-hit-thumb-wrap" @click="previewAsset = hit">
              <img :src="hit.preview_data_url" :alt="hit.title" class="vs-hit-thumb" />
            </div>
            <div class="vs-hit-title">{{ hit.title }}</div>
            <div v-if="hit.modality !== 'image'" class="vs-hit-snippet">{{ hit.text_preview }}</div>
            <div class="vs-sim-bar"><span :style="{ width: pct(hit.similarity) }" /></div>
          </div>
        </div>
      </template>

      <!-- 3B. 近重复对比结果 -->
      <template v-else-if="panelMode === 'duplicates'">
        <el-empty v-if="!duplicatePairs.length" description="当前阈值下未检出重复或近重复样本" :image-size="64" />
        <div v-else class="vs-dup-list">
          <div v-for="(pair, idx) in duplicatePairs" :key="idx" class="vs-dup-row">
            <div class="vs-dup-side">
              <img v-if="pair.asset_a.preview_data_url" :src="pair.asset_a.preview_data_url" class="vs-dup-thumb" />
              <div class="vs-dup-info">
                <div class="vs-dup-no">
                  <b>{{ pair.asset_a.sample_no }}</b>
                  <el-tag size="small" effect="plain">{{ pair.asset_a.label || '无标签' }}</el-tag>
                </div>
                <div class="vs-dup-text">{{ pair.asset_a.title }}</div>
                <div v-if="pair.modality !== 'image'" class="vs-dup-snippet">{{ pair.asset_a.text_preview }}</div>
              </div>
            </div>

            <div class="vs-dup-mid">
              <el-tag :type="pair.duplicate_type === 'exact' ? 'danger' : 'warning'" effect="dark">
                {{ pair.duplicate_type === 'exact' ? '精确重复' : '视觉/语义近重复' }}
              </el-tag>
              <div class="vs-dup-score">{{ pct(pair.similarity) }}</div>
            </div>

            <div class="vs-dup-side">
              <img v-if="pair.asset_b.preview_data_url" :src="pair.asset_b.preview_data_url" class="vs-dup-thumb" />
              <div class="vs-dup-info">
                <div class="vs-dup-no">
                  <b>{{ pair.asset_b.sample_no }}</b>
                  <el-tag size="small" effect="plain">{{ pair.asset_b.label || '无标签' }}</el-tag>
                </div>
                <div class="vs-dup-text">{{ pair.asset_b.title }}</div>
                <div v-if="pair.modality !== 'image'" class="vs-dup-snippet">{{ pair.asset_b.text_preview }}</div>
              </div>
            </div>
          </div>
        </div>
      </template>

      <!-- 3C. 离群诊断结果 -->
      <template v-else-if="panelMode === 'outliers'">
        <el-empty v-if="!outlierItems.length" description="样本分布较为均匀，暂未检出明显离群项（单模态至少需 3 条样本）" :image-size="64" />
        <div v-else class="vs-outlier-list">
          <div v-for="item in outlierItems" :key="item.asset_id" class="vs-outlier-row">
            <img v-if="item.preview_data_url" :src="item.preview_data_url" class="vs-dup-thumb" @click="previewAsset = item" />
            <div class="vs-outlier-body">
              <div class="vs-outlier-head">
                <el-tag size="small" :type="modalityTagType(item.modality)">{{ modalityLabel(item.modality) }}</el-tag>
                <strong>{{ item.sample_no }} · {{ item.title }}</strong>
                <el-tag size="small" :type="qualityTagType(item.quality_status)" effect="plain">
                  {{ qualityLabel(item.quality_status) }}
                </el-tag>
                <span class="vs-centroid-badge">质心相似度 {{ pct(item.centroid_similarity) }}</span>
              </div>
              <div class="vs-outlier-reason">{{ item.outlier_reason }}</div>
            </div>
          </div>
        </div>
      </template>
    </div>

    <!-- 4. 三模态样本浏览切换栏 -->
    <div class="vs-subbar">
      <div class="vs-seg">
        <button :class="['vs-seg-btn', { active: subTab === 'images' }]" type="button" @click="subTab = 'images'">
          图像画廊 <span>{{ imageAssets.length }}</span>
        </button>
        <button :class="['vs-seg-btn', { active: subTab === 'texts' }]" type="button" @click="subTab = 'texts'">
          文本语料 <span>{{ textAssets.length }}</span>
        </button>
        <button :class="['vs-seg-btn', { active: subTab === 'structured' }]" type="button" @click="subTab = 'structured'">
          结构化样本表 <span>{{ structTotal }}</span>
        </button>
      </div>
      <div class="vs-subbar-right">
        <div v-if="subTab !== 'structured'" class="vs-qfilter">
          <button :class="['vs-qf-btn', { active: qualityFilter === '' }]" type="button" @click="qualityFilter = ''">全部</button>
          <button :class="['vs-qf-btn', { active: qualityFilter === 'issue' }]" type="button" @click="qualityFilter = 'issue'">仅看异常</button>
          <button :class="['vs-qf-btn', { active: qualityFilter === 'ok' }]" type="button" @click="qualityFilter = 'ok'">仅看通过</button>
        </div>
        <div class="vs-subbar-hint">
          <template v-if="subTab === 'images'">自动执行分辨率 / 亮度 / 模糊度 / 标注框越界质检，绿色框合规、红色虚线框越界</template>
          <template v-else-if="subTab === 'texts'">自动执行长度 / 乱码 / PII 手机号邮箱证件号泄露 / JSONL 格式质检</template>
          <template v-else>直读 MySQL 当前版本 {{ selectedVersion?.version_no || '' }} 的 sample_record 样本明细</template>
        </div>
      </div>
    </div>

    <!-- 4A. 图像样本画廊 -->
    <template v-if="subTab === 'images'">
      <el-empty v-if="!imageAssets.length" description="暂无图像样本，点击上方「上传图像」或「加载演示图像与文本」立即体验">
        <el-button type="primary" :loading="seeding" @click="seedDemoAssets">一键加载 6 张演示图像 + 5 条文本</el-button>
      </el-empty>
      <el-empty v-else-if="!filteredImageAssets.length" description="当前筛选条件下暂无图像样本" :image-size="64">
        <el-button size="small" @click="qualityFilter = ''">查看全部图像</el-button>
      </el-empty>
      <div v-else class="vs-img-grid">
        <div
          v-for="item in filteredImageAssets"
          :key="item.asset_id"
          :data-asset-id="item.asset_id"
          :class="['vs-img-card', `st-${item.quality_status}`, { 'vs-card-highlight': highlightedAssetId === item.asset_id }]"
        >
          <div class="vs-img-stage" @click="previewAsset = item">
            <img v-if="item.preview_data_url" :src="item.preview_data_url" :alt="item.title" class="vs-img-el" />
            <div v-else class="vs-img-broken">图像损坏 / 无法预览</div>
            <svg
              v-if="item.bbox && item.width > 0 && item.height > 0"
              class="vs-bbox-svg"
              :viewBox="`0 0 ${item.width} ${item.height}`"
              preserveAspectRatio="xMidYMid meet"
            >
              <rect
                :x="item.bbox.x"
                :y="item.bbox.y"
                :width="item.bbox.w"
                :height="item.bbox.h"
                :class="['vs-bbox-rect', { oob: isBboxOutOfBounds(item) }]"
              />
            </svg>
            <span :class="['vs-img-badge', `st-${item.quality_status}`]">{{ qualityLabel(item.quality_status) }}</span>
          </div>

          <div class="vs-img-body">
            <div class="vs-img-head">
              <strong>{{ item.sample_no }}</strong>
              <el-tag v-if="item.label" size="small" effect="plain">{{ item.label }}</el-tag>
              <span class="vs-img-res">{{ item.width }}×{{ item.height }}</span>
            </div>
            <div class="vs-img-caption" :title="item.title">{{ item.title }}</div>
            <div class="vs-img-metrics">
              <span>亮度 {{ item.brightness }}</span>
              <span>清晰度 {{ item.sharpness }}</span>
              <span v-if="item.bbox">框 {{ formatBbox(item.bbox) }}</span>
            </div>
            <div v-if="item.issues?.length" class="vs-issue-list">
              <div v-for="(iss, idx) in item.issues" :key="idx" :class="['vs-issue-pill', iss.severity]">
                {{ iss.message }}
              </div>
            </div>
            <div class="vs-card-actions">
              <el-button size="small" plain @click="findSimilar(item)">以图搜相似</el-button>
              <el-button size="small" text @click="previewAsset = item">放大查看</el-button>
              <el-button size="small" type="danger" text @click="removeAsset(item)">删除</el-button>
            </div>
          </div>
        </div>
      </div>
    </template>

    <!-- 4B. 文本语料列表 -->
    <template v-else-if="subTab === 'texts'">
      <el-empty v-if="!textAssets.length" description="暂无文本语料，点击上方「上传/录入文本」或「加载演示图像与文本」立即体验">
        <el-button type="primary" :loading="seeding" @click="seedDemoAssets">一键加载演示图像与文本</el-button>
      </el-empty>
      <el-empty v-else-if="!filteredTextAssets.length" description="当前筛选条件下暂无文本样本" :image-size="64">
        <el-button size="small" @click="qualityFilter = ''">查看全部文本</el-button>
      </el-empty>
      <div v-else class="vs-txt-list">
        <div
          v-for="item in filteredTextAssets"
          :key="item.asset_id"
          :data-asset-id="item.asset_id"
          :class="['vs-txt-card', `st-${item.quality_status}`, { 'vs-card-highlight': highlightedAssetId === item.asset_id }]"
        >
          <div class="vs-txt-head">
            <div class="vs-txt-title-group">
              <strong>{{ item.sample_no }}</strong>
              <span class="vs-txt-title">{{ item.title }}</span>
              <el-tag v-if="item.label" size="small" effect="plain">{{ item.label }}</el-tag>
              <el-tag size="small" :type="qualityTagType(item.quality_status)" effect="light">
                {{ qualityLabel(item.quality_status) }}
              </el-tag>
            </div>
            <div class="vs-txt-meta">
              <span>{{ item.char_count }} 字</span>
              <el-button size="small" plain @click="findSimilar(item)">找相似文本</el-button>
              <el-button size="small" type="danger" text @click="removeAsset(item)">删除</el-button>
            </div>
          </div>
          <div class="vs-txt-content">{{ item.text_preview }}</div>
          <div v-if="item.issues?.length" class="vs-issue-list">
            <div v-for="(iss, idx) in item.issues" :key="idx" :class="['vs-issue-pill', iss.severity]">
              {{ iss.message }}
            </div>
          </div>
        </div>
      </div>
    </template>

    <!-- 4C. 结构化样本表 -->
    <template v-else>
      <div class="vs-struct-toolbar">
        <el-input
          v-model="structFilter"
          placeholder="筛选当前页样本编号 / 标签 / 路径"
          clearable
          size="small"
          style="width:260px"
        />
        <span class="vs-struct-info">
          当前版本：<b>{{ selectedVersion?.version_no || '无' }}</b> · 共 {{ structTotal }} 条结构化记录
        </span>
        <el-button size="small" plain :loading="syncing" :disabled="!versionId" @click="syncStructuredToVector">
          将本版本同步写入向量库
        </el-button>
      </div>
      <el-empty v-if="!versionId" description="当前数据集尚未创建结构化版本，请前往「导入与规则」上传 CSV" />
      <template v-else>
        <el-table :data="filteredStructSamples" v-loading="structLoading" size="small" border>
          <el-table-column prop="sample_no" label="样本编号" width="110" />
          <el-table-column label="标签" width="120">
            <template #default="{ row }">
              <el-tag v-if="row.label" size="small" effect="plain">{{ row.label }}</el-tag>
              <el-tag v-else size="small" type="danger" effect="light">缺失</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="image_path" label="图像/资源路径" min-width="200" show-overflow-tooltip />
          <el-table-column label="数值字段" width="110">
            <template #default="{ row }">
              {{ row.numeric_value ?? '-' }}
            </template>
          </el-table-column>
          <el-table-column label="标注框 JSON" min-width="190" show-overflow-tooltip>
            <template #default="{ row }">
              <code class="vs-code">{{ formatBbox(row.bbox_json) }}</code>
            </template>
          </el-table-column>
          <el-table-column label="状态" width="90" align="center">
            <template #default="{ row }">
              <el-tag size="small" :type="Number(row.is_valid) === 1 ? 'success' : 'danger'">
                {{ Number(row.is_valid) === 1 ? '有效' : '异常' }}
              </el-tag>
            </template>
          </el-table-column>
        </el-table>
        <div v-if="structTotal > structSize" class="vs-pager">
          <el-button size="small" :disabled="structPage <= 1" @click="loadStructuredSamples(structPage - 1)">上一页</el-button>
          <span>第 {{ structPage }} / {{ structTotalPages }} 页</span>
          <el-button size="small" :disabled="structPage >= structTotalPages" @click="loadStructuredSamples(structPage + 1)">下一页</el-button>
        </div>
      </template>
    </template>

    <!-- 弹窗 1：上传图像 -->
    <el-dialog v-model="imgDialogVisible" title="上传图像样本（自动质检 + 向量化入库）" width="520px">
      <el-form label-position="top">
        <el-form-item label="选择图像文件（PNG / JPG / WEBP，上限 15 MB）" required>
          <el-upload
            drag
            :auto-upload="false"
            :limit="1"
            accept="image/*"
            :on-change="onImageFileChange"
            :on-remove="() => (imgFile = null)"
          >
            <div class="vs-upload-hint">拖拽图像到此处，或点击选择本地图片</div>
          </el-upload>
        </el-form-item>
        <el-row :gutter="12">
          <el-col :span="12">
            <el-form-item label="样本编号（可选）">
              <el-input v-model="imgForm.sample_no" placeholder="如 IMG_007" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="分类标签（可选）">
              <el-input v-model="imgForm.label" placeholder="如 car / pedestrian" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-form-item label="场景描述（辅助跨模态“以文搜图”）">
          <el-input v-model="imgForm.caption" placeholder="如：夜间路口行人过街前视图像" />
        </el-form-item>
        <el-form-item label="标注框坐标 bbox（可选，用于越界质检与画面叠加）">
          <div class="vs-bbox-inputs">
            <el-input v-model="imgForm.bbox_x" placeholder="x" />
            <el-input v-model="imgForm.bbox_y" placeholder="y" />
            <el-input v-model="imgForm.bbox_w" placeholder="w" />
            <el-input v-model="imgForm.bbox_h" placeholder="h" />
          </div>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="imgDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="imgUploading" @click="submitImageUpload">质检并入库</el-button>
      </template>
    </el-dialog>

    <!-- 弹窗 2：上传/录入文本 -->
    <el-dialog v-model="txtDialogVisible" title="上传或录入文本语料（PII 隐私/格式质检 + 向量化）" width="560px">
      <div class="vs-mode-switch">
        <el-button size="small" :type="txtInputMode === 'paste' ? 'primary' : 'default'" @click="txtInputMode = 'paste'">
          直接粘贴文本
        </el-button>
        <el-button size="small" :type="txtInputMode === 'file' ? 'primary' : 'default'" @click="txtInputMode = 'file'">
          上传 .txt / .md / .jsonl 文件
        </el-button>
      </div>
      <el-form label-position="top">
        <el-row :gutter="12">
          <el-col :span="12">
            <el-form-item label="样本编号（可选）">
              <el-input v-model="txtForm.sample_no" placeholder="如 TXT_006" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="分类标签（可选）">
              <el-input v-model="txtForm.label" placeholder="如 car / report" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-form-item label="标题（可选）">
          <el-input v-model="txtForm.title" placeholder="如：夜间标注质量复盘记录" />
        </el-form-item>
        <el-form-item v-if="txtInputMode === 'paste'" label="文本内容" required>
          <el-input
            v-model="txtForm.content"
            type="textarea"
            :rows="5"
            placeholder="输入中文或英文科研语料、标注规范或实验记录；系统将自动检测敏感隐私（手机号/邮箱/身份证）、乱码与语义近重复"
          />
        </el-form-item>
        <el-form-item v-else label="选择文本文件（.txt / .md / .jsonl，上限 5 MB）" required>
          <el-upload
            drag
            :auto-upload="false"
            :limit="1"
            accept=".txt,.md,.jsonl,.json"
            :on-change="onTextFileChange"
            :on-remove="() => (txtFile = null)"
          >
            <div class="vs-upload-hint">拖拽文本文件到此处，或点击选择</div>
          </el-upload>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="txtDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="txtUploading" @click="submitTextUpload">质检并向量化</el-button>
      </template>
    </el-dialog>

    <!-- 弹窗 3：图像大图预览 -->
    <el-dialog
      :model-value="Boolean(previewAsset)"
      :title="previewAsset ? `${previewAsset.sample_no} · ${previewAsset.title}` : ''"
      width="680px"
      @close="previewAsset = null"
    >
      <template v-if="previewAsset">
        <div class="vs-zoom-stage">
          <img v-if="previewAsset.preview_data_url" :src="previewAsset.preview_data_url" class="vs-zoom-img" />
          <svg
            v-if="previewAsset.bbox && previewAsset.width > 0 && previewAsset.height > 0"
            class="vs-bbox-svg"
            :viewBox="`0 0 ${previewAsset.width} ${previewAsset.height}`"
            preserveAspectRatio="xMidYMid meet"
          >
            <rect
              :x="previewAsset.bbox.x"
              :y="previewAsset.bbox.y"
              :width="previewAsset.bbox.w"
              :height="previewAsset.bbox.h"
              :class="['vs-bbox-rect', { oob: isBboxOutOfBounds(previewAsset) }]"
            />
          </svg>
        </div>
        <el-descriptions :column="2" border size="small" style="margin-top:12px">
          <el-descriptions-item label="质检状态">
            <el-tag size="small" :type="qualityTagType(previewAsset.quality_status)">
              {{ qualityLabel(previewAsset.quality_status) }}
            </el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="分类标签">{{ previewAsset.label || '-' }}</el-descriptions-item>
          <el-descriptions-item label="图像尺寸">{{ previewAsset.width }} × {{ previewAsset.height }}</el-descriptions-item>
          <el-descriptions-item label="亮度 / 清晰度">{{ previewAsset.brightness }} / {{ previewAsset.sharpness }}</el-descriptions-item>
          <el-descriptions-item label="标注框 bbox">{{ formatBbox(previewAsset.bbox) }}</el-descriptions-item>
          <el-descriptions-item label="SHA-256 指纹">
            <code class="vs-code">{{ (previewAsset.sha256 || '').slice(0, 16) }}…</code>
          </el-descriptions-item>
        </el-descriptions>
        <div v-if="previewAsset.issues?.length" class="vs-issue-list" style="margin-top:10px">
          <div v-for="(iss, idx) in previewAsset.issues" :key="idx" :class="['vs-issue-pill', iss.severity]">
            {{ iss.message }}
          </div>
        </div>
      </template>
      <template #footer>
        <el-button v-if="previewAsset" type="primary" plain @click="findSimilar(previewAsset)">以图搜相似</el-button>
        <el-button @click="previewAsset = null">关闭</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.vs-wrap {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.vs-engine-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding: 12px 14px;
  border-radius: 12px;
  background: linear-gradient(135deg, #f1faf6 0%, #f7fbf9 100%);
  border: 1px solid #d7ece3;
}
.vs-engine-title {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  font-size: 14px;
  color: var(--ink);
}
.vs-dot {
  width: 9px;
  height: 9px;
  border-radius: 50%;
  background: #10b981;
  box-shadow: 0 0 0 3px rgba(16, 185, 129, 0.18);
}
.vs-engine-stats {
  margin-top: 6px;
  font-size: 12.5px;
  color: var(--muted);
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.vs-engine-stats b {
  color: var(--ink);
}
.vs-warn-text b {
  color: #dc2626;
}
.vs-sep {
  opacity: 0.45;
}
.vs-engine-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.vs-search-box {
  padding: 12px 14px;
  border-radius: 12px;
  background: #fafcfb;
  border: 1px solid var(--line);
}
.vs-search-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.vs-search-input {
  flex: 1;
  min-width: 240px;
}
.vs-quick-row {
  margin-top: 8px;
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.vs-quick-label {
  font-size: 12px;
  color: var(--muted);
}
.vs-chip {
  padding: 2px 10px;
  border-radius: 999px;
  border: 1px solid #d5e6df;
  background: #fff;
  color: #2f5b4e;
  font-size: 12px;
  cursor: pointer;
  transition: all 0.15s;
}
.vs-chip:hover {
  border-color: var(--green);
  background: #eaf7f1;
}

.vs-result-panel {
  padding: 14px;
  border-radius: 12px;
  border: 1px solid #cde5db;
  background: #f9fdfb;
}
.vs-panel-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  margin-bottom: 12px;
}
.vs-panel-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13.5px;
  color: var(--ink);
}
.vs-panel-tools {
  display: flex;
  align-items: center;
  gap: 8px;
}
.vs-th-label {
  font-size: 12px;
  color: var(--muted);
}

.vs-hit-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 10px;
}
.vs-hit-card {
  padding: 10px;
  border-radius: 10px;
  background: #fff;
  border: 1px solid var(--line);
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.vs-hit-top {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12.5px;
}
.vs-hit-no {
  color: var(--ink);
}
.vs-sim-pill {
  margin-left: auto;
  font-size: 11.5px;
  font-weight: 600;
  color: var(--green);
}
.vs-hit-thumb-wrap {
  width: 100%;
  height: 110px;
  border-radius: 8px;
  overflow: hidden;
  background: #101618;
  cursor: pointer;
}
.vs-hit-thumb {
  width: 100%;
  height: 100%;
  object-fit: contain;
}
.vs-hit-title {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--ink);
  line-height: 1.35;
}
.vs-hit-snippet {
  font-size: 12px;
  color: var(--muted);
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.vs-sim-bar {
  margin-top: auto;
  height: 4px;
  border-radius: 99px;
  background: #e6efeb;
  overflow: hidden;
}
.vs-sim-bar span {
  display: block;
  height: 100%;
  background: var(--green);
}

.vs-dup-list,
.vs-outlier-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.vs-dup-row {
  display: grid;
  grid-template-columns: 1fr auto 1fr;
  gap: 12px;
  align-items: center;
  padding: 10px 12px;
  border-radius: 10px;
  background: #fff;
  border: 1px solid #f0dfc2;
}
.vs-dup-side {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  min-width: 0;
}
.vs-dup-thumb {
  width: 84px;
  height: 56px;
  border-radius: 6px;
  object-fit: cover;
  background: #111;
  flex-shrink: 0;
  cursor: pointer;
}
.vs-dup-info {
  min-width: 0;
}
.vs-dup-no {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12.5px;
}
.vs-dup-text {
  margin-top: 3px;
  font-size: 12.5px;
  color: var(--ink);
  font-weight: 500;
}
.vs-dup-snippet {
  margin-top: 3px;
  font-size: 11.5px;
  color: var(--muted);
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.vs-dup-mid {
  text-align: center;
  padding: 0 6px;
}
.vs-dup-score {
  margin-top: 5px;
  font-size: 15px;
  font-weight: 700;
  color: #b45309;
}

.vs-outlier-row {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 12px;
  border-radius: 10px;
  background: #fff;
  border: 1px solid #f2d5d5;
}
.vs-outlier-body {
  flex: 1;
  min-width: 0;
}
.vs-outlier-head {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  font-size: 13px;
}
.vs-centroid-badge {
  margin-left: auto;
  font-size: 12px;
  font-weight: 600;
  color: #b91c1c;
}
.vs-outlier-reason {
  margin-top: 4px;
  font-size: 12.5px;
  color: #7f1d1d;
}

.vs-subbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.vs-seg {
  display: inline-flex;
  padding: 3px;
  border-radius: 10px;
  background: #edf3f0;
  gap: 4px;
}
.vs-seg-btn {
  padding: 6px 14px;
  border: none;
  border-radius: 8px;
  background: transparent;
  color: #466058;
  font-size: 13px;
  font-weight: 550;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.vs-seg-btn span {
  font-size: 11.5px;
  padding: 0 6px;
  border-radius: 99px;
  background: rgba(0, 0, 0, 0.06);
}
.vs-seg-btn.active {
  background: #fff;
  color: var(--green);
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.08);
}
.vs-subbar-hint {
  font-size: 12px;
  color: var(--muted);
}
.vs-subbar-right {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.vs-qfilter {
  display: inline-flex;
  padding: 2px;
  border-radius: 8px;
  background: #edf3f0;
  gap: 2px;
}
.vs-qf-btn {
  padding: 3px 9px;
  border: none;
  border-radius: 6px;
  background: transparent;
  color: #466058;
  font-size: 11.5px;
  cursor: pointer;
}
.vs-qf-btn.active {
  background: #fff;
  color: var(--green);
  font-weight: 600;
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.08);
}
.vs-card-highlight {
  border-color: var(--green) !important;
  box-shadow: 0 0 0 3px rgba(7, 129, 107, 0.28), 0 8px 20px rgba(7, 129, 107, 0.14);
  transition: box-shadow 0.25s ease;
}

.vs-img-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(265px, 1fr));
  gap: 14px;
}
.vs-img-card {
  border-radius: 12px;
  border: 1px solid var(--line);
  background: #fff;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}
.vs-img-card.st-error {
  border-color: #f4b7b7;
}
.vs-img-card.st-warning {
  border-color: #f3d7a3;
}
.vs-img-stage {
  position: relative;
  aspect-ratio: 420 / 260;
  background: #12181c;
  cursor: pointer;
  overflow: hidden;
}
.vs-img-el {
  width: 100%;
  height: 100%;
  object-fit: contain;
  display: block;
}
.vs-img-broken {
  width: 100%;
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  color: #f87171;
  font-size: 12.5px;
}
.vs-bbox-svg {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  pointer-events: none;
}
.vs-bbox-rect {
  fill: rgba(16, 185, 129, 0.12);
  stroke: #10b981;
  stroke-width: 3;
}
.vs-bbox-rect.oob {
  fill: rgba(220, 38, 38, 0.16);
  stroke: #ef4444;
  stroke-width: 3.5;
  stroke-dasharray: 8 5;
}
.vs-img-badge {
  position: absolute;
  top: 8px;
  right: 8px;
  padding: 2px 8px;
  border-radius: 99px;
  font-size: 11px;
  font-weight: 600;
  color: #fff;
}
.vs-img-badge.st-ok {
  background: rgba(16, 185, 129, 0.9);
}
.vs-img-badge.st-warning {
  background: rgba(217, 119, 6, 0.92);
}
.vs-img-badge.st-error {
  background: rgba(220, 38, 38, 0.92);
}
.vs-img-body {
  padding: 10px 12px 12px;
  display: flex;
  flex-direction: column;
  gap: 6px;
  flex: 1;
}
.vs-img-head {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
}
.vs-img-res {
  margin-left: auto;
  font-size: 11.5px;
  color: var(--muted);
}
.vs-img-caption {
  font-size: 12.5px;
  color: var(--ink);
  line-height: 1.4;
}
.vs-img-metrics {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
  font-size: 11.5px;
  color: var(--muted);
}
.vs-issue-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.vs-issue-pill {
  padding: 4px 8px;
  border-radius: 6px;
  font-size: 11.5px;
  line-height: 1.35;
}
.vs-issue-pill.high {
  background: #fef2f2;
  color: #b91c1c;
  border: 1px solid #fecaca;
}
.vs-issue-pill.medium,
.vs-issue-pill.low {
  background: #fffbeb;
  color: #92400e;
  border: 1px solid #fde68a;
}
.vs-card-actions {
  margin-top: auto;
  padding-top: 6px;
  border-top: 1px solid #eef3f1;
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.vs-txt-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.vs-txt-card {
  padding: 12px 14px;
  border-radius: 12px;
  border: 1px solid var(--line);
  background: #fff;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.vs-txt-card.st-error {
  border-color: #f4b7b7;
}
.vs-txt-card.st-warning {
  border-color: #f3d7a3;
}
.vs-txt-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}
.vs-txt-title-group {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  font-size: 13.5px;
}
.vs-txt-title {
  color: var(--ink);
  font-weight: 600;
}
.vs-txt-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: var(--muted);
}
.vs-txt-content {
  padding: 10px 12px;
  border-radius: 8px;
  background: #f8faf9;
  font-size: 13px;
  line-height: 1.6;
  color: #253330;
  white-space: pre-wrap;
  word-break: break-word;
}

.vs-struct-toolbar {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.vs-struct-info {
  font-size: 12.5px;
  color: var(--muted);
  margin-right: auto;
}
.vs-code {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 11.5px;
  color: #2e4d45;
}
.vs-pager {
  margin-top: 10px;
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 10px;
  font-size: 12.5px;
  color: var(--muted);
}

.vs-upload-hint {
  padding: 10px 0;
  font-size: 13px;
  color: var(--muted);
}
.vs-bbox-inputs {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 8px;
}
.vs-mode-switch {
  display: flex;
  gap: 8px;
  margin-bottom: 12px;
}
.vs-zoom-stage {
  position: relative;
  width: 100%;
  aspect-ratio: 420 / 260;
  background: #101618;
  border-radius: 10px;
  overflow: hidden;
}
.vs-zoom-img {
  width: 100%;
  height: 100%;
  object-fit: contain;
}

@media (max-width: 760px) {
  .vs-dup-row {
    grid-template-columns: 1fr;
  }
}
</style>
