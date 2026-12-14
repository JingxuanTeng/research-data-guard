<template>
  <div>
    <div class="page-card">
      <h2>AI 只读分析与质量诊断</h2>
      <p style="color:#999;margin-bottom:16px">
        通过受限只读数据库账号与脱敏视图执行查询，自动拦截非 SELECT 语句及用户凭证表访问。
      </p>

      <el-tabs v-model="activeTab">
        <el-tab-pane label="自然语言查数 (Text-to-SQL)" name="t2s">
          <div style="margin-bottom:12px;display:flex;gap:8px;flex-wrap:wrap">
            <el-button
              v-for="preset in presets"
              :key="preset"
              size="small"
              plain
              @click="question = preset"
            >
              {{ preset }}
            </el-button>
          </div>

          <div style="display:flex;gap:12px;align-items:center;margin-bottom:16px;flex-wrap:wrap">
            <el-select v-model="selectedProjectId" placeholder="选择项目" style="width:180px">
              <el-option
                v-for="p in projects"
                :key="p.project_id"
                :label="p.name"
                :value="p.project_id"
              />
            </el-select>
            <el-input
              v-model="question"
              placeholder="输入科研数据集查询问题，如：统计 V1.0 和 V1.1 各个标签的样本数量"
              clearable
              style="flex:1;min-width:260px"
              @keyup.enter="runTextToSql"
            />
            <el-checkbox v-model="useFallbackOnly">仅本地规则</el-checkbox>
            <el-button type="primary" :loading="t2sLoading" @click="runTextToSql">执行分析</el-button>
          </div>

          <el-alert
            v-if="t2sError"
            :title="t2sError"
            type="error"
            show-icon
            :closable="false"
            style="margin-bottom:16px"
          />

          <div v-if="t2sResult">
            <el-descriptions :column="2" border style="margin-bottom:16px">
              <el-descriptions-item label="执行模式">
                <el-tag :type="t2sResult.mode === 'deepseek' ? 'success' : 'info'" effect="dark">
                  {{ t2sResult.mode === 'deepseek' ? 'DeepSeek + 只读校验' : '本地规则兜底' }}
                </el-tag>
              </el-descriptions-item>
              <el-descriptions-item label="返回行数">{{ t2sResult.row_count }}</el-descriptions-item>
              <el-descriptions-item label="查询说明" :span="2">{{ t2sResult.explanation }}</el-descriptions-item>
              <el-descriptions-item label="执行 SQL" :span="2">
                <code style="word-break:break-all;color:#303133">{{ t2sResult.sql }}</code>
              </el-descriptions-item>
            </el-descriptions>

            <el-table :data="t2sResult.rows" stripe border max-height="420">
              <el-table-column
                v-for="col in t2sResult.columns"
                :key="col"
                :prop="col"
                :label="col"
                min-width="120"
              />
            </el-table>
          </div>
        </el-tab-pane>

        <el-tab-pane label="版本质量诊断报告" name="report">
          <div style="display:flex;gap:12px;align-items:center;margin-bottom:16px">
            <el-select v-model="selectedVersionId" placeholder="选择数据版本" style="width:300px">
              <el-option
                v-for="v in versions"
                :key="v.version_id"
                :label="`${v.dataset_name} / ${v.version_no} (${v.status})`"
                :value="v.version_id"
              />
            </el-select>
            <el-checkbox v-model="reportFallbackOnly">仅本地模板</el-checkbox>
            <el-button type="primary" :loading="reportLoading" :disabled="!selectedVersionId" @click="runQualityReport">
              生成质量诊断
            </el-button>
          </div>

          <div v-if="reportResult">
            <el-alert
              :title="reportResult.summary"
              type="info"
              show-icon
              :closable="false"
              style="margin-bottom:16px"
            />
            <h4 style="margin-bottom:8px">处理建议</h4>
            <ul style="padding-left:20px;margin-bottom:16px;color:#606266;line-height:1.8">
              <li v-for="(rec, idx) in reportResult.recommendations" :key="idx">{{ rec }}</li>
            </ul>
            <el-row :gutter="16">
              <el-col :span="12">
                <h4 style="margin-bottom:8px">标签分布</h4>
                <el-table :data="reportResult.facts.label_distribution" stripe border size="small">
                  <el-table-column prop="label" label="标签" />
                  <el-table-column prop="cnt" label="样本数" width="100" />
                </el-table>
              </el-col>
              <el-col :span="12">
                <h4 style="margin-bottom:8px">质检异常汇总</h4>
                <el-table :data="reportResult.facts.quality_issues" stripe border size="small">
                  <el-table-column prop="rule_name" label="规则" />
                  <el-table-column prop="severity" label="严重度" width="90" />
                  <el-table-column prop="issue_status" label="状态" width="90" />
                  <el-table-column prop="issue_count" label="数量" width="80" />
                </el-table>
              </el-col>
            </el-row>
          </div>
        </el-tab-pane>
      </el-tabs>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import api from '../api'
import { ElMessage } from '../plugins/services'

const activeTab = ref('t2s')
const projects = ref([])
const selectedProjectId = ref(null)
const question = ref('统计 V1.0 和 V1.1 各个标签的样本数量')
const useFallbackOnly = ref(false)
const t2sLoading = ref(false)
const t2sError = ref('')
const t2sResult = ref(null)

const presets = [
  '统计 V1.0 和 V1.1 各个标签的样本数量',
  '查询各版本质检规则异常统计',
  '对比实验 E1 和 E2 的指标提升幅度',
  '删除所有样本数据',
]

const versions = ref([])
const selectedVersionId = ref(null)
const reportFallbackOnly = ref(false)
const reportLoading = ref(false)
const reportResult = ref(null)

const runTextToSql = async () => {
  if (!question.value.trim()) return
  t2sLoading.value = true
  t2sError.value = ''
  try {
    const res = await api.post('/ai/text-to-sql', {
      question: question.value.trim(),
      project_id: selectedProjectId.value,
      use_fallback_only: useFallbackOnly.value,
    })
    t2sResult.value = res.data.data
  } catch (e) {
    t2sResult.value = null
    t2sError.value = e.response?.data?.detail || '分析失败'
  } finally {
    t2sLoading.value = false
  }
}

const loadInitialData = async () => {
  try {
    const [pRes, dsRes] = await Promise.all([api.get('/projects'), api.get('/datasets')])
    projects.value = pRes.data.data || []
    if (projects.value.length > 0) {
      selectedProjectId.value = projects.value[0].project_id
    }
    const dsList = dsRes.data.data || []
    const versionGroups = await Promise.all(
      dsList.map(async (ds) => {
        const vRes = await api.get(`/versions/dataset/${ds.dataset_id}`)
        return (vRes.data.data || []).map((v) => ({ ...v, dataset_name: ds.name }))
      })
    )
    versions.value = versionGroups.flat()
    if (versions.value.length > 0) {
      selectedVersionId.value = versions.value[0].version_id
    }
  } catch (e) {
    console.error('加载项目或版本失败', e)
  }
}

const runQualityReport = async () => {
  if (!selectedVersionId.value) return
  reportLoading.value = true
  try {
    const res = await api.post('/ai/quality-report', {
      version_id: selectedVersionId.value,
      use_fallback_only: reportFallbackOnly.value,
    })
    reportResult.value = res.data.data
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '诊断报告生成失败')
  } finally {
    reportLoading.value = false
  }
}

onMounted(loadInitialData)
</script>
