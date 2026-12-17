<template>
  <header>
    <h2>质检看板 · {{ current.version_no }}</h2>
    <div>
      <el-button @click="$router.push(`/datasets/${profile.dataset_id}/versions`)">版本时间线</el-button>
      <el-button @click="$router.push({path:'/lineage', query:{version_id:current.version_id}})">追踪版本</el-button>
      <el-button type="primary" @click="printReport">打印 / 保存 PDF</el-button>
    </div>
  </header>
  <section class="summary">
    <div class="score">
      <div class="ring" :style="{ '--rate': (current.score ?? 0) + '%' }">
        <strong>{{ current.score ?? '—' }}</strong>
      </div>
      <div>
        <h3>标注质量分</h3>
        <p>{{ current.total ? `${current.passed} / ${current.total} 条样本通过` : '暂无样本，暂不评分' }}</p>
        <p v-if="delta !== null" class="delta" :class="{ negative: delta < 0 }">
          较 {{ profile.parent.version_no }} {{ delta > 0 ? '+' : '' }}{{ delta }} 分
        </p>
      </div>
    </div>
    <div class="checks">
      <div v-for="(label, key) in checks" :key="key">
        <span>{{ label }}</span><b :class="{ negative: current[key] }">{{ current[key] }}</b>
      </div>
    </div>
    <p class="note">按当前标签字典评估快照。得分为四项均通过的样本占比 × 100，同一样本只扣一次。路径仅检查是否填写。修复和豁免记录另列。</p>
  </section>
  <p class="report-only">研数盾　数据集 #{{ profile.dataset_id }}　版本 #{{ current.version_id }}　严重度 {{ severity || '全部' }}　状态 {{ status || '全部' }}　{{ printedAt }}</p>
</template>

<script setup>
import { ref, computed, nextTick } from 'vue'
const props = defineProps({ profile: Object, status: String, severity: String })
const current = computed(() => props.profile.current)
const checks = { missing_id: '编号缺失', invalid_label: '标签缺失或非法', missing_path: '路径缺失', invalid_flag: '标记为无效' }
const delta = computed(() => {
  const parent = props.profile.parent
  if (parent?.score == null || current.value.score == null) return null
  return Number((current.value.score - parent.score).toFixed(1))
})
const printedAt = ref('')
async function printReport() {
  printedAt.value = new Date().toLocaleString('zh-CN')
  await nextTick()
  window.print()
}
</script>

<style scoped>
header, .score, .checks div { display:flex; align-items:center; flex-wrap:wrap; gap:10px }
header, .checks div { justify-content:space-between }
header { margin-bottom:18px }
header h2, .score h3 { margin:0 }
.summary {
  display: grid;
  grid-template-columns: auto 1fr;
  align-items: center;
  gap: 18px 6%;
  background: var(--rdg-surface-teal);
  border: 1px solid var(--rdg-primary-border);
  padding: 22px 24px;
  border-radius: var(--rdg-radius-md);
  margin-bottom: 24px;
}
.score { gap: 18px; }
.ring {
  width: 94px;
  height: 94px;
  border-radius: 50%;
  background: conic-gradient(var(--rdg-primary) var(--rate), var(--rdg-border) 0);
  display: grid;
  place-items: center;
}
.ring strong {
  width: 78px;
  line-height: 78px;
  text-align: center;
  border-radius: 50%;
  background: var(--rdg-surface);
  color: var(--rdg-primary);
  font-size: 26px;
  font-variant-numeric: tabular-nums;
}
.summary p { margin: 6px 0 0; font-size: 14px; color: var(--rdg-text-secondary); }
.checks { display: grid; grid-template-columns: repeat(2, 1fr); gap: 16px 9%; font-size: 14px; color: var(--rdg-text-secondary); }
.checks div { border-bottom: 1px solid var(--rdg-border); padding-bottom: 8px; }
.checks b { font-size: 18px; color: var(--rdg-text); font-variant-numeric: tabular-nums; }
.summary .note { grid-column: 1 / -1; font-size: 13px; line-height: 1.7; color: var(--rdg-text-muted); }
.summary .delta { color: var(--rdg-success); font-weight: 600; }
.summary .negative { color: var(--rdg-danger); }
.report-only { display:none }
@media(max-width:1000px) { .summary { grid-template-columns:1fr } }
@media print {
  header div { display:none }
  .report-only { display:block; margin-bottom:16px }
  .summary { print-color-adjust:exact }
}
</style>
