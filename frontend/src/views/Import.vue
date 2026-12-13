<template>
  <div>
    <div class="page-card">
      <h2>数据导入</h2>
      <p style="color:#999;margin-bottom:16px">支持CSV格式，表头必须包含：sample_no, image_path, label, bbox_json</p>
      <el-upload
        drag
        :auto-upload="true"
        :show-file-list="false"
        accept=".csv"
        :http-request="handleUpload"
      >
        <el-icon class="el-icon--upload"><UploadFilled /></el-icon>
        <div class="el-upload__text">拖拽CSV文件到此处或 <em>点击上传</em></div>
        <template #tip>
          <div class="el-upload__tip">错误表头将返回422，不入库</div>
        </template>
      </el-upload>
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
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { useRoute } from 'vue-router'
import api from '../api'
import { ElMessage } from 'element-plus'

const route = useRoute()
const precheckResult = ref(null)
const precheckLoading = ref(false)

const handleUpload = async (options) => {
  precheckLoading.value = true
  const formData = new FormData()
  formData.append('file', options.file)
  try {
    const res = await api.post(`/imports/${route.params.id}/upload`, formData, {
      headers: { 'Content-Type': 'multipart/form-data' }
    })
    if (res.data.code === 0) {
      precheckResult.value = res.data.data.precheck
      ElMessage.success(`导入成功，共${precheckResult.value.total_rows}行`)
    }
  } catch (e) {
    if (e.response?.status === 422) {
      ElMessage.error(`表头不匹配：${e.response.data.detail}`)
      precheckResult.value = { valid: false, total_rows: 0, issues: [], error_msg: e.response.data.detail }
    } else {
      ElMessage.error('导入失败')
    }
  } finally {
    precheckLoading.value = false
  }
}
</script>
