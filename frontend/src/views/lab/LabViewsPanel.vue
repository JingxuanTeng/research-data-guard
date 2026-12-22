<template>
  <div class="panel">
    <el-alert v-if="errorMsg" type="error" :title="errorMsg" show-icon :closable="false" class="mb" />

    <div class="lv-actions">
      <el-tooltip :content="isAdmin ? 'CREATE OR REPLACE VIEW v_lab_dataset_basic（单表投影，可更新）' : '需管理员'" :disabled="isAdmin">
        <span>
          <el-button :disabled="!isAdmin || !!busy" :loading="busy === 'ensure'" @click="ensureView">
            创建 / 重建视图
          </el-button>
        </span>
      </el-tooltip>
      <el-button :disabled="!!busy" :loading="busy === 'query'" @click="demoQuery">
        查询视图
      </el-button>
      <el-input
        v-model="desc"
        class="lv-desc"
        placeholder="输入 id=1 的新 description（1~200 字）"
        maxlength="200"
        show-word-limit
        clearable
        :disabled="!isAdmin || !!busy"
      />
      <el-tooltip :content="isAdmin ? 'UPDATE v_lab_dataset_basic SET description=… WHERE id=1' : '需管理员'" :disabled="isAdmin">
        <span>
          <el-button type="primary" :disabled="!isAdmin || !!busy" :loading="busy === 'update'" @click="demoUpdate">
            更新 id=1
          </el-button>
        </span>
      </el-tooltip>
      <el-tooltip :content="isAdmin ? '把 id=1 的 name / description 复原为种子文本' : '需管理员'" :disabled="isAdmin">
        <span>
          <el-button :disabled="!isAdmin || !!busy" :loading="busy === 'reset'" @click="demoReset">
            一键复原 id=1
          </el-button>
        </span>
      </el-tooltip>
    </div>

    <el-row :gutter="14">
      <el-col :xs="24" :lg="12">
        <el-card shadow="never" class="lv-card">
          <template #header><span class="card-title">更新结果（视图 ⇄ 基表 同步验证）</span></template>
          <el-empty v-if="!updateResult" description="点「更新 id=1」后展示 affected_rows / synced / 视图行与基表行" :image-size="56" />
          <template v-else>
            <div class="kv-line">
              <el-tag v-if="updateResult.synced" type="success">同步变化 ✓</el-tag>
              <el-tag v-else type="danger">未同步</el-tag>
              <el-tag>affected_rows {{ updateResult.affected_rows }}</el-tag>
              <el-tag effect="plain">{{ updateResult.duration_ms }} ms</el-tag>
            </div>
            <div class="mono sql-box">{{ updateResult.sql }}</div>
            <el-descriptions :column="1" border size="small">
              <el-descriptions-item label="视图行 description">{{ updateResult.view_row && updateResult.view_row.description }}</el-descriptions-item>
              <el-descriptions-item label="基表行 description">{{ updateResult.base_row && updateResult.base_row.description }}</el-descriptions-item>
              <el-descriptions-item label="更新前 description">{{ updateResult.old_description }}</el-descriptions-item>
            </el-descriptions>
          </template>
        </el-card>
      </el-col>
      <el-col :xs="24" :lg="12">
        <el-card shadow="never" class="lv-card">
          <template #header><span class="card-title">最近一次查询结果</span></template>
          <el-empty v-if="!queryResult" description="点「查询视图」执行 SELECT * FROM v_lab_dataset_basic" :image-size="56" />
          <template v-else>
            <div class="kv-line">
              <el-tag>{{ queryResult.row_count }} 行</el-tag>
              <el-tag effect="plain">{{ queryResult.duration_ms }} ms</el-tag>
            </div>
            <div class="mono sql-box">{{ queryResult.sql }}</div>
            <el-table :data="queryResult.rows" size="small" stripe>
              <el-table-column
                v-for="col in queryResult.columns"
                :key="col"
                :prop="col"
                :label="col"
                min-width="110"
                show-overflow-tooltip
              />
            </el-table>
          </template>
        </el-card>
      </el-col>
    </el-row>

    <div v-if="resetResult" class="lv-reset-line">
      <el-tag v-if="resetResult.synced" type="success">复位后视图与基表一致 ✓</el-tag>
      <el-tag v-else type="danger">复位后不一致</el-tag>
      <span class="muted">reset_ids = {{ resetResult.reset_ids.join(', ') }} · {{ resetResult.duration_ms }} ms</span>
    </div>

    <div class="sec-head">
      <h3>视图清单（{{ views.length }} 个 = 13 业务视图 + 1 实验视图）</h3>
      <el-button size="small" :loading="loading" @click="loadViews">
        <Glyph name="refresh" :size="13" />&nbsp;刷新
      </el-button>
    </div>
    <el-table :data="views" v-loading="loading" stripe size="small">
      <el-table-column prop="name" label="视图名" min-width="190" />
      <el-table-column prop="row_count" label="行数" width="82" align="right" />
      <el-table-column label="来源 / 更新性" min-width="230">
        <template #default="{ row }">
          <el-tag v-if="row.is_lab_view" type="success" size="small">本轮新增 · 可更新</el-tag>
          <el-tag v-else-if="row.updatable" type="warning" size="small">可更新视图</el-tag>
          <el-tag v-else type="info" size="small">只读视图</el-tag>
          <span class="muted src-script">{{ row.source_script }}</span>
        </template>
      </el-table-column>
      <el-table-column prop="summary" label="说明" min-width="260" show-overflow-tooltip />
      <el-table-column label="操作" width="96" fixed="right">
        <template #default="{ row }">
          <el-button size="small" link type="primary" :loading="defLoading === row.name" @click="loadDefinition(row.name)">
            定义
          </el-button>
        </template>
      </el-table-column>
    </el-table>

    <el-collapse v-if="definition" v-model="defOpen" class="mt">
      <el-collapse-item :title="`SHOW CREATE VIEW ${definition.view}`" name="def">
        <div v-if="definition.error" class="err-text">{{ definition.error }}</div>
        <pre v-else class="mono ddl-box">{{ definition.ddl }}</pre>
      </el-collapse-item>
    </el-collapse>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import api, { errorMessage } from '../../api'
