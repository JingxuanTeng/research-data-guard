<template>
  <div>
    <div class="page-card">
      <div class="sys-header">
        <div>
          <h2>系统管理</h2>
          <p class="sys-sub">用户列表 · 四组量化实验记录 · 审计日志入口</p>
        </div>
        <div class="sys-toolbar">
          <el-button type="primary" @click="$router.push('/audit')">进入审计日志</el-button>
          <el-button @click="$router.push('/projects')">项目与权限矩阵</el-button>
        </div>
      </div>

      <el-alert
        type="info"
        show-icon
        :closable="false"
        title="系统管理员 admin 对所有项目操作全放行；普通账号按项目内角色（viewer < reviewer < editor < owner）校验，越权返回 403。"
      />
    </div>

    <div class="page-card">
      <div class="sys-block-head">
        <h3>用户列表</h3>
        <span class="sys-count">共 {{ users.length }} 个账号</span>
      </div>
      <el-table :data="users" v-loading="usersLoading" stripe>
        <el-table-column prop="user_id" label="用户ID" width="90" />
        <el-table-column prop="username" label="账号" width="140" />
        <el-table-column prop="display_name" label="显示名" width="140" />
        <el-table-column prop="role" label="系统角色" width="140">
          <template #default="{ row }">
            <el-tag :type="row.role === 'admin' ? 'danger' : 'info'" size="small">
              {{ row.role === 'admin' ? 'admin 管理员' : 'member 普通成员' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="说明" min-width="240">
          <template #default="{ row }">
            {{ row.role === 'admin' ? '全放行，不受项目角色限制' : '按项目成员角色（viewer/reviewer/editor/owner）鉴权' }}
          </template>
        </el-table-column>
      </el-table>
      <el-empty v-if="!usersLoading && users.length === 0" description="暂无用户数据" :image-size="70" />
    </div>

    <div class="page-card">
      <div class="sys-block-head">
        <h3>四组量化实验记录</h3>
        <span class="sys-count">对应 experiments/01~04 的实跑脚本与结果记录</span>
      </div>

      <!-- 实验一 1w~100w 行索引查询耗时可视化 -->
      <div class="sys-bench-box">
        <div class="sys-bench-head">
          <div>
            <strong>实验一实测：1 万 ~ 100 万行索引查询耗时对比（毫秒，对数刻度）</strong>
            <span class="sys-bench-meta">100 万行复合索引加速 231.4×（453.15 ms → 1.96 ms），覆盖索引加速 5.3×</span>
          </div>
          <el-tag type="success" size="small" effect="dark">实跑完成 · 12 组基准</el-tag>
        </div>
        <div ref="benchChartRef" class="sys-bench-chart"></div>
      </div>

      <el-row :gutter="16">
        <el-col v-for="exp in experiments" :key="exp.id" :xs="24" :sm="12" :lg="12">
          <div class="sys-exp-card">
            <div class="sys-exp-head">
              <strong>{{ exp.title }}</strong>
              <el-tag :type="exp.tagType" size="small" effect="dark">{{ exp.status }}</el-tag>
            </div>
            <div class="sys-exp-purpose">{{ exp.purpose }}</div>
            <ul class="sys-exp-list">
              <li v-for="(line, idx) in exp.highlights" :key="idx">{{ line }}</li>
            </ul>
            <div class="sys-exp-path">脚本与记录：{{ exp.path }}</div>
          </div>
        </el-col>
      </el-row>
    </div>
  </div>
</template>

<script setup>
import { ref, watch, nextTick, onMounted, onBeforeUnmount } from 'vue'
import api from '../api'
import { ElMessage } from '../plugins/services'
import echarts, { getChartTokens } from '../utils/echarts'
import { currentTheme } from '../utils/theme'

const users = ref([])
const usersLoading = ref(false)
const benchChartRef = ref(null)
let benchChart = null

/** 实验一实测数据（来源于 experiments/01_index_perf/结果记录.md §5.1） */
const INDEX_BENCH = {
  scales: ['1 万行', '10 万行', '50 万行', '100 万行'],
  fullScan: [4.07, 58.065, 251.998, 453.152],
  covering: [0.753, 7.279, 36.997, 85.318],
  composite: [0.111, 0.439, 0.953, 1.958],
}

/** 四组实验摘要（均与 experiments/01~04 的「结果记录.md」实跑数值一致） */
const experiments = [
  {
    id: '01',
    title: '实验一：索引性能优化',
    status: '实跑完成（231.4×）',
    tagType: 'success',
    purpose: '1w / 10w / 50w / 100w 四档规模 × 全表扫描 / 复合索引 / 覆盖索引，量化执行时间、扫描行数与执行计划。',
    highlights: [
      '100 万行实测：全表扫描 453.15 ms（扫 1,000,000 行）→ 复合索引 1.96 ms（扫 3,333 行，加速 231.4×）',
      '100 万行覆盖索引：85.32 ms（扫 171,429 行，Extra=Using index 免回表，加速 5.3×）',
      '四档规模均无 Using filesort / Using temporary，造数 100w 行仅 45.20 s',
    ],
    path: 'experiments/01_index_perf/',
  },
  {
    id: '02',
    title: '实验二：质量检测准确性',
    status: '四类实跑 + 八类校验',
    tagType: 'primary',
    purpose: '1000 样本注入已知异常（ground truth），量化八类规则的召回率、误报率、准确率与混淆矩阵。',
    highlights: [
      'baseline（四类）实跑：required / enum / format 召回率 1.0000、误报率 0.0000、准确率 1.0000',
      'unique 规则与 uk_sample_no 唯一约束冗余：重复样本 INSERT 阶段即被拦截，规则层无正样本（N/A）',
      'enhanced（八类，含 range / json_format / class_imbalance / referential_integrity）在 13 号脚本验证中全数命中',
    ],
    path: 'experiments/02_quality_accuracy/',
  },
  {
    id: '03',
    title: '实验三：事务一致性与并发控制',
    status: '5 场景实跑通过',
    tagType: 'success',
    purpose: '验证并发与异常场景下的事务一致性（ACID）与数据库侧状态机保护。',
    highlights: [
      '并发发布同一版本：FOR UPDATE 行锁串行化，仅一个成功，二次发布被状态校验拦截',
      '中途异常回滚：第二次插入触发唯一约束 → 整事务 ROLLBACK，无半成品',
      '批量修复部分失败：uk_repair_issue 冲突导致整批回滚，issue 状态未部分修复',
      '发布后改原始样本：被 trg_sample_before_update SIGNAL 拦截（已发布/归档快照不可篡改）',
      '越权操作：DB 最小权限账号 + 应用层 RBAC 403（「需要 reviewer 及以上，当前为 editor」）',
    ],
    path: 'experiments/03_concurrency/',
  },
  {
    id: '04',
    title: '实验四：数据治理对 ML 效果影响',
    status: '实跑完成',
    tagType: 'success',
    purpose: 'iris（150 样本 × 4 特征 × 3 类）构造 V1.0 脏特征+错标签 / V1.1 清理特征 / V1.2 修复标签，随机森林与决策树同参同种子对比。',
    highlights: [
      'F1(macro)：RandomForest 0.6485 → 0.7569 → 0.8878（相对 V1.0 提升 +0.2393）',
      'F1(macro)：DecisionTree 0.5607 → 0.7045 → 0.9327（相对 V1.0 提升 +0.3720）',
      'Accuracy：RandomForest 0.6444 → 0.8889，DecisionTree 0.5556 → 0.9333',
      '结论：治理收益单调提升且标签修复贡献最大，训练耗时无明显增量（RF 约 132~149 ms、DT 约 1.1~1.6 ms）',
    ],
    path: 'experiments/04_ml_impact/',
  },
]

const renderBenchChart = async () => {
  await nextTick()
  if (!benchChartRef.value) return
  if (!benchChart) benchChart = echarts.init(benchChartRef.value)
  const tk = getChartTokens()
  benchChart.setOption({
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      backgroundColor: tk.tooltipBg,
      borderColor: tk.tooltipBorder,
      textStyle: { color: tk.tooltipText },
      formatter: (params) => {
        const list = Array.isArray(params) ? params : [params]
        if (!list.length) return ''
        const idx = list[0].dataIndex
        const full = INDEX_BENCH.fullScan[idx]
        const comp = INDEX_BENCH.composite[idx]
        const speedup = (full / comp).toFixed(1)
        const lines = [`<strong>${list[0].axisValue}</strong>（复合索引加速 ${speedup}×）`]
        list.forEach((p) => {
          lines.push(`${p.marker}${p.seriesName}：${Number(p.value).toFixed(3)} ms`)
        })
        return lines.join('<br/>')
      },
    },
    legend: {
      top: 4,
      textStyle: { color: tk.muted, fontSize: 12 },
    },
    grid: { left: 56, right: 24, top: 40, bottom: 32 },
    xAxis: {
      type: 'category',
      data: INDEX_BENCH.scales,
      axisLine: { lineStyle: { color: tk.axisLine } },
      axisLabel: { color: tk.muted },
    },
    yAxis: {
      type: 'log',
      name: '耗时 (ms)',
      min: 0.05,
      nameTextStyle: { color: tk.muted },
      axisLabel: { color: tk.muted, formatter: (v) => (v >= 1 ? `${v}` : `${v}`) },
      splitLine: { lineStyle: { color: tk.splitLine, type: 'dashed' } },
    },
    series: [
      {
        name: '全表扫描 (ALL)',
        type: 'bar',
        barMaxWidth: 28,
        itemStyle: { color: tk.danger, borderRadius: [5, 5, 0, 0] },
        label: { show: true, position: 'top', color: tk.muted, fontSize: 10.5, formatter: (p) => `${Number(p.value).toFixed(1)}` },
        data: INDEX_BENCH.fullScan,
      },
      {
        name: '覆盖索引 (Using index)',
        type: 'bar',
        barMaxWidth: 28,
        itemStyle: { color: tk.amber, borderRadius: [5, 5, 0, 0] },
        label: { show: true, position: 'top', color: tk.muted, fontSize: 10.5, formatter: (p) => `${Number(p.value).toFixed(1)}` },
        data: INDEX_BENCH.covering,
      },
      {
        name: '复合索引 (ref)',
        type: 'bar',
        barMaxWidth: 28,
        itemStyle: { color: tk.primary, borderRadius: [5, 5, 0, 0] },
        label: { show: true, position: 'top', color: tk.primary, fontSize: 10.5, fontWeight: 600, formatter: (p) => `${Number(p.value).toFixed(2)}` },
        data: INDEX_BENCH.composite,
      },
    ],
  }, true)
  benchChart.resize()
}

const fetchUsers = async () => {
  usersLoading.value = true
  try {
    const res = await api.get('/auth/users')
    users.value = res.data.data || []
  } catch (e) {
    users.value = []
    ElMessage.error(e.apiMessage || '加载用户列表失败')
  } finally {
    usersLoading.value = false
  }
}

const handleResize = () => {
  if (benchChart) benchChart.resize()
}

watch(currentTheme, () => {
  renderBenchChart()
})

onMounted(async () => {
  window.addEventListener('resize', handleResize)
  await fetchUsers()
  await renderBenchChart()
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', handleResize)
  if (benchChart) { benchChart.dispose(); benchChart = null }
})
</script>

<style scoped>
.sys-header { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; flex-wrap: wrap; margin-bottom: 16px; }
.sys-sub { color: var(--rdg-text-muted); font-size: 13px; margin: 6px 0 0; }
.sys-toolbar { display: flex; gap: 8px; }
.sys-block-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 14px; }
.sys-block-head h3 { margin: 0; font-size: 16px; color: var(--rdg-text); }
.sys-count { color: var(--rdg-text-muted); font-size: 13px; }
.sys-bench-box {
  background: var(--rdg-surface-muted);
  border: 1px solid var(--rdg-border);
  border-radius: var(--rdg-radius-md);
  padding: 14px 16px;
  margin-bottom: 16px;
}
.sys-bench-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 10px;
}
.sys-bench-head strong {
  display: block;
  font-size: 14px;
  color: var(--rdg-text);
}
.sys-bench-meta {
  display: block;
  font-size: 12.5px;
  color: var(--rdg-text-muted);
  margin-top: 2px;
}
.sys-bench-chart {
  width: 100%;
  height: 270px;
}
.sys-exp-card {
  background: var(--rdg-surface-muted);
  border: 1px solid var(--rdg-border);
  border-radius: var(--rdg-radius-md);
  padding: 16px 18px;
  margin-bottom: 16px;
  min-height: 184px;
}
.sys-exp-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; margin-bottom: 10px; color: var(--rdg-text); }
.sys-exp-purpose { color: var(--rdg-text-secondary); font-size: 13px; line-height: 1.65; margin-bottom: 10px; }
.sys-exp-list { margin: 0 0 10px; padding-left: 18px; color: var(--rdg-text-secondary); font-size: 13px; line-height: 1.8; }
.sys-exp-path { color: var(--rdg-text-muted); font-size: 12px; font-family: var(--rdg-font-mono); }
</style>
