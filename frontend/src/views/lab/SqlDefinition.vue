<template>
  <el-dialog
    v-model="open"
    append-to-body
    destroy-on-close
    :fullscreen="full"
    width="min(1000px,95vw)"
    top="5vh"
    class="lab-sql-dialog"
    :title="item?.name + ' · 数据库定义'"
    @closed="full = false"
  >
    <div class="viewer" :class="{ expanded: full }">
      <div class="toolbar">
        <span class="meta"
          ><b>{{ kind }}</b> {{ lines }} 行 · {{ sql.length.toLocaleString('zh-CN') }} 字符</span
        >
        <el-button :icon="CopyDocument" :disabled="!sql" @click="copySql">复制 SQL</el-button>
        <el-button :icon="full ? ScaleToOriginal : FullScreen" @click="full = !full">{{
          full ? '退出全屏' : '全屏查看'
        }}</el-button>
      </div>
      <p v-if="item?.summary" class="info">{{ item.table }} · {{ item.summary }} · {{ item.source_script }}</p>
      <div v-if="sql" class="source" tabindex="0" aria-label="SQL 定义">
        <pre aria-hidden="true" class="numbers">{{ numbers }}</pre>
        <!-- highlight.js 对源码转义，复制始终使用数据库原文。 -->
        <pre class="body"><code v-html="colored"></code></pre>
      </div>
      <el-alert
        v-else
        type="warning"
        :closable="false"
        title="当前连接未能读取定义，请检查数据库连接和定义查看权限后刷新。"
      />
    </div>
  </el-dialog>
</template>

<script setup>
import { computed, ref } from 'vue'
import { CopyDocument, FullScreen, ScaleToOriginal } from '@element-plus/icons-vue'
import { ElMessage } from '../../plugins/services'
import hljs from 'highlight.js/lib/core'
import sqlLanguage from 'highlight.js/lib/languages/sql'

hljs.registerLanguage('sql', sqlLanguage)
const props = defineProps({ item: Object })
const open = defineModel({ type: Boolean })
const full = ref(false)
const sql = computed(() => {
  const text = props.item?.ddl || props.item?.definition
  return text && text !== 'None' ? text : ''
})
const kind = computed(() => (props.item?.table ? '触发器' : props.item?.return_type ? '函数' : '存储过程'))
const lines = computed(() => (sql.value ? sql.value.split(/\r\n?|\n/).length : 0))
const numbers = computed(() => Array.from({ length: lines.value }, (_, i) => i + 1).join('\n'))
const colored = computed(() => hljs.highlight(sql.value, { language: 'sql', ignoreIllegals: true }).value)
async function copySql() {
  try {
    await navigator.clipboard.writeText(sql.value)
    ElMessage.success('已复制完整 SQL')
  } catch {
    ElMessage.warning('浏览器未允许复制，请选中 SQL 后手动复制')
  }
}
</script>

<style scoped>
:global(.el-overlay .lab-sql-dialog.el-dialog) {
  display: flex;
  flex-direction: column;
  max-height: 90dvh;
  margin-bottom: 0;
}
:global(.el-overlay .lab-sql-dialog.is-fullscreen) {
  max-width: none;
  max-height: 100dvh;
  border-radius: 0;
  margin: 0;
}
:global(.lab-sql-dialog.el-dialog .el-dialog__body) {
  max-height: none;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
:global(.lab-sql-dialog.is-fullscreen .el-dialog__body) {
  flex: 1;
}
:global(.lab-sql-dialog .el-dialog__title) {
  overflow-wrap: anywhere;
}
:global(.lab-sql-dialog .el-dialog__header) {
  padding-right: 36px;
}
.viewer {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-height: 0;
}
.expanded {
  flex: 1;
}
.toolbar,
.meta {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.toolbar .el-button {
  margin: 0;
}
.meta {
  margin-right: auto;
  color: #55726b;
  font-size: 13px;
}
.meta b {
  color: #126751;
  background: #e4f5ef;
  border-radius: 6px;
  padding: 5px 10px;
}
.info {
  margin: 0;
  color: #516960;
}
.source {
  display: flex;
  overflow: auto;
  min-height: 0;
  background: #f8fbfa;
  border: 1px solid #d9e6e1;
  border-radius: 10px;
  color: #20363b;
  tab-size: 4;
}
.expanded .source {
  flex: 1;
}
.source pre {
  font:
    14px/24px Consolas,
    'Courier New',
    monospace;
  white-space: pre;
  margin: 0;
  flex: none;
  padding: 14px 18px;
  height: max-content;
}
.source code {
  font: inherit;
}
.source .numbers {
  position: sticky;
  left: 0;
  user-select: none;
  text-align: right;
  background: #edf4f1;
  color: #59776f;
  border-right: 1px solid #dae7e1;
  padding-inline: 14px;
}
.body :deep(.hljs-keyword),
.body :deep(.hljs-operator) {
  color: #6742ab;
  font-weight: 600;
}
.body :deep(.hljs-string),
.body :deep(.hljs-regexp) {
  color: #a63a24;
}
.body :deep(.hljs-type),
.body :deep(.hljs-built_in) {
  color: #006f63;
  font-weight: 600;
}
.body :deep(.hljs-number),
.body :deep(.hljs-literal) {
  color: #155fb1;
}
.body :deep(.hljs-comment) {
  color: #587651;
  font-style: italic;
}
@media (max-width: 620px) {
  .meta {
    width: 100%;
  }
  .source pre {
    font-size: 13px;
    padding-inline: 10px;
  }
}
</style>
