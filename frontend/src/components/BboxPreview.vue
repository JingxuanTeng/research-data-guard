<template>
  <div class="bbox-card" :class="statusClass">
    <div v-if="title || statusBadge" class="bbox-head">
      <span class="bbox-title">{{ title || '标注框预览' }}</span>
      <span class="bbox-badge" :class="statusClass">{{ statusBadge }}</span>
    </div>
    <div class="bbox-stage">
      <canvas ref="canvasRef" class="bbox-canvas"></canvas>
    </div>
    <div class="bbox-meta">
      <span><strong>样本</strong> {{ sampleNo || '-' }}</span>
      <span><strong>标签</strong> {{ labelText }}</span>
      <span class="bbox-coord"><strong>坐标</strong> {{ coordText }}</span>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, watch, onMounted, nextTick } from 'vue'

const ALLOWED_LABELS = new Set(['car', 'pedestrian', 'bicycle', 'traffic_light', 'none'])

const props = defineProps({
  sampleNo: { type: String, default: '' },
  imagePath: { type: String, default: '' },
  label: { type: String, default: '' },
  bbox: { type: [Object, String, Array], default: null },
  isValid: { type: [Boolean, Number], default: true },
  title: { type: String, default: '' },
  highlight: { type: String, default: '' },
})

const canvasRef = ref(null)

const parsedBbox = computed(() => {
  const raw = props.bbox
  if (raw === null || raw === undefined || raw === '') return { ok: false, reason: '未填写标注框' }
  let obj = raw
  if (typeof raw === 'string') {
    const trimmed = raw.trim()
    if (!trimmed) return { ok: false, reason: '未填写标注框' }
    try {
      obj = JSON.parse(trimmed)
    } catch {
      return { ok: false, reason: 'JSON 格式非法' }
    }
  }
  if (Array.isArray(obj) && obj.length === 4) {
    const [x, y, w, h] = obj.map(Number)
    if ([x, y, w, h].every(Number.isFinite) && w > 0 && h > 0) {
      return { ok: true, x, y, w, h }
    }
    return { ok: false, reason: '坐标数组数值异常' }
  }
  if (obj && typeof obj === 'object') {
    const x = Number(obj.x)
    const y = Number(obj.y)
    const w = Number(obj.w)
    const h = Number(obj.h)
    if ([x, y, w, h].every(Number.isFinite) && w > 0 && h > 0) {
      return { ok: true, x, y, w, h }
    }
    return { ok: false, reason: '缺少合法 x/y/w/h 键' }
  }
  return { ok: false, reason: '标注框结构异常' }
})

const trimmedLabel = computed(() => (props.label === null || props.label === undefined ? '' : String(props.label).trim()))
const labelMissing = computed(() => trimmedLabel.value === '')
const labelUnknown = computed(() => !labelMissing.value && !ALLOWED_LABELS.has(trimmedLabel.value))

const hasAnomaly = computed(() => {
  if (props.highlight === 'danger') return true
  if (props.isValid === 0 || props.isValid === false) return true
  if (labelMissing.value || labelUnknown.value) return true
  if (!parsedBbox.value.ok) return true
  return false
})

const statusClass = computed(() => {
  if (props.highlight === 'success' && !hasAnomaly.value) return 'is-ok'
  return hasAnomaly.value ? 'is-warn' : 'is-ok'
})

const statusBadge = computed(() => {
  if (!parsedBbox.value.ok) return parsedBbox.value.reason
  if (labelMissing.value) return '标签缺失'
  if (labelUnknown.value) return `非法标签: ${trimmedLabel.value}`
  if (props.isValid === 0 || props.isValid === false) return '标记异常'
  return '标注正常'
})

const labelText = computed(() => (labelMissing.value ? '（缺失）' : trimmedLabel.value))

const coordText = computed(() => {
  if (!parsedBbox.value.ok) return parsedBbox.value.reason
  const { x, y, w, h } = parsedBbox.value
  return `x=${x}, y=${y}, ${w}×${h}`
})

