/**
 * 一次性自检脚本：核对模板用到的 Element Plus 组件 / 图标是否都已按需注册。
 *
 * 扫描范围：src/App.vue + src/views/**\/*.vue（**递归**，含 views/lab/ 子目录的 8 个实验中心面板）的 <template> 段。
 * 规则（详见 README「Element Plus 按需注册」）：
 *   - `<el-xxx>` 标签必须在 src/plugins/element.js 的 components 数组中登记（ElXxx ↔ el-xxx）。
 *   - PascalCase 标签（如 <Folder />）必须在 src/plugins/icons.js 的 icons 中登记。
 *   - 任何视图不得 `from 'element-plus'`（根入口会拖入整库）；服务式组件统一从 plugins/services 取。
 *   - ECharts 不得整包引入（`import * as echarts from 'echarts'`），统一走 utils/echarts。
 *
 * 运行：node scripts/scan_registrations.mjs（退出码 0 = 无缺失）
 */
import { readFileSync, readdirSync, existsSync } from 'node:fs'
import { join, dirname } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = join(dirname(fileURLToPath(import.meta.url)), '..')
const srcDir = join(root, 'src')

const elementSrc = readFileSync(join(srcDir, 'plugins/element.js'), 'utf8')
const iconsSrc = readFileSync(join(srcDir, 'plugins/icons.js'), 'utf8')

// ElXxx → el-xxx
const elRegistered = new Set()
const compArrayMatch = elementSrc.match(/const components = \[([\s\S]*?)\]/)
if (compArrayMatch) {
  for (const m of compArrayMatch[1].matchAll(/El[A-Z][A-Za-z0-9]*/g)) {
    const kebab = 'el-' + m[0]
      .slice(2)
      .replace(/([a-z0-9])([A-Z])/g, '$1-$2')
      .replace(/([A-Z])([A-Z][a-z])/g, '$1-$2')
      .toLowerCase()
    elRegistered.add(kebab)
  }
}

const iconRegistered = new Set()
const iconObjMatch = iconsSrc.match(/const icons = \{([\s\S]*?)\}/)
if (iconObjMatch) {
  for (const m of iconObjMatch[1].matchAll(/([A-Z][A-Za-z0-9]*)\s*,/g)) {
    iconRegistered.add(m[1])
  }
}

// 递归收集目录下所有 .vue（dirent.isDirectory() 时进入子目录；views/lab/ 面板必须纳入门禁）
function collectVue (dir) {
  const out = []
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const full = join(dir, entry.name)
    if (entry.isDirectory()) out.push(...collectVue(full))
    else if (entry.name.endsWith('.vue')) out.push(full)
  }
  return out
}

const vueFiles = [
  join(srcDir, 'App.vue'),
  ...collectVue(join(srcDir, 'views')),
]

const usedEl = new Map()
const usedIcons = new Map()
const violations = []

for (const file of vueFiles) {
  const src = readFileSync(file, 'utf8')
  const rel = file.slice(root.length + 1)

  // 根入口导入违规
  if (/from\s+['"]element-plus['"]/.test(src)) {
    violations.push(`${rel}: 禁止从 'element-plus' 根入口导入（应走深层入口 / plugins/services）`)
  }
  if (/import\s+\*\s+as\s+echarts\s+from\s+['"]echarts['"]/.test(src)) {
    violations.push(`${rel}: 禁止整包引入 echarts（应 import echarts from '../utils/echarts'）`)
  }

  // 文件内本地导入的子组件（含静态 import 与 defineAsyncComponent 异步懒加载）由 <script setup> 直接提供，
  // 不需要全局注册，扫描时跳过，避免把本地组件误判为缺失图标。
  const localComponents = new Set()
  for (const im of src.matchAll(/import\s+([A-Z][A-Za-z0-9]*)\s+from\s+['"]\.{1,2}\//g)) {
    localComponents.add(im[1])
  }
  for (const am of src.matchAll(/const\s+([A-Z][A-Za-z0-9]*)\s*=\s*defineAsyncComponent\s*\(\s*\(\)\s*=>\s*import\s*\(\s*['"]\.{1,2}\//g)) {
    localComponents.add(am[1])
  }

  const start = src.indexOf('<template>')
  const end = src.lastIndexOf('</template>')
  if (start === -1 || end === -1) continue
  const tpl = src.slice(start, end)

  const tagRe = /<\/?([A-Za-z][A-Za-z0-9-]*)/g
  let m
  while ((m = tagRe.exec(tpl)) !== null) {
    const tag = m[1]
    if (tag.startsWith('el-')) {
      if (!usedEl.has(tag)) usedEl.set(tag, new Set())
      usedEl.get(tag).add(rel)
    } else if (/^[A-Z]/.test(tag) && !localComponents.has(tag)) {
      if (!usedIcons.has(tag)) usedIcons.set(tag, new Set())
      usedIcons.get(tag).add(rel)
    }
  }
}

const missingEl = [...usedEl.keys()].filter((t) => !elRegistered.has(t)).sort()
const missingIcons = [...usedIcons.keys()].filter((t) => !iconRegistered.has(t)).sort()

console.log(`扫描视图文件：${vueFiles.length} 个`)
console.log(`模板 <el-*> 组件：${usedEl.size} 种；已注册 ${elRegistered.size} 种；缺失 ${missingEl.length} 种`)
console.log(`模板 PascalCase 图标/组件：${usedIcons.size} 种；已注册 ${iconRegistered.size} 种；缺失 ${missingIcons.length} 种`)
console.log(`已用组件：${[...usedEl.keys()].sort().join(', ')}`)
console.log(`已用图标：${[...usedIcons.keys()].sort().join(', ')}`)
if (missingEl.length) {
  console.log('\n[缺失组件]')
  for (const t of missingEl) console.log(`  - ${t}  ←  ${[...usedEl.get(t)].join(', ')}`)
}
if (missingIcons.length) {
  console.log('\n[缺失图标]')
  for (const t of missingIcons) console.log(`  - ${t}  ←  ${[...usedIcons.get(t)].join(', ')}`)
}
if (violations.length) {
  console.log('\n[导入违规]')
  for (const v of violations) console.log(`  - ${v}`)
}
const ok = missingEl.length === 0 && missingIcons.length === 0 && violations.length === 0
console.log(`\n${ok ? 'REGISTRATION_CHECK: PASS' : 'REGISTRATION_CHECK: FAIL'}`)
process.exit(ok ? 0 : 1)
