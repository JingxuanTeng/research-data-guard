<script setup>
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import Glyph from './Glyph.vue'

const props = defineProps({
  /** 分步高亮漫游是否打开 */
  tourOpen: { type: Boolean, default: false },
  /** 当前登录用户信息 */
  userInfo: { type: Object, default: null },
  /** 侧栏折叠状态变化触发重新定位 */
  layoutKey: { type: Number, default: 0 },
})

const emit = defineEmits([
  'update:tourOpen',
  'complete-tour',
  'navigate',
  'ensure-sidebar',
])

const ROLE_META = {
  admin: { label: '系统管理员', summary: '全功能可写，含 /lab 全部互动实验' },
  editor: { label: '编辑者', summary: '可建数据集、上传 CSV、质检与修复数据' },
  reviewer: { label: '审核员', summary: '可豁免异常与发布不可篡改版本' },
  viewer: { label: '只读成员', summary: '可浏览项目、体检报告、实验对比与血缘' },
}

const FLOW_NODES = [
  { id: 'projects', label: '先建/选项目' },
  { id: 'datasets', label: '打开数据集' },
  { id: 'quality', label: '体检与修复' },
  { id: 'versions', label: '发布与对比' },
  { id: 'lineage', label: '实验与血缘' },
]

/**
 * 5 步极简交互漫游：围绕「项目 → 打开数据集 → 一站式 5 Tab 服务」核心架构，重点标签化呈现。
 */
const TOUR_STEPS = [
  {
    id: 'welcome',
    badge: '欢迎使用研数盾',
    title: '从项目选数据，打开即一站式体检',
    lead: '所有数据集归属项目，点开数据后全部功能围绕它展开：',
    points: [
      { tag: '先定归属', strong: '以项目为导向', text: '先创建项目管理成员权限，再在项目下新建数据集' },
      { tag: '开箱体检', strong: '点开数据先看报告', text: '自动定位最新草稿版，8 类规则检出异常并支持一键修复' },
      { tag: '全链服务', strong: '页内 6 个 Tab 搞定', text: '体检、样本与向量(图像/文本/ChromaDB)、导入规则、版本、实验与血缘全在同页' },
    ],
    selector: null,
    showFlow: true,
    showRole: true,
    actionLabel: null,
    actionPath: null,
  },
  {
    id: 'projects',
    badge: '核心起点 · 项目与数据',
    title: '项目与数据：所有工作从这里开始',
    lead: '按项目直接展开旗下数据集卡片，无需来回跳转菜单。',
    points: [
      { tag: '新建入口', strong: '先「+ 新建项目」', text: '再在对应项目卡片内点击「+ 新建数据集」' },
      { tag: '直接开查', strong: '点「开始体检」', text: '进入数据工作区：质检体检 / 导入规则 / 版本 / 实验 / 血缘一站切换' },
      { tag: '演示体验', strong: '「障碍物标注集」', text: '已预置 V1.2（80 分、1 条 S003 异常），点开立即可试' },
    ],
    selector: '[data-tour="nav-projects"]',
    needsSidebar: true,
    actionLabel: '进入障碍物标注集',
    actionPath: '/datasets/1',
  },
  {
    id: 'ai',
    badge: '智能问数',
    title: 'AI 助手：用中文直接查库统计',
    lead: '自然语言提问，自动生成安全只读 SQL 并给出图表与结论。',
    points: [
      { tag: '安全隔离', strong: '脱敏只读账号 rdg_ai_ro', text: '数据库层物理屏蔽用户密码表，禁止任何写操作' },
      { tag: '随时可用', strong: '支持无 Key 本地兜底', text: '可直接问“各版本标签分布”或“最近谁修复最多”' },
    ],
    selector: '[data-tour="nav-ai"]',
    needsSidebar: true,
    actionLabel: '打开 AI 助手',
    actionPath: '/ai',
  },
  {
    id: 'lab',
    badge: '数据库实操台',
    title: '实验中心：8 大数据库能力互动演示',
    lead: '真连 MySQL 8 现场验证核心数据库机制，答辩演示直达。',
    points: [
      { tag: '8 大面板', strong: '视图 / 索引 / 完整性 / 触发器', text: '及备份恢复、ACL 授权回收、高并发锁、bcrypt 创新点' },
      { tag: '安心点按', strong: '基线校验 + 一键复位', text: '写操作只落独立实验表，绝不污染业务演示数据' },
    ],
    selector: '[data-tour="nav-lab"]',
    needsSidebar: true,
    actionLabel: '进入实验中心',
    actionPath: '/lab',
  },
  {
    id: 'platform',
    badge: '管理与效率',
    title: '平台管理 & 快捷搜索',
    lead: '其余运维功能已收纳进「平台管理」，日常界面保持极简：',
    points: [
      { tag: '平台管理', strong: '系统管理 / 审计日志 / 全局概览', text: '需要时在左侧「平台管理」一键查看' },
      { tag: '全局搜索', strong: 'Ctrl + K（macOS ⌘ + K）', text: '随时直达任意数据集、项目或页面' },
      { tag: '随时重播', strong: '点「?」或左下角「使用指南」', text: '立即重新启动本交互引导' },
    ],
    selector: '[data-tour="topbar-search"]',
    needsSidebar: false,
    actionLabel: null,
    actionPath: null,
  },
]

