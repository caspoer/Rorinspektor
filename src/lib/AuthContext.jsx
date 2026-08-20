import { useCallback, useEffect, useMemo, useState } from 'react'

import { appApi } from './api.js'
import { AuthContext } from './auth-context.js'
import { clearActiveStorageUser, initializeDatasetStorage, initializeJobStorage } from './storage.js'

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [requiresBootstrap, setRequiresBootstrap] = useState(false)
  const [loading, setLoading] = useState(true)
  const [serviceError, setServiceError] = useState('')

  const refresh = useCallback(async () => {
    setLoading(true)
    setServiceError('')
    try {
      const health = await appApi.health()
      setRequiresBootstrap(Boolean(health.requiresBootstrap))
      if (health.requiresBootstrap) {
        setUser(null)
      } else {
        try {
          const session = await appApi.me()
          setUser(session.user)
        } catch (error) {
          if (error.status === 401) setUser(null)
          else throw error
        }
      }
    } catch (error) {
      setUser(null)
      setServiceError(error.message || 'Applikasjons-API-et svarer ikke.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    let active = true
    appApi.health()
      .then(async (health) => {
        if (!active) return
        setRequiresBootstrap(Boolean(health.requiresBootstrap))
        if (health.requiresBootstrap) return null
        try {
          const session = await appApi.me()
          await initializeJobStorage(session.user.id)
          await initializeDatasetStorage(session.user)
          return session.user
        } catch (error) {
          if (error.status === 401) return null
          throw error
        }
      })
      .then((currentUser) => { if (active) setUser(currentUser || null) })
      .catch((error) => { if (active) setServiceError(error.message || 'Applikasjons-API-et svarer ikke.') })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [])

  const login = useCallback(async (values) => {
    const result = await appApi.login(values)
    await initializeJobStorage(result.user.id)
    await initializeDatasetStorage(result.user)
    setUser(result.user)
    setRequiresBootstrap(false)
    return result.user
  }, [])

  const bootstrap = useCallback(async (values) => {
    const result = await appApi.bootstrap(values)
    await initializeJobStorage(result.user.id)
    await initializeDatasetStorage(result.user)
    setUser(result.user)
    setRequiresBootstrap(false)
    return result.user
  }, [])

  const logout = useCallback(async () => {
    try { await appApi.logout() } finally {
      clearActiveStorageUser()
      setUser(null)
    }
  }, [])

  const value = useMemo(() => ({
    user, loading, requiresBootstrap, serviceError, refresh, login, bootstrap, logout,
  }), [user, loading, requiresBootstrap, serviceError, refresh, login, bootstrap, logout])

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
