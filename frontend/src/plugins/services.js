/**
 * Element Plus 服务式组件统一出口。
 *
 * 视图里原先写 `import { ElMessage } from 'element-plus'`，会经根入口 `es/index.mjs` 的
 * `makeInstaller([...全量组件])` 把整库拖进产物（详见 plugins/element.js 注释）。
 * 此处改为深层入口的单一再导出，视图统一从本模块取值：
 *
 * ```js
 * import { ElMessage, ElMessageBox } from '../plugins/services'
 * ```
 */
export { ElMessage } from 'element-plus/es/components/message/index.mjs'
export { ElMessageBox } from 'element-plus/es/components/message-box/index.mjs'
