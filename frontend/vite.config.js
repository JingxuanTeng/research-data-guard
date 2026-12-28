import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

/**
 * 按库拆分第三方依赖，避免 Element Plus / ECharts 被合进同一个巨型 chunk。
 * 采用函数形式（而非对象）以便按「最后一个 node_modules 之后的包名」精确匹配，
 * 兼容依赖内部嵌套的 node_modules（如 element-plus/node_modules/dayjs）。
 * @param {string} id 模块绝对路径
 * @returns {string|undefined} 目标 chunk 名；第三方库归属固定 chunk，业务代码返回 undefined 走默认拆分
 */
const resolveVendorChunk = (id) => {
  if (!id.includes('node_modules')) return undefined
  const posixPath = id.replace(/\\/g, '/')
  const marker = 'node_modules/'
  // 取最后一层 node_modules 之后的包名，规避嵌套依赖被错误归类
  const pkgPath = posixPath.slice(posixPath.lastIndexOf(marker) + marker.length)
  // ECharts 与其渲染引擎 zrender 必须同包，否则两者互相引用会形成循环 chunk
  if (pkgPath.startsWith('echarts/') || pkgPath.startsWith('zrender/')) return 'vendor-echarts'
  if (
    pkgPath.startsWith('vue/') ||
    pkgPath.startsWith('@vue/') ||
    pkgPath.startsWith('vue-router/') ||
    pkgPath.startsWith('pinia/') ||
    pkgPath.startsWith('vue-demi/')
  ) return 'vendor-vue'
  if (pkgPath.startsWith('element-plus/') || pkgPath.startsWith('@element-plus/')) return 'vendor-element'
  return 'vendor-misc'
}

export default defineConfig({
  base: process.env.VITE_BASE || '/',
  plugins: [vue()],
  server: {
    port: 5173,
    proxy: {
      '/api': {
        // 默认代理到 8000；本机 8000 被其它服务占用时可用 VITE_API_TARGET 覆盖（如 http://127.0.0.1:8011）
        target: process.env.VITE_API_TARGET || 'http://localhost:8000',
        changeOrigin: true,
      },
    },
  },
  build: {
    rollupOptions: {
      output: {
        manualChunks: resolveVendorChunk,
      },
    },
  },
})
