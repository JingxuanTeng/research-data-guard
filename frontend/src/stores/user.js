import { defineStore } from 'pinia'
import api from '../api'

export const useUserStore = defineStore('user', {
  state: () => ({
    token: localStorage.getItem('token') || '',
    userInfo: JSON.parse(localStorage.getItem('userInfo') || 'null'),
  }),
  actions: {
    async login(username, password) {
      const res = await api.post('/auth/login', { username, password })
      if (res.data.code === 0) {
        const d = res.data.data
        this.token = d.access_token
        this.userInfo = {
          user_id: d.user_id,
          username: d.username,
          display_name: d.display_name,
          role: d.role,
        }
        localStorage.setItem('token', this.token)
        localStorage.setItem('userInfo', JSON.stringify(this.userInfo))
      }
      return res.data
    },
    logout() {
      this.token = ''
      this.userInfo = null
      localStorage.removeItem('token')
      localStorage.removeItem('userInfo')
    },
  },
})