const drawScene = () => {
  const canvas = canvasRef.value
  if (!canvas) return
  const dpr = typeof window !== 'undefined' ? window.devicePixelRatio || 1 : 1
  const cssW = Math.max(260, canvas.parentElement?.clientWidth || 340)
  const cssH = 196
  canvas.width = Math.round(cssW * dpr)
  canvas.height = Math.round(cssH * dpr)
  canvas.style.width = `${cssW}px`
  canvas.style.height = `${cssH}px`

  const ctx = canvas.getContext('2d')
  if (!ctx) return
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0)

  // 1. 无人车前视参考视口背景（深海蓝天际 + 路面透视）
  const horizonY = cssH * 0.37
  const skyGrad = ctx.createLinearGradient(0, 0, 0, horizonY)
  skyGrad.addColorStop(0, '#0b1426')
  skyGrad.addColorStop(1, '#162844')
  ctx.fillStyle = skyGrad
  ctx.fillRect(0, 0, cssW, horizonY)

  const roadGrad = ctx.createLinearGradient(0, horizonY, 0, cssH)
  roadGrad.addColorStop(0, '#182438')
  roadGrad.addColorStop(1, '#0e1625')
  ctx.fillStyle = roadGrad
  ctx.fillRect(0, horizonY, cssW, cssH - horizonY)

  // 2. 透视车道线与地平线
  ctx.strokeStyle = 'rgba(148, 163, 184, 0.28)'
  ctx.lineWidth = 1
  ctx.beginPath()
  ctx.moveTo(0, horizonY)
  ctx.lineTo(cssW, horizonY)
  ctx.stroke()

  const vanishX = cssW * 0.5
  ctx.strokeStyle = 'rgba(94, 234, 212, 0.16)'
  ctx.beginPath()
  ctx.moveTo(vanishX - 24, horizonY)
  ctx.lineTo(cssW * 0.08, cssH)
  ctx.moveTo(vanishX + 24, horizonY)
  ctx.lineTo(cssW * 0.92, cssH)
  ctx.stroke()

  ctx.save()
  ctx.setLineDash([7, 7])
  ctx.strokeStyle = 'rgba(226, 232, 240, 0.24)'
  ctx.beginPath()
  ctx.moveTo(vanishX, horizonY + 4)
  ctx.lineTo(vanishX, cssH)
  ctx.stroke()
  ctx.restore()

  // 3. 坐标系校准网格
  ctx.strokeStyle = 'rgba(148, 163, 184, 0.08)'
  for (let gx = 48; gx < cssW; gx += 48) {
    ctx.beginPath()
    ctx.moveTo(gx, 0)
    ctx.lineTo(gx, cssH)
    ctx.stroke()
  }
  for (let gy = 36; gy < cssH; gy += 36) {
    ctx.beginPath()
    ctx.moveTo(0, gy)
    ctx.lineTo(cssW, gy)
    ctx.stroke()
  }

  // 4. 视口角标信息
  ctx.fillStyle = 'rgba(148, 163, 184, 0.72)'
  ctx.font = '10px Consolas, monospace'
  ctx.fillText(`CAM_FRONT · ${props.imagePath || 'virtual_frame'}`, 10, 16)

  // 5. 绘制 BBox 或异常占位框
  const box = parsedBbox.value
  const warn = hasAnomaly.value
  const strokeColor = warn ? '#f87171' : '#2dd4bf'
  const fillColor = warn ? 'rgba(248, 113, 113, 0.16)' : 'rgba(45, 212, 191, 0.16)'

  if (box.ok) {
    const srcW = Math.max(520, box.x + box.w + 60)
    const srcH = Math.max(360, box.y + box.h + 50)
    const padX = 16
    const padY = 26
    const drawW = cssW - padX * 2
    const drawH = cssH - padY - 16
    const bx = padX + (box.x / srcW) * drawW
    const by = padY + (box.y / srcH) * drawH
    const bw = Math.max(28, (box.w / srcW) * drawW)
    const bh = Math.max(24, (box.h / srcH) * drawH)

    ctx.save()
    ctx.fillStyle = fillColor
    ctx.fillRect(bx, by, bw, bh)

    ctx.strokeStyle = strokeColor
    ctx.lineWidth = 2
    if (warn) ctx.setLineDash([6, 4])
    ctx.strokeRect(bx, by, bw, bh)
    ctx.restore()

    // 四角精确定位刻度
    const corner = Math.min(8, bw / 3, bh / 3)
    ctx.strokeStyle = strokeColor
    ctx.lineWidth = 2.5
    ctx.beginPath()
    ctx.moveTo(bx, by + corner); ctx.lineTo(bx, by); ctx.lineTo(bx + corner, by)
    ctx.moveTo(bx + bw - corner, by); ctx.lineTo(bx + bw, by); ctx.lineTo(bx + bw, by + corner)
    ctx.moveTo(bx, by + bh - corner); ctx.lineTo(bx, by + bh); ctx.lineTo(bx + corner, by + bh)
    ctx.moveTo(bx + bw - corner, by + bh); ctx.lineTo(bx + bw, by + bh); ctx.lineTo(bx + bw, by + bh - corner)
    ctx.stroke()

    // 顶部标签胶囊
    const pillText = labelMissing.value
      ? 'label: NULL'
      : labelUnknown.value
        ? `${trimmedLabel.value} (!)`
        : trimmedLabel.value
    ctx.font = '600 11px -apple-system, BlinkMacSystemFont, sans-serif'
    const textW = ctx.measureText(pillText).width
    const pillW = textW + 14
    const pillH = 20
    const pillY = by > pillH + 6 ? by - pillH - 2 : by + 2
    ctx.fillStyle = warn ? '#dc2626' : '#0f766e'
    ctx.beginPath()
    ctx.roundRect(bx, pillY, pillW, pillH, 4)
    ctx.fill()
    ctx.fillStyle = '#ffffff'
    ctx.fillText(pillText, bx + 7, pillY + 14)

    // 右下角坐标读数
    ctx.fillStyle = 'rgba(226, 232, 240, 0.78)'
    ctx.font = '10px Consolas, monospace'
    ctx.fillText(`${box.x},${box.y} ${box.w}×${box.h}`, Math.min(bx, cssW - 105), Math.min(by + bh + 13, cssH - 6))
  } else {
    const fx = cssW * 0.22
    const fy = cssH * 0.28
    const fw = cssW * 0.56
    const fh = cssH * 0.48
    ctx.save()
    ctx.setLineDash([6, 4])
    ctx.fillStyle = 'rgba(248, 113, 113, 0.12)'
    ctx.fillRect(fx, fy, fw, fh)
    ctx.strokeStyle = '#f87171'
    ctx.lineWidth = 1.8
    ctx.strokeRect(fx, fy, fw, fh)
    ctx.restore()

    ctx.fillStyle = '#fecaca'
    ctx.font = '600 12.5px -apple-system, BlinkMacSystemFont, sans-serif'
    ctx.textAlign = 'center'
    ctx.fillText(box.reason, cssW / 2, cssH * 0.54)
    ctx.textAlign = 'left'
  }
}

