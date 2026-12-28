<script setup>
import { computed, ref } from 'vue'
import api, { errorMessage } from '../../api'
import { ElMessage, ElMessageBox } from '../../plugins/services'

const props = defineProps({
  dataset: { type: Object, required: true },
  versions: { type: Array, default: () => [] },
  selectedVersionId: { type: Number, default: null },
})

const emit = defineEmits(['refresh-versions', 'select-version'])

const busyId = ref(null)

// 版本对比（Diff）弹窗
const compareVisible = ref(false)
const versionA = ref(null)
const versionB = ref(null)
const diffLoading = ref(false)
const diffDone = ref(false)
const diffRows = ref([])
const diffSearch = ref('')

// 恢复为历史草稿弹窗
const restoreVisible = ref(false)
const restoreSrc = ref(null)
const restoreNo = ref('')
const restoring = ref(false)

const statusLabel = (s) => ({ draft: '草稿', released: '已发布', archived: '已归档' })[s] || s
const statusTag = (s) => (s === 'released' ? 'success' : s === 'draft' ? 'warning' : 'info')
const formatDate = (d) => (d ? new Date(String(d).replace(' ', 'T')).toLocaleString('zh-CN') : '-')
const diffLabel = (t) => ({ added: '新增', removed: '删除', changed: '变更' })[t] || t
const diffTag = (t) => (t === 'added' ? 'success' : t === 'removed' ? 'danger' : 'warning')

const visibleDiffRows = computed(() => {
  const q = diffSearch.value.trim().toLowerCase()
  if (!q) return diffRows.value
  return diffRows.value.filter((r) => String(r.sample_no || '').toLowerCase().includes(q))
})

function openCompare() {
  const asc = props.versions.slice().sort((a, b) => Number(a.version_id) - Number(b.version_id))
  if (asc.length >= 2) {
    versionA.value = asc[0].version_id
    versionB.value = asc[1].version_id
  }
  diffDone.value = false
  diffRows.value = []
  diffSearch.value = ''
  compareVisible.value = true
  if (versionA.value && versionB.value) runDiff()
}

async function runDiff() {
  if (!versionA.value || !versionB.value) return
  diffLoading.value = true
  try {
    const res = await api.get('/versions/diff', {
      params: { a: versionA.value, b: versionB.value, detailed: true },
    })
    diffRows.value = res.data.data || []
    diffDone.value = true
  } catch (e) {
    ElMessage.error(errorMessage(e, '版本对比失败'))
  } finally {
    diffLoading.value = false
  }
}

