<template>
  <div class="panel">
    <el-alert v-if="errorMsg" type="error" :title="errorMsg" show-icon :closable="false" class="mb" />

    <div class="sec-head">
      <h3>
        GeoNames 城市数据 <span v-if="hash">{{ number(hash.rows) }} 条记录</span>
      </h3>
      <div class="query-actions">
        <el-select
          v-if="hash?.cities"
          aria-label="查询城市"
          :model-value="hash.city?.bucket_key"
          :disabled="loading || reseeding || !hash.ready"
          @change="selectCity"
        >
          <el-option v-for="c in hash.cities" :key="c.id" :label="c.name" :value="c.id" />
        </el-select>
        <el-button :loading="loading" :disabled="reseeding" @click="measure()">重新测量</el-button>
      </div>
    </div>
    <div v-if="hash?.city" class="city-data">
      <span
        >地名编号 <b>{{ hash.city.bucket_key }}</b></span
      >
      <span
        >国家或地区 <b>{{ hash.city.payload }}</b></span
      >
      <span
        >纬度 / 经度 <b>{{ hash.city.latitude }} / {{ hash.city.longitude }}</b></span
      >
      <span
        >人口 <b>{{ number(hash.city.population) }}</b></span
      >
    </div>
    <div v-if="!hash && loading" class="lab-note" role="status">正在交替测量全表扫描与 HASH 查询…</div>
    <template v-if="hash?.ready">
      <div class="bench" :aria-busy="loading">
        <div v-for="(r, i) in hash.benchmark" :key="i">
          <span>{{ i ? '使用 HASH 索引' : '全表扫描' }}</span>
          <b>{{ r.median_ms.toFixed(4) }} <small>ms</small></b>
          <div class="bar-track"><div :style="{ width: (r.median_ms / maxTime) * 100 + '%' }"></div></div>
          <p>预计扫描 {{ number(r.plan.rows) }} 行 · 实际命中 {{ number(r.matches) }} 行</p>
          <p>{{ r.plan.type }} · {{ r.plan.key || '未使用索引' }}</p>
        </div>
      </div>
      <div v-if="comparison" class="lab-feedback" :class="{ failed: !comparison.ok }" role="status">
        <strong>{{ comparison.text }}</strong> {{ comparison.reason }}
      </div>
      <p class="lab-note">
        按地名编号 <code>bucket_key = {{ hash.city.bucket_key }}</code> 等值查询。两组各预热 1 次，交替测量
        {{ hash.rounds }} 次，取含数据库往返的耗时中位数。扫描行数是 EXPLAIN 估计值。
      </p>
    </template>
    <p class="source-note">
      数据节选自 <a href="https://www.geonames.org/" target="_blank" rel="noopener noreferrer">GeoNames</a>
      <a href="https://download.geonames.org/export/dump/readme.txt" target="_blank" rel="noopener noreferrer"
        >cities1000</a
      >
      · 2026-12-28 快照 · 保留五个字段 ·
      <a href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noopener noreferrer">CC BY 4.0</a>
    </p>
    <details class="lab-more" :open="hash && !hash.ready">
      <summary>HASH 实验表 · 重建数据与执行计划</summary>
      <el-card shadow="never" class="li-hash-card">
        <template #header>
          <div class="li-hash-head">
            <span class="card-title">HASH 索引实证 · <span class="mono">lab_hash_demo</span>（MEMORY 引擎）</span>
            <el-tooltip
              :content="isAdmin ? '使用项目内的 GeoNames 快照重新加载实验表' : '需管理员'"
              :disabled="isAdmin"
            >
              <span>
                <el-button
                  size="small"
                  :disabled="!isAdmin || reseeding || loading"
                  :loading="reseeding"
                  @click="reseed"
                >
                  重建 HASH 演示数据
                </el-button>
              </span>
            </el-tooltip>
          </div>
        </template>

        <el-alert
          v-if="hash && !hash.ready"
          type="warning"
          show-icon
          :closable="false"
          class="mb"
          :title="
            hash.hint ||
            'lab_hash_demo 当前 0 行：MEMORY 表在实例重启后行数据会清空（索引结构仍在），请点「重建 HASH 演示数据」'
          "
        />

        <template v-if="hash">
          <div class="kv-line">
            <el-tag type="danger" effect="dark">HASH 索引数 {{ hash.hash_index_count }}</el-tag>
            <el-tag>引擎 {{ hash.engine }}</el-tag>
            <el-tag>当前 {{ number(hash.rows) }} 行</el-tag>
            <el-tag effect="plain">{{ hash.duration_ms }} ms</el-tag>
          </div>

          <el-table :data="hash.indexes" size="small" border class="mb">
            <el-table-column prop="index_name" label="索引名" min-width="160" />
            <el-table-column label="index_type（information_schema.STATISTICS）" width="270">
              <template #default="{ row }">
                <el-tag
                  :type="row.index_type === 'HASH' ? 'danger' : 'info'"
                  size="small"
                  :effect="row.index_type === 'HASH' ? 'dark' : 'light'"
                >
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
            <el-collapse-item title="执行计划对比 · 忽略索引、指定 HASH、默认查询与 BTREE" name="explain">
              <template v-if="hash.benchmark?.length">
                <div class="sub-title">全表扫描 · EXPLAIN {{ hash.benchmark[0].sql }}</div>
                <el-table :data="[hash.benchmark[0].plan]" size="small" border class="mb">
                  <el-table-column prop="type" label="type" width="80" />
                  <el-table-column prop="possible_keys" label="possible_keys" min-width="140" />
                  <el-table-column prop="key" label="key" min-width="140" />
                  <el-table-column prop="key_len" label="key_len" width="86" />
                  <el-table-column prop="rows" label="rows" width="95" align="right" />
                  <el-table-column prop="Extra" label="Extra" min-width="150" show-overflow-tooltip />
                </el-table>
              </template>
              <div class="sub-title">默认查询 · {{ hash.explain.sql }}</div>
              <el-table :data="hash.explain.rows" size="small" border class="mb">
                <el-table-column prop="type" label="type" width="80" />
                <el-table-column prop="possible_keys" label="possible_keys" min-width="140" />
                <el-table-column prop="key" label="key" min-width="140" />
                <el-table-column prop="key_len" label="key_len" width="86" />
                <el-table-column prop="rows" label="rows" width="95" align="right" />
                <el-table-column prop="Extra" label="Extra" min-width="150" show-overflow-tooltip />
              </el-table>
              <div class="sub-title">指定 HASH · {{ hash.explain_forced.sql }}</div>
              <el-table :data="hash.explain_forced.rows" size="small" border class="mb">
                <el-table-column prop="type" label="type" width="80" />
                <el-table-column prop="possible_keys" label="possible_keys" min-width="140" />
                <el-table-column prop="key" label="key" min-width="140" />
                <el-table-column prop="key_len" label="key_len" width="86" />
                <el-table-column prop="rows" label="rows" width="95" align="right" />
                <el-table-column prop="Extra" label="Extra" min-width="150" show-overflow-tooltip />
              </el-table>
              <div class="sub-title">
                BTREE 对照：{{ hash.btree_contrast.table }} · {{ hash.btree_contrast.index_name }}（{{
                  hash.btree_contrast.index_type
                }}）
              </div>
              <el-table :data="hash.btree_contrast.explain.rows" size="small" border>
                <el-table-column prop="type" label="type" width="80" />
                <el-table-column prop="possible_keys" label="possible_keys" min-width="140" />
                <el-table-column prop="key" label="key" min-width="160" />
                <el-table-column prop="key_len" label="key_len" width="86" />
                <el-table-column prop="rows" label="rows" width="95" align="right" />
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
    </details>
    <details class="lab-more">
      <summary>业务索引清单与筛选（{{ stats.total }}）</summary>
      <div class="li-chips">
        <div class="li-chip">
          <span class="li-chip-num">{{ stats.total }}</span
          ><span class="li-chip-label">业务索引总数</span>
        </div>
        <div class="li-chip">
          <span class="li-chip-num">{{ stats.unique }}</span
          ><span class="li-chip-label">唯一索引（含主键）</span>
        </div>
        <div class="li-chip">
          <span class="li-chip-num">{{ stats.composite }}</span
          ><span class="li-chip-label">复合索引（列数 &gt; 1）</span>
        </div>
        <div class="li-chip">
          <span class="li-chip-num">{{ stats.explicit_idx }}</span
          ><span class="li-chip-label">显式 idx_* 索引</span>
        </div>
      </div>
      <p class="li-note">
        口径：20 张业务表（不含 lab_* / backup_*）= 主键 {{ stats.inline_pk }} + 唯一键 {{ stats.inline_uk }} + 显式
        idx_* {{ stats.explicit_idx }} + 外键自动索引 {{ stats.inline_fk }} = {{ stats.total }}； 业务表索引类型全部
        BTREE，HASH 仅存在于 <span class="mono">lab_hash_demo</span>。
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
        <el-button size="small" :loading="loading" @click="loadAll()">
          <Glyph name="refresh" :size="13" />&nbsp;刷新
        </el-button>
      </div>

      <el-table :data="filtered" v-loading="loading" stripe size="small" max-height="420">
        <el-table-column prop="table_name" label="表" min-width="150" fixed="left" />
        <el-table-column prop="index_name" label="索引名" min-width="190" />
        <el-table-column label="类型" width="84">
          <template #default="{ row }">
            <el-tag
              :type="row.index_type === 'HASH' ? 'danger' : 'info'"
              size="small"
              :effect="row.index_type === 'HASH' ? 'dark' : 'light'"
            >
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
    </details>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import api, { errorMessage } from '../../api'
