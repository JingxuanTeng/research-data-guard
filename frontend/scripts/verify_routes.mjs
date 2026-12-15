// 导航路由自证脚本：用真实 router 实例（vue-router resolve）校验
// App.vue 侧边栏 9 项主导航 + 全部保留旧路由都不命中兜底 /:pathMatch(.*)*。
//
// 运行：cd frontend && node scripts/verify_routes.mjs
// 实现：用 Vite 的 ssrLoadModule 加载 src/router/index.js（Node 无 window →
//       router 自动退回 createMemoryHistory，不启动真实服务、不写文件）。
import { readFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import { dirname, resolve } from 'node:path'
import { createServer } from 'vite'

const here = dirname(fileURLToPath(import.meta.url))
const root = resolve(here, '..')

// 1) 从 App.vue 源码读出侧边栏菜单项（el-menu-item index）和 activeMenu 分支
const appSrc = await readFile(resolve(root, 'src/App.vue'), 'utf-8')
const menuPaths = [...appSrc.matchAll(/<el-menu-item\s+index="([^"]+)"/g)].map((m) => m[1])

// 2) 加载真实 router 模块并 resolve
const server = await createServer({
  root,
  logLevel: 'silent',
  server: { middlewareMode: true },
  appType: 'custom',
})
let exitCode = 0
try {
  const mod = await server.ssrLoadModule('/src/router/index.js')
  const router = mod.default

  const OLD_ROUTES = [
    '/projects/1',
    '/projects/1/permissions',
    '/datasets/1/import',
    '/datasets/1/versions',
    '/datasets/1/batches',
    '/quality',
    '/versions/1/issues',
    '/versions/1/publish',
    '/experiments/compare',
    '/audit',
    '/login',
  ]

  const rows = []
  const check = (label, path) => {
    const r = router.resolve(path)
    const first = r.matched[0]
    const isCatchAll = !!first && first.path === '/:pathMatch(.*)*'
    const name = first?.name ?? (first ? '(redirect)' : '(no match)')
    rows.push({ label, path, name, isCatchAll })
    return !isCatchAll && !!first
  }

  console.log('== 9 项主导航（来源 App.vue <el-menu-item index>）==')
  let ok = true
  for (const p of menuPaths) ok = check('menu', p) && ok

  console.log('== 保留旧路由 ==')
  for (const p of OLD_ROUTES) ok = check('old', p) && ok

  console.log('== 兜底对照 ==')
  const unknown = router.resolve('/no-such-page')
  const unknownFirst = unknown.matched[0]
  console.log(`/no-such-page → matched[0].path=${unknownFirst?.path} name=${unknownFirst?.name ?? '(redirect)'}`)

  let width = 0
  for (const r of rows) width = Math.max(width, r.path.length)
  for (const r of rows) {
    const flag = r.isCatchAll ? 'FAIL(catch-all)' : 'OK'
    console.log(`  ${r.path.padEnd(width)}  →  matched[0].name=${String(r.name).padEnd(18)} ${flag}`)
  }

  const menuCount = rows.filter((r) => r.label === 'menu').length
  const catchAllHits = rows.filter((r) => r.isCatchAll).length
  console.log(`\n菜单项 ${menuCount} 个；命中兜底 ${catchAllHits} 个；` +
    `兜底路由存在=${unknownFirst?.path === '/:pathMatch(.*)*'}`)

  // 3) activeMenu 高亮归并：从 App.vue 源码中取出 computed 函数体直接求值，逐路径比对
  const bodyMatch = appSrc.match(/const activeMenu = computed\(\(\) => \{([\s\S]*?)\n\}\)/)
  if (!bodyMatch) throw new Error('未在 App.vue 中找到 activeMenu computed 函数体')
  const evalActiveMenu = new Function('route', bodyMatch[1])
  const HIGHLIGHT_CASES = [
    ['/dashboard', '/dashboard'],
    ['/projects', '/projects'],
    ['/projects/1', '/projects'],
    ['/projects/1/permissions', '/projects'],
    ['/datasets', '/datasets'],
    ['/datasets/1/import', '/datasets'],
    ['/datasets/1/versions', '/datasets'],
    ['/datasets/1/batches', '/datasets'],
    ['/quality', '/quality'],
    ['/versions', '/versions'],
    ['/versions/17/issues', '/versions'],
    ['/versions/1/publish', '/versions'],
    ['/experiments', '/experiments'],
    ['/experiments/compare', '/experiments'],
    ['/lineage', '/lineage'],
    ['/ai', '/ai'],
    ['/system', '/system'],
    ['/audit', '/system'],
  ]
  console.log('== activeMenu 高亮归并（求值自 App.vue 源码）==')
  let hlOk = true
  for (const [path, expected] of HIGHLIGHT_CASES) {
    const got = evalActiveMenu({ path })
    const pass = got === expected && menuPaths.includes(got)
    if (!pass) hlOk = false
    console.log(`  ${path.padEnd(32)} → ${String(got).padEnd(12)} ${pass ? 'OK' : `FAIL(expected ${expected})`}`)
  }
  const pass = ok && hlOk && menuCount === 9 && catchAllHits === 0 && unknownFirst?.path === '/:pathMatch(.*)*'
  console.log(pass ? '\nROUTE_CHECK: PASS' : '\nROUTE_CHECK: FAIL', '| activeMenu:', hlOk ? 'PASS' : 'FAIL')
  exitCode = pass ? 0 : 1
} finally {
  await server.close()
}
process.exit(exitCode)