const stepIndex = ref(0)
const rect = ref(null)
const cardRef = ref(null)
const cardHeight = ref(340)
const vw = ref(typeof window !== 'undefined' ? window.innerWidth : 1280)
const vh = ref(typeof window !== 'undefined' ? window.innerHeight : 800)
let measureTimer = null
let rafId = null

const currentStep = computed(() => TOUR_STEPS[stepIndex.value] || TOUR_STEPS[0])
const isFirst = computed(() => stepIndex.value === 0)
const isLast = computed(() => stepIndex.value === TOUR_STEPS.length - 1)
const progressPct = computed(() => Math.round(((stepIndex.value + 1) / TOUR_STEPS.length) * 100))

const roleInfo = computed(() => {
  const role = props.userInfo?.role || 'viewer'
  return ROLE_META[role] || { label: role, summary: '欢迎使用研数盾科研数据治理平台' }
})

const spotlightStyle = computed(() => {
  if (!rect.value) return null
  const pad = 6
  return {
    top: `${Math.max(4, rect.value.top - pad)}px`,
    left: `${Math.max(4, rect.value.left - pad)}px`,
    width: `${Math.max(0, rect.value.width + pad * 2)}px`,
    height: `${Math.max(0, rect.value.height + pad * 2)}px`,
  }
})

const popoverStyle = computed(() => {
  const isNarrow = vw.value <= 680
  if (!rect.value || isNarrow) {
    return null
  }
  const cardW = 416
  const cardH = Math.max(cardHeight.value || 340, 240)
  const gap = 16
  const margin = 16
  const r = rect.value
  const clampTop = (t) => Math.max(margin, Math.min(t, vh.value - cardH - margin))

  if (r.right + gap + cardW <= vw.value - margin) {
    return {
      top: `${clampTop(r.top - 12)}px`,
      left: `${r.right + gap}px`,
      width: `${cardW}px`,
    }
  }
  if (r.bottom + gap + cardH <= vh.value - margin) {
    const left = Math.min(Math.max(margin, r.left + r.width / 2 - cardW / 2), vw.value - cardW - margin)
    return {
      top: `${r.bottom + gap}px`,
      left: `${left}px`,
      width: `${cardW}px`,
    }
  }
  const left = Math.min(Math.max(margin, r.left + r.width / 2 - cardW / 2), vw.value - cardW - margin)
  return {
    top: `${clampTop(r.top - cardH - gap)}px`,
    left: `${left}px`,
    width: `${cardW}px`,
  }
})

function clearMeasureTimer() {
  if (measureTimer) {
    clearTimeout(measureTimer)
    measureTimer = null
  }
  if (rafId) {
    cancelAnimationFrame(rafId)
    rafId = null
  }
}