watch(
  () => [props.sampleNo, props.imagePath, props.label, props.bbox, props.isValid, props.highlight],
  async () => {
    await nextTick()
    drawScene()
  },
  { deep: true }
)

onMounted(async () => {
  await nextTick()
  drawScene()
})
</script>

<style scoped>
.bbox-card {
  border: 1px solid var(--rdg-border);
  border-radius: var(--rdg-radius-md);
  background: var(--rdg-surface-muted);
  overflow: hidden;
}

.bbox-card.is-warn {
  border-color: rgba(220, 38, 38, 0.35);
}

.bbox-card.is-ok {
  border-color: var(--rdg-primary-border);
}

.bbox-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  border-bottom: 1px solid var(--rdg-border-light);
  background: var(--rdg-surface);
}

.bbox-title {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--rdg-text);
}

.bbox-badge {
  font-size: 11px;
  font-weight: 600;
  padding: 2px 8px;
  border-radius: 999px;
}

.bbox-badge.is-ok {
  background: var(--rdg-primary-soft);
  color: var(--rdg-primary);
}

.bbox-badge.is-warn {
  background: var(--rdg-danger-soft);
  color: var(--rdg-danger);
}

.bbox-stage {
  width: 100%;
  background: #0b1426;
  line-height: 0;
}

.bbox-canvas {
  display: block;
  width: 100%;
}

.bbox-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 10px 14px;
  padding: 8px 12px;
  font-size: 12px;
  color: var(--rdg-text-secondary);
  border-top: 1px solid var(--rdg-border-light);
}

.bbox-meta strong {
  color: var(--rdg-text-muted);
  font-weight: 500;
  margin-right: 4px;
}

.bbox-coord {
  font-family: var(--rdg-font-mono);
  font-size: 11.5px;
}
</style>
