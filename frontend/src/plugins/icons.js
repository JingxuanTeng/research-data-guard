/**
 * Element Plus 图标按需注册。
 *
 * `@element-plus/icons-vue` 共导出 293 个图标组件，原 `main.js` 用
 * `for (const [key, component] of Object.entries(ElementPlusIconsVue)) app.component(key, component)`
 * 全量注册，会把全部图标打进产物。此处只登记模板实际引用到的图标。
 *
 * 维护约定：模板新增图标时在此补登记，否则渲染为空。
 * （本次冲刺新增 9 导航用到的 Tickets / Setting。）
 */
import {
  ArrowDown,
  ChatDotRound,
  DataAnalysis,
  Delete,
  Document,
  Files,
  Folder,
  Moon,
  Odometer,
  Setting,
  Share,
  Sunny,
  Tickets,
  TrendCharts,
  UploadFilled,
  Warning,
} from '@element-plus/icons-vue'

const icons = {
  ArrowDown,
  ChatDotRound,
  DataAnalysis,
  Delete,
  Document,
  Files,
  Folder,
  Moon,
  Odometer,
  Setting,
  Share,
  Sunny,
  Tickets,
  TrendCharts,
  UploadFilled,
  Warning,
}

/**
 * 把图标注册为全局组件（模板中直接写 `<Folder />` 这类 PascalCase 标签）。
 * @param {import('vue').App} app Vue 应用实例
 */
export function installIcons (app) {
  for (const [name, component] of Object.entries(icons)) {
    app.component(name, component)
  }
}