function syncCardHeight() {
  if (cardRef.value) {
    const h = Math.ceil(cardRef.value.getBoundingClientRect().height)
    if (h > 0) cardHeight.value = h
  }
}

function measureTarget() {
  if (!props.tourOpen) {
    rect.value = null
    return
  }
  vw.value = window.innerWidth
  vh.value = window.innerHeight
  syncCardHeight()
  const step = currentStep.value
  if (!step.selector) {
    rect.value = null
    return
  }
  if (vw.value <= 840 && step.needsSidebar) {
    rect.value = null
    return
  }
  const el = document.querySelector(step.selector)
  if (!el) {
    rect.value = null
    return
  }
  el.scrollIntoView({ block: 'center', inline: 'nearest' })
  const readBox = () => {
    const box = el.getBoundingClientRect()
    if (box.width <= 0 || box.height <= 0) {
      rect.value = null
      return
    }
    rect.value = {
      top: box.top,
      left: box.left,
      right: box.right,
      bottom: box.bottom,
      width: box.width,
      height: box.height,
    }
    syncCardHeight()
  }
  readBox()
  rafId = requestAnimationFrame(() => {
    rafId = null
    if (props.tourOpen) readBox()
  })
}

function scheduleMeasure(delay = 0) {
  clearMeasureTimer()
  nextTick(() => {
    if (delay > 0) {
      measureTimer = setTimeout(measureTarget, delay)
    } else {
      measureTarget()
    }
  })
}

function finishTour(markCompleted = true) {
  emit('update:tourOpen', false)
  if (markCompleted) emit('complete-tour')
}

function prevStep() {
  if (stepIndex.value > 0) stepIndex.value -= 1
}

function nextStep() {
  if (isLast.value) {
    finishTour(true)
  } else {
    stepIndex.value += 1
  }
}

function jumpStep(idx) {
  if (idx >= 0 && idx < TOUR_STEPS.length) stepIndex.value = idx
}

function goFromTour(path) {
  if (!path) return
  finishTour(true)
  emit('navigate', path)
}

function onKeydown(e) {
  if (!props.tourOpen) return
  if (e.key === 'Escape') {
    e.preventDefault()
    finishTour(true)
  } else if (e.key === 'ArrowRight') {
    e.preventDefault()
    nextStep()
  } else if (e.key === 'ArrowLeft') {
    e.preventDefault()
    prevStep()
  }
}

function onViewportChange() {
  if (props.tourOpen) measureTarget()
}

watch(
  () => props.tourOpen,
  (open) => {
    if (open) {
      stepIndex.value = 0
      emit('ensure-sidebar', false)
      scheduleMeasure(40)
    } else {
      clearMeasureTimer()
      rect.value = null
    }
  },
)

watch(stepIndex, () => {
  if (props.tourOpen) scheduleMeasure(0)
})

watch(
  () => props.layoutKey,
  () => {
    if (props.tourOpen) scheduleMeasure(220)
  },
)

onMounted(() => {
  window.addEventListener('keydown', onKeydown)
  window.addEventListener('resize', onViewportChange)
  window.addEventListener('scroll', onViewportChange, true)
})

onUnmounted(() => {
  clearMeasureTimer()
  window.removeEventListener('keydown', onKeydown)
  window.removeEventListener('resize', onViewportChange)
  window.removeEventListener('scroll', onViewportChange, true)
})
</script>

