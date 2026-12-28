<template>
  <div>
    <div class="page-card">
      <h2>数据导入</h2>
      <p style="color:var(--rdg-text-muted);margin-bottom:16px">
        支持 CSV 格式，必需表头：sample_no, image_path, label, bbox_json；
        可选数值列 numeric_value（供 range 规则做数值区间检测，列缺失不影响导入）。
      </p>
      <el-upload
        drag
        :auto-upload="true"
        :show-file-list="false"
        accept=".csv"
        :http-request="handleUpload"
        :disabled="uploading || creating"
      >
        <el-icon class="el-icon--upload"><UploadFilled /></el-icon>
        <div class="el-upload__text">将 CSV 文件拖到这里，或 <em>点击上传</em></div>
        <template #tip>
          <div class="el-upload__tip">请使用 UTF-8 编码，各行列数需与表头一致。重复上传同一文件时可查看原批次。</div>
        </template>
      </el-upload>
      <div style="margin-top:12px;display:flex;gap:8px;flex-wrap:wrap">
        <el-button size="small" @click="$router.push(`/datasets/${route.params.id}/batches`)">批次追踪</el-button>
        <el-button size="small" @click="$router.push(`/datasets/${route.params.id}/versions`)">版本时间线</el-button>
      </div>
      <div v-if="uploading" style="margin-top:12px;color:var(--rdg-text-muted)">正在上传并预检…</div>
      <el-alert v-if="uploadError" :title="uploadError" type="error" show-icon :closable="false" style="margin-top:12px" />
    </div>

    <div class="page-card" v-if="precheckResult">
      <h3>预检结果</h3>
      <el-row :gutter="16" style="margin:16px 0">
        <el-col :span="6"><el-statistic title="总行数" :value="precheckResult.total_rows" /></el-col>
        <el-col :span="6"><el-statistic title="异常数" :value="precheckResult.issues.length" :value-style="{color: precheckResult.issues.length > 0 ? '#f56c6c' : '#67c23a'}" /></el-col>
        <el-col :span="6"><el-tag :type="precheckResult.valid ? 'success' : 'warning'" size="large">
          {{ precheckResult.valid ? '全部通过' : '存在异常' }}
        </el-tag></el-col>
      </el-row>

      <div style="display:flex;gap:8px;margin-bottom:12px;flex-wrap:wrap;align-items:center">
        <el-button
          size="small"
          type="primary"
          plain
          :disabled="!batchId"
          :loading="downloading"
          @click="downloadIssues"
        >下载异常CSV</el-button>
        <el-button size="small" @click="$router.push(`/datasets/${route.params.id}/batches`)">批次追踪</el-button>
        <span v-if="batchId" style="color:var(--rdg-text-muted);font-size:13px">当前批次 batch_id = {{ batchId }}</span>
        <span v-else style="color:var(--rdg-text-muted);font-size:13px">上传成功后可按批次下载异常清单</span>
      </div>

      <el-table v-if="precheckResult.issues.length > 0" :data="precheckResult.issues" stripe>
        <el-table-column prop="sample_no" label="样本编号" width="120" />
        <el-table-column prop="severity" label="严重度" width="100">
          <template #default="{ row }">
            <el-tag :type="row.severity === 'high' ? 'danger' : row.severity === 'medium' ? 'warning' : 'info'">
              {{ row.severity }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="detail" label="详情" />
        <el-table-column prop="status" label="状态" width="100" />
      </el-table>
    </div>

    <div class="page-card" v-if="batchId">
      <h3>创建数据版本</h3>
      <p style="color:var(--rdg-text-muted);margin:8px 0 16px">
        核对预检结果后可创建草稿版本。重复样本编号只保留首次出现的记录，无法解析的标注框将留空。
        创建后进入发布检查，可执行质检并查看异常。
      </p>
      <el-form :inline="true">
        <el-form-item label="版本号">
          <el-input v-model="versionNo" :disabled="uploading || creating" placeholder="如 V1.2" style="width:160px" />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :disabled="uploading || creating" :loading="creating" @click="createVersion">创建版本</el-button>
          <el-button @click="$router.push(`/datasets/${route.params.id}/versions`)">去版本时间线</el-button>
        </el-form-item>
      </el-form>
      <el-alert v-if="createError" :title="createError" type="error" show-icon :closable="false" style="margin-top:8px" />
    </div>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api from '../api'
import { ElMessage } from '../plugins/services'

const route = useRoute()
const router = useRouter()
const precheckResult = ref(null)
const uploadError = ref('')
const uploading = ref(false)
const creating = ref(false)
const batchId = ref(null)
const versionNo = ref('')
const createError = ref('')
const downloading = ref(false)

/** 下载当前批次的预检异常 CSV（后端按 rows_json 重算并带 UTF-8 BOM） */
const downloadIssues = async () => {
  if (!batchId.value) return
  downloading.value = true
  try {
    const res = await api.get(`/imports/${route.params.id}/batches/${batchId.value}/issues-export`, {
      responseType: 'blob',
    })
    const url = URL.createObjectURL(new Blob([res.data], { type: 'text/csv;charset=utf-8' }))
    const a = document.createElement('a')
    a.href = url
    a.download = `batch-${batchId.value}-issues.csv`
    document.body.appendChild(a)
    a.click()
    document.body.removeChild(a)
    URL.revokeObjectURL(url)
    ElMessage.success('异常清单已下载')
  } catch (e) {
    ElMessage.error(e.apiMessage || '下载异常CSV失败')
  } finally {
    downloading.value = false
  }
}

const suggestVersionNo = async () => {
  try {
    const res = await api.get(`/versions/dataset/${route.params.id}`)
    const versions = res.data.data || []
    let best = null
    versions.forEach((v) => {
      const m = /^V(\d+)\.(\d+)$/.exec(v.version_no || '')
      if (!m) return
      const major = Number(m[1])
      const minor = Number(m[2])
      if (!best || major > best.major || (major === best.major && minor > best.minor)) {
        best = { major, minor }
      }
    })
    versionNo.value = best ? `V${best.major}.${best.minor + 1}` : 'V1.0'
  } catch (e) {
    versionNo.value = 'V1.0'
  }
}

const handleUpload = async (options) => {
  uploading.value = true
  uploadError.value = ''
  precheckResult.value = null
  createError.value = ''
  batchId.value = null
  const formData = new FormData()
  formData.append('file', options.file)
  try {
    const res = await api.post(`/imports/${route.params.id}/upload`, formData, {
      headers: { 'Content-Type': 'multipart/form-data' }
    })
    if (res.data.code === 0) {
      precheckResult.value = res.data.data.precheck
      batchId.value = res.data.data.batch?.batch_id || null
      if (precheckResult.value.valid) {
        ElMessage.success(`预检通过，共 ${precheckResult.value.total_rows} 行`)
      } else {
        ElMessage.warning(`预检发现 ${precheckResult.value.issues.length} 项异常，请查看详情`)
      }
      await suggestVersionNo()
    }
  } catch (e) {
    const detail = e.response?.data?.detail
    uploadError.value = typeof detail === 'string' ? detail : 'CSV 上传失败，请重试'
  } finally {
    uploading.value = false
  }
}

const createVersion = async () => {
  if (uploading.value || creating.value || !batchId.value) return
  if (!/^V\d+\.\d+$/.test(versionNo.value)) {
    createError.value = '版本号格式应为 V1.0 这样的形式'
    return
  }
  creating.value = true
  createError.value = ''
  try {
    const res = await api.post(`/imports/${route.params.id}/create-version`, null, {
      params: { batch_id: batchId.value, version_no: versionNo.value },
    })
    const data = res.data.data
    ElMessage.success(`版本 ${data.version_no} 创建成功，共 ${data.sample_count} 条样本`)
    router.push(`/versions/${data.version_id}/publish`)
  } catch (e) {
    createError.value = e.response?.data?.detail || '创建版本失败'
  } finally {
    creating.value = false
  }
}
</script>
