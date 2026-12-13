<template>
  <div>
    <div class="page-card">
      <h2>版本时间线</h2>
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
                <p style="color:#999;margin:4px 0">
                  状态: <el-tag :type="v.status === 'released' ? 'success' : 'warning'" size="small">{{ v.status }}</el-tag>
                  | 样本数: {{ v.sample_count }}
                  | Open异常: {{ v.issue_open_count }}
                </p>
              </div>
              <div>
                <el-button size="small" @click="$router.push(`/versions/${v.version_id}/issues`)">质检看板</el-button>
                <el-button v-if="v.status === 'draft'" size="small" type="success" @click="$router.push(`/versions/${v.version_id}/publish`)">发布</el-button>
              </div>
            </div>
          </el-card>
        </el-timeline-item>
      </el-timeline>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import api from '../api'
import { ElMessage } from 'element-plus'

const route = useRoute()
const versions = ref([])

const formatDate = (d) => d ? new Date(d).toLocaleString('zh-CN') : '-'

const fetchVersions = async () => {
  try {
    const res = await api.get(`/versions/dataset/${route.params.id}`)
    versions.value = res.data.data || []
  } catch (e) {
    ElMessage.error('加载版本列表失败')
  }
}
onMounted(fetchVersions)
</script>