<template>
  <Teleport to="body">
    <div
      v-if="tourOpen"
      class="ob-layer"
      role="dialog"
      aria-modal="true"
      :aria-label="currentStep.title"
    >
      <div v-if="!spotlightStyle" class="ob-backdrop" @click="finishTour(true)"></div>
      <template v-else>
        <div class="ob-click-shield" @click="finishTour(true)"></div>
        <div class="ob-spotlight" :style="spotlightStyle"></div>
      </template>

      <div
        ref="cardRef"
        class="ob-card"
        :class="{ 'is-centered': !popoverStyle }"
        :style="popoverStyle || undefined"
      >
        <div class="ob-card-top">
          <span class="ob-badge">{{ currentStep.badge }}</span>
          <span class="ob-counter">{{ stepIndex + 1 }} / {{ TOUR_STEPS.length }}</span>
          <button class="ob-close" aria-label="跳过新手引导" title="关闭（Esc）" @click="finishTour(true)">
            <Glyph name="close" :size="15" />
          </button>
        </div>

        <div class="ob-progress" aria-hidden="true">
          <div class="ob-progress-fill" :style="{ width: progressPct + '%' }"></div>
        </div>

        <h3 class="ob-title">{{ currentStep.title }}</h3>
        <p class="ob-lead">{{ currentStep.lead }}</p>

        <div v-if="currentStep.showFlow" class="ob-flow">
          <template v-for="(node, idx) in FLOW_NODES" :key="node.id">
            <span class="ob-flow-node">
              <Glyph :name="node.id" :size="12" />{{ node.label }}
            </span>
            <span v-if="idx < FLOW_NODES.length - 1" class="ob-flow-sep">→</span>
          </template>
        </div>

        <ul class="ob-points">
          <li v-for="pt in currentStep.points" :key="pt.tag" class="ob-point">
            <span class="ob-pt-tag">{{ pt.tag }}</span>
            <span class="ob-pt-body">
              <strong>{{ pt.strong }}</strong>
              <span class="ob-pt-sep">·</span>
              <span>{{ pt.text }}</span>
            </span>
          </li>
        </ul>

        <div v-if="currentStep.showRole && userInfo" class="ob-role-box">
          <el-tag size="small" type="success" effect="light">{{ roleInfo.label }}</el-tag>
          <span><b>{{ userInfo.display_name || userInfo.username }}</b> · {{ roleInfo.summary }}</span>
        </div>

        <div class="ob-dots" role="tablist" aria-label="引导步骤">
          <button
            v-for="(s, idx) in TOUR_STEPS"
            :key="s.id"
            class="ob-dot"
            :class="{ active: idx === stepIndex, done: idx < stepIndex }"
            :aria-label="`第 ${idx + 1} 步：${s.title}`"
            :title="s.title"
            @click="jumpStep(idx)"
          ></button>
        </div>

        <div class="ob-actions">
          <button class="ob-skip" @click="finishTour(true)">跳过引导</button>
          <div class="ob-btns">
            <el-button
              v-if="currentStep.actionPath"
              size="small"
              plain
              @click="goFromTour(currentStep.actionPath)"
            >
              {{ currentStep.actionLabel }}
            </el-button>
            <el-button v-if="!isFirst" size="small" @click="prevStep">上一步</el-button>
            <el-button size="small" type="primary" @click="nextStep">
              {{ isLast ? '开始使用' : '下一步' }}
            </el-button>
          </div>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.ob-layer {
  position: fixed;
  inset: 0;
  z-index: 2100;
}
.ob-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(15, 38, 33, 0.54);
  backdrop-filter: blur(2px);
}
.ob-click-shield {
  position: fixed;
  inset: 0;
  background: transparent;
}
.ob-spotlight {
  position: fixed;
  border-radius: 12px;
  box-shadow:
    0 0 0 9999px rgba(15, 38, 33, 0.54),
    0 0 0 3px #42c5a6,
    0 8px 28px rgba(7, 129, 107, 0.35);
  pointer-events: none;
  transition:
    top 0.14s ease-out,
    left 0.14s ease-out,
    width 0.14s ease-out,
    height 0.14s ease-out;
}
.ob-card {
  position: fixed;
  z-index: 2102;
  background: #ffffff;
  border: 1px solid #d5e8e2;
  border-radius: 16px;
  padding: 18px 20px 16px;
  max-height: calc(100dvh - 32px);
  overflow: auto;
  box-shadow: 0 18px 48px rgba(14, 48, 40, 0.24);
  color: var(--ink);
  animation: ob-pop 0.18s ease-out;
}
.ob-card.is-centered {
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  width: min(636px, calc(100vw - 28px));
}
@keyframes ob-pop {
  from {
    opacity: 0;
    filter: blur(1px);
  }
  to {
    opacity: 1;
    filter: none;
  }
}
.ob-card-top {
  display: flex;
  align-items: center;
  gap: 8px;
}
.ob-badge {
  font-size: 12px;
  font-weight: 600;
  color: var(--green);
  background: #eaf7f2;
  border: 1px solid #cbe9db;
  padding: 2px 9px;
  border-radius: 999px;
}
.ob-counter {
  margin-left: auto;
  font-size: 12px;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}