import { ElMessage } from '../../plugins/services'
import { useUserStore } from '../../stores/user'
import Glyph from '../../components/Glyph.vue'
import { useLab } from './labBook'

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
const filtered = computed(() =>
  items.value.filter(
    (i) =>
      (!tableFilter.value || i.table_name === tableFilter.value) &&
      (!typeFilter.value || i.index_type === typeFilter.value) &&
      (!sourceFilter.value || i.source === sourceFilter.value),
  ),
)

/** GET /lab/indexes + GET /lab/indexes/hash */
const number = (n) => (n == null ? '—' : n.toLocaleString('zh-CN'))
const maxTime = computed(() => Math.max(...hash.value.benchmark.map((r) => r.median_ms), 0.0001))
function selectCity(cityId) {
  return measure(cityId)
}
async function loadAll(cityId = hash.value?.city?.bucket_key) {
  loading.value = true
  errorMsg.value = ''
  try {
    const [idxRes, hashRes] = await Promise.all([
      api.get('/lab/indexes'),
      api.get('/lab/indexes/hash', { params: { city_id: cityId } }),
    ])
    items.value = idxRes.data.data.items || []
    stats.value = idxRes.data.data.stats || stats.value
    hash.value = hashRes.data.data
    return true
  } catch (e) {
    errorMsg.value = errorMessage(e, '加载索引统计失败')
  } finally {
    loading.value = false
  }
}

