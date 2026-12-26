<template>
  <div>
    <div class="page-card">
      <div style="display:flex;justify-content:space-between;align-items:center">
        <h2>版本时间线</h2>
        <el-button type="primary" :disabled="versions.length < 2" @click="openCompare">版本对比</el-button>
      </div>
      <el-timeline style="margin-top:24px">
        <el-timeline-item
          v-for="v in versions"
          :key="v.version_id"
          :timestamp="formatDate(v.published_at || v.created_at)"
          placement="top"
          :type="v.status === 'released' ? 'success' : v.status === 'draft' ? 'warning' : 'info'"
          :hollow="v.status === 'draft'"
        >
          <el-card>
            <div style="display:flex;justify-content:space-between;align-items:center">
              <div>
                <h3 style="margin:0">{{ v.version_no }}</h3>
                <p class="vt-meta">
                  状态: <el-tag :type="v.status === 'released' ? 'success' : 'warning'" size="small">{{ v.status }}</el-tag>
                  | 样本数: {{ v.sample_count }}
                  | 未解决异常: {{ v.issue_open_count }}
                </p>
              </div>
              <div>
                <el-button size="small" @click="$router.push(`/versions/${v.version_id}/issues`)">质检看板</el-button>
                <el-button size="small" link type="primary" @click="exportVersion(v)">导出CSV</el-button>
                <el-button v-if="v.status === 'draft'" size="small" type="success" @click="$router.push(`/versions/${v.version_id}/publish`)">发布</el-button>
                <el-button
                  size="small"
                  type="warning"
                  plain
                  @click="openRestore(v)"
                >恢复为历史版本</el-button>
                <el-button
                  v-if="v.status !== 'archived'"
                  size="small"
                  type="warning"
                  plain
                  @click="archiveVersion(v)"
                >归档</el-button>
              </div>
            </div>
          </el-card>
        </el-timeline-item>
      </el-timeline>

      <!-- 版本对比弹窗 -->
      <el-dialog v-model="compareVisible" title="版本对比" width="min(920px, 94vw)">
        <div style="display:flex;align-items:center;gap:16px;flex-wrap:wrap">
          <div style="display:flex;align-items:center;gap:8px">
            <span class="vt-label">对比前</span>
            <el-select v-model="versionA" placeholder="选择版本" style="width:180px" @change="resetDiff">
              <el-option
                v-for="v in versions"
                :key="v.version_id"
                :label="`${v.version_no}（${v.status}）`"
                :value="v.version_id"
                :disabled="v.version_id === versionB"
              />
            </el-select>
          </div>
          <div style="display:flex;align-items:center;gap:8px">
            <span class="vt-label">对比后</span>
            <el-select v-model="versionB" placeholder="选择版本" style="width:180px" @change="resetDiff">
              <el-option
                v-for="v in versions"
                :key="v.version_id"
                :label="`${v.version_no}（${v.status}）`"
                :value="v.version_id"
                :disabled="v.version_id === versionA"
              />
            </el-select>
          </div>
          <el-button type="primary" :loading="diffLoading" @click="runDiff">开始对比</el-button>
        </div>

        <section v-if="diffDone">
          <div class="filters">
            <button v-for="(name,key) in categories" :key="key" :aria-pressed="category === key"
              @click="category = key">{{ name }} {{ counts[key] }}</button>
            <el-input v-model="search" clearable placeholder="搜索样本编号" style="width:190px" />
          </div>
          <el-table :data="visibleRows" max-height="400" stripe
            :empty-text="diffRows.length ? '未找到匹配的样本' : '两个版本的样本完全一致'">
            <el-table-column label="类型" width="80">
              <template #default="{ row }">
                <el-tag :type="diffTagType(row.diff_type)" size="small">{{ categories[row.diff_type] }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="sample_no" label="样本编号" width="130" />
            <el-table-column label="字段变化" min-width="320">
              <template #header>
                <div class="change"><span>字段</span><span>对比前</span><span>对比后</span></div>
              </template>
              <template #default="{ row }">
                <div class="change" v-for="key in row.fields" :key="key">
                  <span>{{ fields[key] }}</span>
                  <span :class="{old:row.diff_type !== 'added'}">{{ row.diff_type === 'added' ? '—' : display(key,row[key+'_a']) }}</span>
                  <span :class="{new:row.diff_type !== 'removed'}">{{ row.diff_type === 'removed' ? '—' : display(key,row[key+'_b']) }}</span>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="视觉对比" width="90" align="center">
              <template #default="{ row }">
                <el-button size="small" link type="primary" @click="selectedDiffRow = row">
                  {{ selectedDiffRow?.sample_no === row.sample_no ? '查看中' : '看框对比' }}
                </el-button>
              </template>
            </el-table-column>
          </el-table>

          <div v-if="selectedDiffRow" class="vt-diff-preview">
            <div class="vt-diff-preview-head">
              <strong>样本 {{ selectedDiffRow.sample_no }} 标注框前后对照</strong>
              <span class="vt-label">对比前 vs 对比后（实时解析 bbox_json 与 label）</span>
            </div>
            <div class="vt-diff-grid">
              <BboxPreview
                :sample-no="selectedDiffRow.sample_no"
                :image-path="selectedDiffRow.path_a || ''"
                :label="selectedDiffRow.label_a || ''"
                :bbox="selectedDiffRow.bbox_a"
                :is-valid="selectedDiffRow.valid_a"
                title="对比前版本"
                :highlight="selectedDiffRow.diff_type === 'added' ? 'danger' : ''"
              />
              <BboxPreview
                :sample-no="selectedDiffRow.sample_no"
                :image-path="selectedDiffRow.path_b || ''"
                :label="selectedDiffRow.label_b || ''"
                :bbox="selectedDiffRow.bbox_b"
                :is-valid="selectedDiffRow.valid_b"
                title="对比后版本"
                :highlight="selectedDiffRow.diff_type === 'removed' ? 'danger' : 'success'"
              />
            </div>
          </div>
        </section>
        <div v-else-if="diffLoading" v-loading="true" style="height:80px;margin-top:16px"></div>

        <template #footer>
          <el-button @click="compareVisible = false">关闭</el-button>
        </template>
      </el-dialog>

      <!-- 历史版本恢复弹窗（sp_restore_version：克隆样本为新的 draft） -->
      <el-dialog v-model="restoreVisible" title="恢复为历史版本" width="520px">
        <el-alert
          type="info"
          :closable="false"
          show-icon
          style="margin-bottom:12px"
          :title="`将基于版本 ${restoreSource?.version_no || ''}（${restoreSource?.status || ''}）克隆全部样本生成一个新的 draft 版本，parent 指向源版本（走数据库过程 sp_restore_version）。`"
        />
        <el-form label-width="100px">
          <el-form-item label="新版本号">
            <el-input v-model="restoreVersionNo" placeholder="如 V1.2（格式 V主.次）" style="width:220px" />
          </el-form-item>
        </el-form>
        <template #footer>
          <el-button @click="restoreVisible = false">取消</el-button>
          <el-button type="primary" :loading="restoring" @click="confirmRestore">确认恢复</el-button>
        </template>
      </el-dialog>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api from '../api'
import { ElMessage, ElMessageBox } from '../plugins/services'
import BboxPreview from '../components/BboxPreview.vue'

const route = useRoute()
const router = useRouter()
const versions = ref([])

// 版本恢复弹窗状态
const restoreVisible = ref(false)
const restoring = ref(false)
const restoreSource = ref(null)
const restoreVersionNo = ref('')

// 版本对比弹窗状态
const compareVisible = ref(false)
const versionA = ref(null)
const versionB = ref(null)
const diffRows = ref([])
const selectedDiffRow = ref(null)
const diffLoading = ref(false)
const diffDone = ref(false)

const formatDate = (d) => d ? new Date(d).toLocaleString('zh-CN') : '-'

const fields = { label:'标签', path:'图片路径', bbox:'标注框', numeric:'数值', valid:'有效性' }
const categories = { all:'全部', added:'新增', removed:'删除', changed:'修改' }
const category = ref('all')
const search = ref('')
const counts = computed(() => {
  const totals = { all:diffRows.value.length, added:0, removed:0, changed:0 }
  for (const row of diffRows.value) totals[row.diff_type]++
  return totals
})
const visibleRows = computed(() => diffRows.value.filter(row =>
  (category.value === 'all' || row.diff_type === category.value) &&
  row.sample_no.toLowerCase().includes(search.value.trim().toLowerCase())))
function display(key, value) {
  if (value == null) return '空值'
  if (value === '') return '空字符串'
  if (key === 'valid') return value ? '有效' : '无效'
  return value
}

/** 差异类型对应的 el-tag 颜色：added 绿 / removed 红 / changed 橙 */
const diffTagType = (diffType) => {
  if (diffType === 'added') return 'success'
  if (diffType === 'removed') return 'danger'
  if (diffType === 'changed') return 'warning'
  return 'info'
}

/** 按创建时间倒序（时间相同则按版本ID倒序），用于默认选中最新两个版本 */
const versionsDesc = computed(() => {
  return versions.value.slice().sort((a, b) => {
    const diff = new Date(b.created_at).getTime() - new Date(a.created_at).getTime()
    if (diff !== 0) return diff
    return Number(b.version_id) - Number(a.version_id)
  })
})

const fetchVersions = async () => {
  try {
    const res = await api.get(`/versions/dataset/${route.params.id}`)
    versions.value = res.data.data || []
  } catch (e) {
    ElMessage.error('加载版本列表失败')
  }
}

/** 打开对比弹窗：对比前 = 较早版本，对比后 = 最新版本 */
const openCompare = () => {
  if (versions.value.length < 2) {
    ElMessage.warning('当前数据集版本不足两个，无法对比')
    return
  }
  const desc = versionsDesc.value
  versionA.value = desc[1].version_id
  versionB.value = desc[0].version_id
  resetDiff()
  compareVisible.value = true
}

/** 切换版本后清空上一次对比结果，避免展示过期数据 */
let generation = 0
const resetDiff = () => {
  generation++
  diffLoading.value = false
  category.value = 'all'
  search.value = ''
  diffRows.value = []
  selectedDiffRow.value = null
  diffDone.value = false
}

/** 执行版本对比 */
const runDiff = async () => {
  if (!versionA.value || !versionB.value) {
    ElMessage.warning('请选择要对比的两个版本')
    return
  }
  if (versionA.value === versionB.value) {
    ElMessage.warning('不能选择同一个版本进行对比')
    return
  }
  resetDiff()
  const id = generation
  diffLoading.value = true
  try {
    const res = await api.get('/versions/diff', {
      params: { a: versionA.value, b: versionB.value, detailed: true },
    })
    if (id !== generation) return
    diffRows.value = res.data.data.map(row => ({
      ...row, fields: Object.keys(fields).filter(key =>
        row.diff_type !== 'changed' || row[key+'_a'] !== row[key+'_b'])
    }))
    selectedDiffRow.value = diffRows.value[0] || null
    diffDone.value = true
  } catch (e) {
    if (id === generation) ElMessage.error(e.apiMessage || '版本对比失败')
  } finally {
    if (id === generation) diffLoading.value = false
  }
}

/** 导出该版本样本为 CSV（带 token，故用 blob 下载） */
const exportVersion = async (v) => {
  try {
    const res = await api.get(`/versions/${v.version_id}/export`, { responseType: 'blob' })
    const url = URL.createObjectURL(new Blob([res.data], { type: 'text/csv;charset=utf-8' }))
    const a = document.createElement('a')
    a.href = url
    a.download = `${v.version_no}-samples.csv`
    document.body.appendChild(a)
    a.click()
    document.body.removeChild(a)
    URL.revokeObjectURL(url)
    ElMessage.success(`已导出 ${v.version_no} 样本`)
  } catch (e) {
    ElMessage.error('导出失败')
  }
}

/** 归档版本（owner 权限，归档后不再参与发布与实验引用） */
const archiveVersion = async (v) => {
  try {
    await ElMessageBox.confirm(
      `确认归档版本 ${v.version_no}？归档后样本快照保留，但不再参与发布与实验引用。`,
      '归档确认',
      { type: 'warning' }
    )
  } catch (e) { return }
  try {
    await api.post(`/versions/${v.version_id}/archive`)
    ElMessage.success(`版本 ${v.version_no} 已归档`)
    await fetchVersions()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '归档失败（需要 owner 权限）')
  }
}

