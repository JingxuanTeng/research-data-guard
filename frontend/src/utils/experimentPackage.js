import api from '../api'
import { ElMessage } from '../plugins/services'

export async function downloadExperiment(id) {
  try {
    const { data } = await api.get(`/experiments/${id}/package`, {
      responseType: 'blob',
      timeout: 120000,
    })
    const url = URL.createObjectURL(data)
    const link = document.createElement('a')
    link.href = url
    link.download = `experiment-${id}.zip`
    link.click()
    setTimeout(() => URL.revokeObjectURL(url), 30000)
  } catch (error) {
    const body = error.response?.data
    let message = '导出失败，请核对实验权限与输入版本'
    if (body instanceof Blob) {
      try {
        const result = JSON.parse(await body.text())
        message = result.message || message
      } catch {
        // 网络代理可能返回非 JSON 响应。
      }
    }
    ElMessage.error(message)
  }
}