/** POST /lab/indexes/hash/reseed（admin）：从本地 GeoNames 快照重建（MEMORY） */
async function reseed() {
  reseeding.value = true
  errorMsg.value = ''
  try {
    const { data } = await api.post('/lab/indexes/hash/reseed')
    ElMessage.success(
      `HASH 演示数据已重建：${number(data.data.rows_before)} → ${number(data.data.rows_after)} 行（${data.data.duration_ms} ms）`,
    )
    await loadAll()
  } catch (e) {
    errorMsg.value = errorMessage(e, '重建 HASH 演示数据失败')
  } finally {
    reseeding.value = false
  }
}

const { log, play } = useLab('b')
const comparison = computed(() => {
  if (!hash.value?.ready) return null
  const [scan, idx] = hash.value.benchmark
  const ok =
    scan.plan.type === 'ALL' &&
    !scan.plan.key &&
    idx.plan.key === 'idx_lab_hash_key' &&
    scan.matches === 1 &&
    idx.matches === 1
  if (!ok) return { ok, text: '执行计划或命中结果不符合预期，请查看明细。' }
  const ratio = scan.median_ms / idx.median_ms
  const text =
    !Number.isFinite(ratio) || ratio < 1.05
      ? '本次未测得明显加速。'
      : `本次 HASH 查询加速比约 ${ratio.toFixed(1)} 倍。`
  return { ok, text, reason: `两组都命中${hash.value.city.name}的同一条记录。` }
})
async function measure(cityId) {
  if (!(await loadAll(cityId)) || !comparison.value) return false
  const {
    benchmark: [scan, idx],
    city,
    rounds,
    rows,
  } = hash.value
  const result =
    `${city.name}（${city.bucket_key}）· ${number(rows)} 条记录 · 每组 ${rounds} 次。` +
    `全表扫描 ${scan.median_ms} ms，HASH 查询 ${idx.median_ms} ms。${comparison.value.text}`
  log('GeoNames 地名编号等值查询', result, comparison.value.ok, {
    sql: scan.sql + ';\n' + idx.sql,
    duration_ms: hash.value.duration_ms,
  })
  return comparison.value.ok
}
defineExpose({
  runDemo: () => play([['比较执行计划', measure]]),
  pending: computed(() => loading.value || reseeding.value),
})
onMounted(() => loadAll())
</script>

