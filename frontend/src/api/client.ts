import axios from 'axios'

export const api = axios.create({
  baseURL: import.meta.env.DEV ? 'http://localhost:4100' : '',
  timeout: 60000,
})

api.interceptors.response.use(
  r => r,
  err => {
    const msg = err.response?.data?.error?.message || err.message
    console.error('[api]', msg)
    return Promise.reject(new Error(msg))
  }
)
