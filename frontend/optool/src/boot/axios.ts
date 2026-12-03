import { defineBoot } from '#q-app'
import axios, { type AxiosInstance, type AxiosError, type InternalAxiosRequestConfig } from 'axios'
import camelcaseKeys from 'camelcase-keys'
import { Notify } from 'quasar'

import { useAuthStore } from 'stores/auth'

declare module 'vue' {
  interface ComponentCustomProperties {
    $axios: AxiosInstance
    $api: AxiosInstance
  }
}

/**
 * Axios instance for API calls
 */
const api = axios.create({
  baseURL: '/api',
  timeout: 180000,
})

function tokenUser(token: string): string | null {
  try {
    const payload = token.split('.')[1]
    if (!payload) return null
    const subject = (JSON.parse(window.atob(payload.replace(/-/g, '+').replace(/_/g, '/'))) as { sub?: unknown }).sub
    return typeof subject === 'string' ? subject : null
  } catch {
    return null
  }
}

export default defineBoot(({ app, router }) => {
  const auth = useAuthStore()

  // localStorage is shared across tabs, but each tab's Pinia state is not.
  window.addEventListener('storage', (event) => {
    if (event.storageArea !== localStorage || event.key !== 'accessToken') return
    const nextToken = event.newValue
    if (nextToken === auth.token) return
    const sameUser = !!nextToken && !!auth.me?.email && tokenUser(nextToken) === auth.me.email
    auth.setToken(nextToken)
    // Sliding-session refreshes arrive across tabs too. Keep the existing user
    // instead of fetching /auth/me and starting a refresh loop between tabs.
    if (sameUser) return
    auth.me = null
    if (!nextToken) {
      if (router.currentRoute.value.name !== 'auth') {
        void router.replace({ name: 'auth', query: { redirect: router.currentRoute.value.fullPath } })
      }
      return
    }
    void auth.fetchMe(true).then((user) => {
      if (!user || auth.token !== nextToken || router.currentRoute.value.name !== 'auth') return
      const redirect = router.currentRoute.value.query.redirect
      void router.replace(typeof redirect === 'string' && redirect.startsWith('/') ? redirect : { name: 'app-home' })
    }).catch(() => {
      if (auth.token === nextToken) auth.logout()
    })
  })

  /**
   * Attach Authorization header automatically
   */
  const attachAuth = (config: InternalAxiosRequestConfig) => {
    if (auth.token) {
      config.headers = config.headers ?? {}
      config.headers.Authorization = `Bearer ${auth.token}`
    }
    return config
  }

  /**
   * Request interceptors
   */
  axios.interceptors.request.use(attachAuth)
  api.interceptors.request.use(attachAuth)

  /**
   * Optional: handle 401 globally (token expired, revoked, etc.)
   */
  api.interceptors.response.use(
    (res) => {
      // Skip transformation for binary responses (blob, arraybuffer)
      if (res.config.responseType === 'blob' || res.config.responseType === 'arraybuffer') {
        return res
      }

      // Skip transformation for endpoints whose response keys are data (lookup keys),
      // not field names — e.g. eos-map returns { "Windows Server|2012 R2": "2023-10" },
      // and camelcaseKeys would mangle "Windows Server|2012 R2" into an unrecognizable
      // key, silently breaking every EoS lookup.
      if (res.config.url?.includes('/eos-map')) {
        return res
      }

      // Preserve user-defined 'fields' dict keys before camelCase transformation.
      // camelcaseKeys deep: true would transform e.g. eos_action_status → eosActionStatus
      // inside fields, but the frontend uses the original snake_case keys.
      type WithFields = { fields?: unknown }
      const saveFields = (item: unknown): unknown => {
        if (item && typeof item === 'object' && 'fields' in item) {
          return (item as WithFields).fields
        }
        return undefined
      }

      const savedFields = Array.isArray(res.data)
        ? res.data.map(saveFields)
        : saveFields(res.data)

      res.data = camelcaseKeys(res.data, { deep: true, exclude: [/[가-힣]/, /^[A-Z][A-Z0-9_]*$/, /^\//] })

      // Restore original fields keys
      if (Array.isArray(res.data) && Array.isArray(savedFields)) {
        res.data.forEach((item: unknown, i: number) => {
          if (item && typeof item === 'object' && 'fields' in item && savedFields[i] !== undefined) {
            ;(item as WithFields).fields = savedFields[i]
          }
        })
      } else if (res.data && typeof res.data === 'object' && 'fields' in res.data && savedFields !== undefined) {
        ;(res.data as WithFields).fields = savedFields
      }

      // 내부망 슬라이딩 세션: 요청마다 백엔드가 갱신된 토큰을 헤더로 내려주면 조용히 교체
      const refreshed = res.headers?.['x-refreshed-token']
      const requestToken = res.config.headers?.Authorization
      if (typeof refreshed === 'string' && refreshed && auth.token
        && requestToken === `Bearer ${auth.token}`
        && localStorage.getItem('accessToken') === auth.token
        && refreshed !== auth.token) {
        auth.setToken(refreshed)
      }

      return res
    },
    (err: unknown) => {
      const error = err instanceof Error ? err : new Error(String(err))
      const status = (err as AxiosError)?.response?.status

      if (status === 401) {
        const requestToken = (err as AxiosError)?.config?.headers?.Authorization
        if (requestToken && requestToken !== `Bearer ${auth.token}`) return Promise.reject(error)
        auth.logout()
        Notify.create({
          type: 'warning',
          message: '세션이 만료되었습니다. 다시 로그인해 주세요.',
          timeout: 4000,
        })
        void router.replace({ name: 'auth' })
      }

      return Promise.reject(error)
    }
  )

  // Make available in Options API
  app.config.globalProperties.$axios = axios
  app.config.globalProperties.$api = api
})

export { api }
