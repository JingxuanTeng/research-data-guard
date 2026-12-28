import axios from 'axios'

const BASE_PREFIX = (import.meta.env.BASE_URL || '/').replace(/\/$/, '')

const api = axios.create({
  baseURL: `${BASE_PREFIX}/api/v1`,
  timeout: 30000,
})

/** 从统一错误体 {code, message, data, detail} 中取出可直接展示的文案 */
function messageFrom(data) {
  if (!data) return ''
  if (typeof data === 'string') return data
  if (typeof data.message === 'string' && data.message) return data.message
  if (typeof data.detail === 'string' && data.detail) return data.detail
  if (Array.isArray(data.detail)) {
    return data.detail
      .map((item) => (item?.msg ? `${(item.loc || []).slice(1).join('.')} ${item.msg}` : String(item)))
      .join('；')
  }
  return ''
}

api.interceptors.request.use((config) => {
  const token = localStorage.getItem('token')
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

api.interceptors.response.use(
  (response) => response,
  (error) => {
    const status = error.response?.status
    const data = error.response?.data
    const message = messageFrom(data)
    if (message) {
      // 后端统一错误体已含 message；旧页面仍读 detail，这里补齐为字符串，避免渲染 [object Object]
      error.apiMessage = message
      if (data && typeof data === 'object' && typeof data.detail !== 'string') {
        data.detail = message
      }
    }
    // 登录页自身返回 401 时只提示，不跳转（否则整页刷新会丢掉错误提示）
    if (status === 401 && !window.location.pathname.startsWith(`${BASE_PREFIX}/login`)) {
      localStorage.removeItem('token')
      localStorage.removeItem('userInfo')
      window.location.href = `${BASE_PREFIX}/login`
    }
    return Promise.reject(error)
  }
)

/** 统一的错误文案取值：优先后端 message，其次 axios 自带 message，最后兜底 */
export function errorMessage(error, fallback = '操作失败') {
  return error?.apiMessage || messageFrom(error?.response?.data) || error?.message || fallback
}

export default api