import { ElMessage } from '../../plugins/services'
import { useUserStore } from '../../stores/user'
import Glyph from '../../components/Glyph.vue'

const account = useUserStore()
const isAdmin = computed(() => account.userInfo?.role === 'admin' && account.userInfo?.user_id != null)

const views = ref([])
const loading = ref(false)
const busy = ref('')
const desc = ref('演示：通过 v_lab_dataset_basic 更新描述（写回基表 lab_view_dataset）')
const updateResult = ref(null)
const resetResult = ref(null)
const queryResult = ref(null)
const errorMsg = ref('')
const definition = ref(null)
const defLoading = ref('')
const defOpen = ref(['def'])

/** GET /lab/views：14 个视图的行数 / 可更新性 / 来源脚本 */
async function loadViews() {
  loading.value = true
  errorMsg.value = ''
  try {
    const { data } = await api.get('/lab/views')
    views.value = data.data.items || []
  } catch (e) {
    errorMsg.value = errorMessage(e, '加载视图清单失败')
  } finally {
    loading.value = false
  }
}

/** POST /lab/views/ensure（admin）：CREATE OR REPLACE VIEW v_lab_dataset_basic */
async function ensureView() {
  busy.value = 'ensure'
  errorMsg.value = ''
  try {
    const { data } = await api.post('/lab/views/ensure')
    ElMessage.success(`视图已创建 / 重建：${data.data.view}（${data.data.duration_ms} ms）`)
    await loadViews()
  } catch (e) {
    errorMsg.value = errorMessage(e, '创建视图失败')
  } finally {
    busy.value = ''
  }
}

/** POST /lab/views/demo/query：SELECT * FROM v_lab_dataset_basic */
async function demoQuery() {
  busy.value = 'query'
  errorMsg.value = ''
  try {
    const { data } = await api.post('/lab/views/demo/query')
    queryResult.value = data.data
  } catch (e) {
    errorMsg.value = errorMessage(e, '查询视图失败')
  } finally {
    busy.value = ''
  }
}

/** POST /lab/views/demo/update（admin）：通过视图 UPDATE id=1 的 description */
async function demoUpdate() {
  const text = (desc.value || '').trim()
  if (!text) {
    ElMessage.warning('请先输入新的 description')
    return
  }
  busy.value = 'update'
  errorMsg.value = ''
  try {
    const { data } = await api.post('/lab/views/demo/update', { id: 1, description: text })
    updateResult.value = data.data
    resetResult.value = null
    ElMessage.success('更新成功：视图 → 基表 同步写入')
    await loadViews()
  } catch (e) {
    errorMsg.value = errorMessage(e, '更新视图失败')
  } finally {
    busy.value = ''
  }
}

/** POST /lab/views/demo/reset（admin）：把 id=1 复原为种子文本 */
async function demoReset() {
  busy.value = 'reset'
  errorMsg.value = ''
  try {
    const { data } = await api.post('/lab/views/demo/reset', { id: 1 })
    resetResult.value = data.data
    updateResult.value = null
    ElMessage.success('id=1 已复原为种子文本')
    await loadViews()
  } catch (e) {
    errorMsg.value = errorMessage(e, '复原视图数据失败')
  } finally {
    busy.value = ''
  }
}

/** GET /lab/views/{name}/definition：SHOW CREATE VIEW（高权连接；未配置 → 503 文案） */
async function loadDefinition(name) {
  defLoading.value = name
  try {
    const { data } = await api.get(`/lab/views/${encodeURIComponent(name)}/definition`)
    definition.value = { view: name, ddl: data.data.ddl || '', error: '' }
  } catch (e) {
    definition.value = { view: name, ddl: '', error: errorMessage(e, '读取视图定义失败') }
  } finally {
    defLoading.value = ''
    defOpen.value = ['def']
  }
}

onMounted(loadViews)
</script>

<style scoped>
.mb { margin-bottom: 12px; }
.mt { margin-top: 14px; }
.lv-actions { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 14px; }
.lv-desc { width: 340px; max-width: 100%; }
.lv-card { margin-bottom: 14px; }
.card-title { font-weight: 600; font-size: 14px; }
.kv-line { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 8px; }
.sql-box {
  background: #f6f8f7; border: 1px solid var(--line); border-radius: 6px;
  padding: 8px 10px; font-size: 12px; color: #405550; margin-bottom: 10px;
  white-space: pre-wrap; word-break: break-all;
}
.lv-reset-line { display: flex; align-items: center; gap: 8px; margin-bottom: 12px; }
.sec-head { display: flex; justify-content: space-between; align-items: center; margin: 6px 0 10px; }
.sec-head h3 { margin: 0; font-size: 15px; }
.src-script { font-size: 12px; margin-left: 6px; }
.mono { font-family: ui-monospace, SFMono-Regular, Consolas, 'Courier New', monospace; }
.ddl-box {
  background: #f6f8f7; border: 1px solid var(--line); border-radius: 6px;
  padding: 10px 12px; font-size: 12px; white-space: pre-wrap; word-break: break-all;
  max-height: 320px; overflow: auto;
}
.err-text { color: var(--el-color-danger); font-size: 13px; }
.muted { color: var(--muted); font-size: 12px; }
</style>
