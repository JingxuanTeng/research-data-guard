<template>
  <div class="panel">
    <el-alert v-if="errorMsg" type="error" :title="errorMsg" show-icon :closable="false" class="mb" />

    <div class="li-chips">
      <div class="li-chip"><span class="li-chip-num">{{ stats.total }}</span><span class="li-chip-label">业务索引总数</span></div>
      <div class="li-chip"><span class="li-chip-num">{{ stats.unique }}</span><span class="li-chip-label">唯一索引（含主键）</span></div>
      <div class="li-chip"><span class="li-chip-num">{{ stats.composite }}</span><span class="li-chip-label">复合索引（列数 &gt; 1）</span></div>
      <div class="li-chip"><span class="li-chip-num">{{ stats.explicit_idx }}</span><span class="li-chip-label">显式 idx_* 索引</span></div>
    </div>
    <p class="li-note">
      口径：20 张业务表（不含 lab_* / backup_*）= 主键 {{ stats.inline_pk }} + 唯一键 {{ stats.inline_uk }} +
      显式 idx_* {{ stats.explicit_idx }} + 外键自动索引 {{ stats.inline_fk }} = {{ stats.total }}；
      业务表索引类型全部 BTREE，HASH 仅存在于下方 <span class="mono">lab_hash_demo</span>。
    </p>

    <div class="li-filters">
      <el-select v-model="tableFilter" placeholder="全部表" clearable filterable class="li-filter" size="small">
        <el-option v-for="t in tableNames" :key="t" :label="t" :value="t" />
      </el-select>
      <el-select v-model="typeFilter" placeholder="全部类型" clearable class="li-filter" size="small">
        <el-option label="BTREE" value="BTREE" />
        <el-option label="HASH" value="HASH" />
      </el-select>
      <el-select v-model="sourceFilter" placeholder="全部来源" clearable class="li-filter" size="small">
        <el-option v-for="s in SOURCE_OPTIONS" :key="s.value" :label="s.label" :value="s.value" />
      </el-select>
      <span class="muted">显示 {{ filtered.length }} / {{ items.length }} 条</span>
      <el-button size="small" :loading="loading" @click="loadAll">
        <Glyph name="refresh" :size="13" />&nbsp;刷新
      </el-button>
    </div>

    <el-table :data="filtered" v-loading="loading" stripe size="small" max-height="420">
      <el-table-column prop="table_name" label="表" min-width="150" fixed="left" />
      <el-table-column prop="index_name" label="索引名" min-width="190" />
      <el-table-column label="类型" width="84">
        <template #default="{ row }">
          <el-tag :type="row.index_type === 'HASH' ? 'danger' : 'info'" size="small" :effect="row.index_type === 'HASH' ? 'dark' : 'light'">
            {{ row.index_type }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="唯一" width="66" align="center">
        <template #default="{ row }">
          <el-tag v-if="row.unique" type="success" size="small" effect="plain">唯一</el-tag>
          <span v-else class="muted">—</span>
        </template>
      </el-table-column>
      <el-table-column label="列" min-width="190">
        <template #default="{ row }">{{ row.columns.join(', ') }}</template>
      </el-table-column>
      <el-table-column prop="source_label" label="来源" min-width="150" />
    </el-table>

    <el-card shadow="never" class="li-hash-card">
      <template #header>
        <div class="li-hash-head">
          <span class="card-title">HASH 索引实证 · <span class="mono">lab_hash_demo</span>（MEMORY 引擎）</span>
          <el-tooltip :content="isAdmin ? '清空并重插 5 行种子（MEMORY 表重启后行会清空）' : '需管理员'" :disabled="isAdmin">
            <span>
              <el-button size="small" :disabled="!isAdmin || reseeding" :loading="reseeding" @click="reseed">
                重建 HASH 演示数据
              </el-button>
            </span>
          </el-tooltip>
        </div>
      </template>

      <el-alert v-if="hash && hash.rows === 0" type="warning" show-icon :closable="false" class="mb"
        :title="hash.hint || 'lab_hash_demo 当前 0 行：MEMORY 表在实例重启后行数据会清空（索引结构仍在），请点「重建 HASH 演示数据」'" />

      <template v-if="hash">
        <div class="kv-line">
          <el-tag type="danger" effect="dark">HASH 索引数 {{ hash.hash_index_count }}</el-tag>
          <el-tag>引擎 {{ hash.engine }}</el-tag>
          <el-tag>当前 {{ hash.rows }} 行</el-tag>
          <el-tag effect="plain">{{ hash.duration_ms }} ms</el-tag>
        </div>

        <el-table :data="hash.indexes" size="small" border class="mb">
          <el-table-column prop="index_name" label="索引名" min-width="160" />
          <el-table-column label="index_type（information_schema.STATISTICS）" width="270">
            <template #default="{ row }">
              <el-tag :type="row.index_type === 'HASH' ? 'danger' : 'info'" size="small" :effect="row.index_type === 'HASH' ? 'dark' : 'light'">
                {{ row.index_type }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="列" min-width="130">
            <template #default="{ row }">{{ row.columns.join(', ') }}</template>
          </el-table-column>
          <el-table-column prop="cardinality" label="cardinality" width="110" align="right" />
        </el-table>

        <el-collapse v-model="openParts" class="mb">
          <el-collapse-item title="EXPLAIN 对照：普通查询 vs FORCE INDEX（HASH）" name="explain">
            <div class="sub-title">EXPLAIN · {{ hash.explain.sql }}</div>
            <el-table :data="hash.explain.rows" size="small" border class="mb">
              <el-table-column prop="type" label="type" width="80" />
              <el-table-column prop="possible_keys" label="possible_keys" min-width="140" />
              <el-table-column prop="key" label="key" min-width="140" />
              <el-table-column prop="key_len" label="key_len" width="86" />
              <el-table-column prop="rows" label="rows" width="72" align="right" />
              <el-table-column prop="Extra" label="Extra" min-width="150" show-overflow-tooltip />
            </el-table>
            <div class="sub-title">EXPLAIN · {{ hash.explain_forced.sql }}</div>
            <el-table :data="hash.explain_forced.rows" size="small" border class="mb">
              <el-table-column prop="type" label="type" width="80" />
              <el-table-column prop="possible_keys" label="possible_keys" min-width="140" />
              <el-table-column prop="key" label="key" min-width="140" />
              <el-table-column prop="key_len" label="key_len" width="86" />
              <el-table-column prop="rows" label="rows" width="72" align="right" />
              <el-table-column prop="Extra" label="Extra" min-width="150" show-overflow-tooltip />
            </el-table>
            <div class="sub-title">
              BTREE 对照：{{ hash.btree_contrast.table }} · {{ hash.btree_contrast.index_name }}（{{ hash.btree_contrast.index_type }}）
            </div>
            <el-table :data="hash.btree_contrast.explain.rows" size="small" border>
              <el-table-column prop="type" label="type" width="80" />
              <el-table-column prop="possible_keys" label="possible_keys" min-width="140" />
              <el-table-column prop="key" label="key" min-width="160" />
              <el-table-column prop="key_len" label="key_len" width="86" />
              <el-table-column prop="rows" label="rows" width="72" align="right" />
              <el-table-column prop="Extra" label="Extra" min-width="170" show-overflow-tooltip />
            </el-table>
            <p class="muted li-hash-note">{{ hash.note }}</p>
          </el-collapse-item>
          <el-collapse-item title="SHOW INDEX 原始输出" name="show">
            <el-table :data="hash.show_index" size="small" border>
              <el-table-column prop="table" label="Table" min-width="110" />
              <el-table-column prop="key_name" label="Key_name" min-width="150" />
              <el-table-column prop="column_name" label="Column_name" min-width="110" />
              <el-table-column prop="index_type" label="Index_type" width="100" />
              <el-table-column prop="non_unique" label="Non_unique" width="100" align="right" />
              <el-table-column prop="cardinality" label="Cardinality" width="110" align="right" />
            </el-table>
          </el-collapse-item>
        </el-collapse>
      </template>
      <el-empty v-else description="HASH 证据加载中…" :image-size="56" />
    </el-card>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import api, { errorMessage } from '../../api'
import { ElMessage } from '../../plugins/services'
import { useUserStore } from '../../stores/user'
import Glyph from '../../components/Glyph.vue'

const SOURCE_OPTIONS = [
  { value: 'explicit_idx', label: '显式 idx_*（18）' },
  { value: 'inline_pk', label: '内联主键（20）' },
  { value: 'inline_uk', label: '内联唯一键（9）' },
  { value: 'inline_fk', label: '外键自动索引（14）' },
]

const account = useUserStore()
const isAdmin = computed(() => account.userInfo?.role === 'admin' && account.userInfo?.user_id != null)

const items = ref([])
const stats = ref({ total: 0, unique: 0, composite: 0, explicit_idx: 0, inline_pk: 0, inline_uk: 0, inline_fk: 0 })
const hash = ref(null)
const loading = ref(false)
const reseeding = ref(false)
const errorMsg = ref('')
const tableFilter = ref('')
const typeFilter = ref('')
const sourceFilter = ref('')
const openParts = ref(['explain'])

const tableNames = computed(() => [...new Set(items.value.map((i) => i.table_name))].sort())
const filtered = computed(() => items.value.filter((i) => (
  (!tableFilter.value || i.table_name === tableFilter.value) &&
  (!typeFilter.value || i.index_type === typeFilter.value) &&
  (!sourceFilter.value || i.source === sourceFilter.value)
)))

/** GET /lab/indexes + GET /lab/indexes/hash */
async function loadAll() {
  loading.value = true
  errorMsg.value = ''
  try {
    const [idxRes, hashRes] = await Promise.all([
      api.get('/lab/indexes'),
      api.get('/lab/indexes/hash'),
    ])
    items.value = idxRes.data.data.items || []
    stats.value = idxRes.data.data.stats || stats.value
    hash.value = hashRes.data.data
  } catch (e) {
    errorMsg.value = errorMessage(e, '加载索引统计失败')
  } finally {
    loading.value = false
  }
}

/** POST /lab/indexes/hash/reseed（admin）：清空重插 5 行（MEMORY） */
async function reseed() {
  reseeding.value = true
  errorMsg.value = ''
  try {
    const { data } = await api.post('/lab/indexes/hash/reseed')
    ElMessage.success(`HASH 演示数据已重建：${data.data.rows_before} → ${data.data.rows_after} 行（${data.data.duration_ms} ms）`)
    await loadAll()
  } catch (e) {
    errorMsg.value = errorMessage(e, '重建 HASH 演示数据失败')
  } finally {
    reseeding.value = false
  }
}

onMounted(loadAll)
</script>

<style scoped>
.mb { margin-bottom: 12px; }
.mono { font-family: ui-monospace, SFMono-Regular, Consolas, 'Courier New', monospace; }
.li-chips { display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 10px; }
.li-chip {
  flex: 1 1 150px; min-width: 150px; padding: 10px 14px; border-radius: 10px;
  background: #f4faf7; border: 1px solid #d6ece2; display: flex; flex-direction: column;
}
.li-chip-num { font-size: 24px; font-weight: 700; color: var(--green); line-height: 1.2; }
.li-chip-label { font-size: 12px; color: var(--muted); }
.li-note { font-size: 12px; color: var(--muted); margin: 0 0 10px; }
.li-filters { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 10px; }
.li-filter { width: 190px; }
.li-hash-card { margin-top: 16px; }
.li-hash-head { display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; }
.card-title { font-weight: 600; font-size: 14px; }
.kv-line { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 10px; }
.sub-title { font-size: 12px; color: #405550; margin: 8px 0 4px; word-break: break-all; }
.li-hash-note { margin-top: 8px; }
.muted { color: var(--muted); font-size: 12px; }
</style>