/** 根据现有版本号推导下一个可用版本号（取最大 major.minor 的 minor+1） */
const suggestNextVersionNo = () => {
  let best = null
  versions.value.forEach((v) => {
    const m = /^V(\d+)\.(\d+)$/.exec(v.version_no || '')
    if (!m) return
    const major = Number(m[1])
    const minor = Number(m[2])
    if (!best || major > best.major || (major === best.major && minor > best.minor)) {
      best = { major, minor }
    }
  })
  return best ? `V${best.major}.${best.minor + 1}` : 'V1.0'
}

/** 打开「恢复为历史版本」弹窗 */
const openRestore = (v) => {
  restoreSource.value = v
  restoreVersionNo.value = suggestNextVersionNo()
  restoreVisible.value = true
}

/** 确认恢复：POST /versions/{id}/restore → 刷新列表并跳转新 draft 的质检看板 */
const confirmRestore = async () => {
  if (!restoreSource.value) return
  if (!/^V\d+\.\d+$/.test(restoreVersionNo.value)) {
    ElMessage.warning('版本号格式应为 V1.2 这样的形式（V主.次）')
    return
  }
  restoring.value = true
  try {
    const res = await api.post(`/versions/${restoreSource.value.version_id}/restore`, {
      new_version_no: restoreVersionNo.value,
    })
    const data = res.data.data || {}
    ElMessage.success(`已恢复为 draft 版本 ${data.version_no || restoreVersionNo.value}（样本 ${data.sample_count ?? '-'} 条）`)
    restoreVisible.value = false
    await fetchVersions()
    if (data.version_id) {
      router.push(`/versions/${data.version_id}/issues`)
    }
  } catch (e) {
    ElMessage.error(e.apiMessage || '恢复版本失败')
  } finally {
    restoring.value = false
  }
}