.ob-close {
  width: 28px;
  height: 28px;
  border-radius: 7px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: var(--muted);
}
.ob-close:hover {
  background: #f2f7f5;
  color: var(--ink);
}
.ob-progress {
  height: 4px;
  border-radius: 999px;
  background: #e9f1ee;
  overflow: hidden;
  margin: 10px 0 12px;
}
.ob-progress-fill {
  height: 100%;
  background: linear-gradient(90deg, #07816b, #2fb593);
  border-radius: 999px;
  transition: width 0.2s ease;
}
.ob-title {
  font-size: 17px;
  font-weight: 700;
  line-height: 1.35;
  margin: 0 0 4px;
  color: var(--ink);
}
.ob-lead {
  font-size: 13px;
  line-height: 1.5;
  color: var(--muted);
  margin: 0;
}
.ob-flow {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 4px;
  margin-top: 11px;
  padding: 8px 10px;
  border-radius: 10px;
  background: #f3faf7;
  border: 1px solid #d9ece5;
}
.ob-flow-node {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  font-size: 11.5px;
  font-weight: 600;
  color: #0b6b59;
  background: #ffffff;
  border: 1px solid #cde5dc;
  padding: 3px 6px;
  border-radius: 7px;
  white-space: nowrap;
}
.ob-flow-sep {
  font-size: 11px;
  color: #84a69e;
}
.ob-points {
  list-style: none;
  margin: 12px 0 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.ob-point {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 8px 10px;
  border-radius: 9px;
  background: #f7fbf9;
  border: 1px solid #e3f0eb;
  font-size: 13px;
  line-height: 1.5;
}
.ob-pt-tag {
  flex-shrink: 0;
  font-size: 11.5px;
  font-weight: 700;
  color: #086e5b;
  background: #dff3ec;
  padding: 1px 7px;
  border-radius: 6px;
  margin-top: 1px;
}
.ob-pt-body {
  color: #465d58;
  min-width: 0;
}
.ob-pt-body strong {
  color: var(--ink);
  font-weight: 700;
}
.ob-pt-sep {
  margin: 0 5px;
  color: #9bb4ae;
}
.ob-role-box {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 10px;
  padding: 7px 10px;
  border-radius: 9px;
  background: #f8fbfa;
  border: 1px solid var(--line);
  font-size: 12.5px;
  color: #465d58;
  flex-wrap: wrap;
}
.ob-dots {
  display: flex;
  align-items: center;
  gap: 6px;
  margin: 13px 0 11px;
}
.ob-dot {
  width: 8px;
  height: 8px;
  border-radius: 999px;
  background: #d7e4e0;
  transition:
    width 0.18s ease,
    background 0.18s ease;
}
.ob-dot.done {
  background: #87cdb9;
}
.ob-dot.active {
  width: 22px;
  background: var(--green);
}
.ob-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}
.ob-skip {
  font-size: 12.5px;
  color: var(--muted);
  padding: 4px 2px;
}
.ob-skip:hover {
  color: var(--ink);
  text-decoration: underline;
}
.ob-btns {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
@media (max-width: 680px) {
  .ob-card.is-centered {
    top: auto;
    bottom: 14px;
    transform: translateX(-50%);
    width: calc(100vw - 24px);
    max-height: 82dvh;
    overflow: auto;
  }
}
</style>