<style scoped>
.sec-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 10px;
}
.sec-head h3 {
  font-size: 16px;
}
.sec-head h3 span {
  margin-left: 8px;
  color: var(--green);
  font-weight: 600;
}
.sec-head,
.query-actions,
.city-data {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}
.query-actions .el-select {
  width: 105px;
}
.city-data {
  gap: 7px 22px;
  color: var(--muted);
  padding: 12px 14px;
  font-size: 13px;
  background: #f5f8f7;
  border-radius: 9px;
}
.city-data b {
  font-weight: 550;
  color: var(--ink);
  margin-left: 4px;
}
.source-note {
  color: var(--muted);
  font-size: 12px;
}
.source-note a {
  color: var(--green);
  text-decoration: underline;
  text-underline-offset: 3px;
  margin-right: 4px;
}
.bench[aria-busy='true'] {
  opacity: 0.55;
}
.lab-feedback strong {
  margin-right: 5px;
}
.bench {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(210px, 100%), 1fr));
  gap: 12px;
  margin: 14px 0;
}
.bench > div {
  border: 1px solid var(--line);
  border-radius: 12px;
  padding: 16px;
}
.bench > div:last-child {
  background: #f4fbf8;
  border-color: #cce8df;
}
.bench b {
  display: block;
  font-size: 25px;
  margin-top: 6px;
  font-weight: 600;
  letter-spacing: -0.5px;
}
.bench small,
.bench p {
  color: var(--muted);
  font-size: 13px;
}
.bar-track {
  height: 7px;
  border-radius: 8px;
  background: #e5ece9;
  margin: 6px 0 12px;
  overflow: hidden;
}
.bar-track div {
  background: #859795;
  height: 100%;
  transition: width 0.25s;
}
.bench > div:last-child .bar-track div {
  background: var(--green);
}

.mb {
  margin-bottom: 12px;
}
.mono {
  font-family: ui-monospace, SFMono-Regular, Consolas, 'Courier New', monospace;
}
.li-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin-bottom: 10px;
}
.li-chip {
  flex: 1 1 150px;
  min-width: 150px;
  padding: 10px 14px;
  border-radius: 10px;
  background: #f4faf7;
  border: 1px solid #d6ece2;
  display: flex;
  flex-direction: column;
}
.li-chip-num {
  font-size: 24px;
  font-weight: 700;
  color: var(--green);
  line-height: 1.2;
}
.li-chip-label {
  font-size: 12px;
  color: var(--muted);
}
.li-note {
  font-size: 12px;
  color: var(--muted);
  margin: 0 0 10px;
}
.li-filters {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  margin-bottom: 10px;
}
.li-filter {
  width: 190px;
}
.li-hash-card {
  margin-top: 16px;
}
.li-hash-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.card-title {
  font-weight: 600;
  font-size: 14px;
}
.kv-line {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-bottom: 10px;
}
.sub-title {
  font-size: 12px;
  color: #405550;
  margin: 8px 0 4px;
  word-break: break-all;
}
.li-hash-note {
  margin-top: 8px;
}
.muted {
  color: var(--muted);
  font-size: 12px;
}
</style>