async function publishVersion(v) {
  if (Number(v.issue_open_count || 0) > 0) {
    ElMessage.warning(`版本 ${v.version_no} 仍有 ${v.issue_open_count} 条未解决异常，请先在「质检体检」修复或豁免`)
    emit('select-version', v.version_id, 'quality')
    return
  }
  try {
    await ElMessageBox.confirm(
      `确认发布版本 ${v.version_no}？发布后将变为只读不可篡改快照。`,
      '发布版本',
      { type: 'warning', confirmButtonText: '确认发布', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  busyId.value = v.version_id
  try {
    await api.post(`/versions/${v.version_id}/publish`)
    ElMessage.success(`版本 ${v.version_no} 已发布`)
    emit('refresh-versions', v.version_id)
  } catch (e) {
    ElMessage.error(errorMessage(e, '发布失败'))
  } finally {
    busyId.value = null
  }
}

function openRestore(v) {
  restoreSrc.value = v
  const nos = props.versions.map((x) => x.version_no)
  const m = /^V(\d+)\.(\d+)$/.exec(v.version_no || 'V1.0')
  let major = m ? Number(m[1]) : 1
  let minor = m ? Number(m[2]) + 1 : 1
  while (nos.includes(`V${major}.${minor}`)) minor += 1
  restoreNo.value = `V${major}.${minor}`
  restoreVisible.value = true
}

async function submitRestore() {
  if (!restoreSrc.value) return
  if (!/^V\d+\.\d+$/.test(restoreNo.value.trim())) {
    return ElMessage.warning('版本号格式应为 V1.3 这样的形式')
  }
  restoring.value = true
  try {
    const res = await api.post(`/versions/${restoreSrc.value.version_id}/restore`, {
      new_version_no: restoreNo.value.trim(),
    })
    const vid = res.data.data?.version_id
    restoreVisible.value = false
    ElMessage.success(`已从 ${restoreSrc.value.version_no} 克隆草稿版本 ${restoreNo.value.trim()}`)
    emit('refresh-versions', vid, 'quality')
  } catch (e) {
    ElMessage.error(errorMessage(e, '克隆恢复失败'))
  } finally {
    restoring.value = false
  }
}

async function archiveVersion(v) {
  try {
    await ElMessageBox.confirm(`确认归档版本 ${v.version_no}？归档后不再参与发布或实验引用。`, '归档版本', { type: 'warning' })
  } catch {
    return
  }
  busyId.value = v.version_id
  try {
    await api.post(`/versions/${v.version_id}/archive`)
    ElMessage.success(`版本 ${v.version_no} 已归档`)
    emit('refresh-versions', v.version_id)
  } catch (e) {
    ElMessage.error(errorMessage(e, '归档失败'))
  } finally {
    busyId.value = null
  }
}

async function exportVersion(v) {
  try {
    const res = await api.get(`/versions/${v.version_id}/export`, { responseType: 'blob' })
    const url = URL.createObjectURL(res.data)
    const a = document.createElement('a')
    a.href = url
    a.download = `${props.dataset.name}_${v.version_no}.csv`
    a.click()
    URL.revokeObjectURL(url)
  } catch (e) {
    ElMessage.error(errorMessage(e, '导出样本 CSV 失败'))
  }
}
</script>

<template>
  <div class="wv-wrap">
    <div class="wv-head">
      <div>
        <h4>本数据集全部版本（{{ versions.length }}）</h4>
        <p class="wv-sub">已发布版本由触发器锁定防篡改；点击任意版本可切换至「质检体检」查看详情。</p>
      </div>
      <el-button type="primary" plain :disabled="versions.length < 2" @click="openCompare">
        两版本样本对比（Diff）
      </el-button>
    </div>

    <el-empty v-if="!versions.length" description="暂无版本，请先在「导入与规则」上传 CSV 建版" :image-size="68" />

    <el-table v-else :data="versions" stripe size="small">
      <el-table-column prop="version_no" label="版本号" width="110">
        <template #default="{ row }">
          <strong>{{ row.version_no }}</strong>
          <el-tag v-if="row.version_id === selectedVersionId" size="small" type="success" effect="plain" style="margin-left:6px">
            当前
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="状态" width="96">
        <template #default="{ row }">
          <el-tag :type="statusTag(row.status)" size="small">{{ statusLabel(row.status) }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="sample_count" label="样本数" width="84" align="right" />
      <el-table-column label="待处理异常" width="100" align="right">
        <template #default="{ row }">
          <span :style="{ color: row.issue_open_count > 0 ? '#df6560' : '#169e80', fontWeight: 600 }">
            {{ row.issue_open_count }}
          </span>
        </template>
      </el-table-column>
      <el-table-column label="质量分" width="90" align="right">
        <template #default="{ row }">{{ row.quality_score == null ? '—' : Number(row.quality_score).toFixed(2) }}</template>
      </el-table-column>
      <el-table-column label="时间" min-width="175" show-overflow-tooltip>
        <template #default="{ row }">{{ formatDate(row.published_at || row.created_at) }}</template>
      </el-table-column>
      <el-table-column label="操作" width="310">
        <template #default="{ row }">
          <el-button size="small" type="primary" plain @click="emit('select-version', row.version_id, 'quality')">
            看体检
          </el-button>
          <el-button
            v-if="row.status === 'draft'"
            size="small"
            type="success"
            :loading="busyId === row.version_id"
            @click="publishVersion(row)"
          >
            发布
          </el-button>
          <el-button size="small" plain @click="openRestore(row)">克隆草稿</el-button>
          <el-button size="small" link type="primary" @click="exportVersion(row)">导出CSV</el-button>
          <el-button
            v-if="row.status !== 'archived'"
            size="small"
            link
            type="warning"
            :loading="busyId === row.version_id"
            @click="archiveVersion(row)"
          >
            归档
          </el-button>
        </template>
      </el-table-column>
    </el-table>

    <!-- 版本对比弹窗 -->
    <el-dialog v-model="compareVisible" title="两版本样本差异对比（Diff）" width="min(880px, 94vw)">
      <div class="wv-diff-bar">
        <el-select v-model="versionA" placeholder="对比前" style="width:180px">
          <el-option
            v-for="v in versions"
            :key="v.version_id"
            :label="`${v.version_no}（${statusLabel(v.status)}）`"
            :value="v.version_id"
            :disabled="v.version_id === versionB"
          />
        </el-select>
        <span>→</span>
        <el-select v-model="versionB" placeholder="对比后" style="width:180px">
          <el-option
            v-for="v in versions"
            :key="v.version_id"
            :label="`${v.version_no}（${statusLabel(v.status)}）`"
            :value="v.version_id"
            :disabled="v.version_id === versionA"
          />
        </el-select>
        <el-button type="primary" :loading="diffLoading" @click="runDiff">开始对比</el-button>
        <el-input v-model="diffSearch" clearable placeholder="按样本编号过滤" style="width:180px;margin-left:auto" />
      </div>

      <el-table
        v-if="diffDone"
        :data="visibleDiffRows"
        size="small"
        stripe
        max-height="380"
        style="margin-top:12px"
        empty-text="两个版本的样本完全一致"
      >
        <el-table-column label="变更" width="80">
          <template #default="{ row }">
            <el-tag :type="diffTag(row.diff_type)" size="small">{{ diffLabel(row.diff_type) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="sample_no" label="样本编号" width="100" />
        <el-table-column label="标签变化" min-width="150">
          <template #default="{ row }">{{ row.label_a ?? '∅' }} → {{ row.label_b ?? '∅' }}</template>
        </el-table-column>
        <el-table-column label="数值变化" min-width="150">
          <template #default="{ row }">{{ row.numeric_a ?? '∅' }} → {{ row.numeric_b ?? '∅' }}</template>
        </el-table-column>
        <el-table-column label="有效标记" width="120">
          <template #default="{ row }">{{ row.valid_a ?? '∅' }} → {{ row.valid_b ?? '∅' }}</template>
        </el-table-column>
      </el-table>
    </el-dialog>

    <!-- 恢复为历史草稿弹窗 -->
    <el-dialog v-model="restoreVisible" :title="`从 ${restoreSrc?.version_no || ''} 克隆为新草稿`" width="420px">
      <el-form label-position="top">
        <el-form-item label="新草稿版本号（如 V1.3）" required>
          <el-input v-model="restoreNo" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="restoreVisible = false">取消</el-button>
        <el-button type="primary" :loading="restoring" @click="submitRestore">确认克隆</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.wv-wrap {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.wv-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.wv-head h4 {
  margin: 0;
  font-size: 15px;
}
.wv-sub {
  margin: 4px 0 0;
  font-size: 12.5px;
  color: var(--muted);
}
.wv-diff-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
</style>