onMounted(fetchVersions)
</script>

<style scoped>
.filters { display: flex; flex-wrap: wrap; gap: 8px; margin: 20px 0 10px; }
.filters button {
  padding: 6px 12px;
  border: 1px solid var(--rdg-border);
  border-radius: 6px;
  background: var(--rdg-surface);
  color: var(--rdg-text-secondary);
  cursor: pointer;
}
.filters button[aria-pressed=true] {
  background: var(--rdg-primary-soft);
  border-color: var(--rdg-primary);
  color: var(--rdg-primary);
  font-weight: 600;
}
.change { display:grid; grid-template-columns:74px 1fr 1fr; gap:8px; margin:3px 0 }
.change span { padding:3px 6px; white-space:pre-wrap; overflow-wrap:anywhere; min-width:0 }
.old { background:#fff0ef; color:#a3342d }
.new { background:#e6f8ef; color:#146442 }
.vt-meta { color: var(--rdg-text-muted); margin: 4px 0; font-size: 13px; }
.vt-label { color: var(--rdg-text-muted); font-size: 12.5px; }
.vt-diff-preview {
  margin-top: 16px;
  padding: 14px;
  border-radius: var(--rdg-radius-md);
  background: var(--rdg-surface-muted);
  border: 1px solid var(--rdg-border);
}
.vt-diff-preview-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 10px;
  font-size: 13.5px;
  color: var(--rdg-text);
}
.vt-diff-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}
.change .old { background: var(--rdg-danger-soft); color: var(--rdg-danger); border-radius: 4px; }
.change .new { background: var(--rdg-success-soft); color: var(--rdg-success); border-radius: 4px; }
@media (max-width: 720px) {
  .vt-diff-grid { grid-template-columns: 1fr; }
}
</style>
