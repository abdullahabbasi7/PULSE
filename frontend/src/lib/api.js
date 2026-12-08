// Small fetch wrapper for the PULSE API.
// - Adds the access token to every request.
// - On a 401 it refreshes the tokens once and retries.
// - If refreshing fails, it clears the tokens and fires a 'pulse:logout' event.

const BASE = '/api/v1'
const STORAGE_KEY = 'pulse.tokens'

export function getTokens() {
  try {
    return JSON.parse(localStorage.getItem(STORAGE_KEY))
  } catch {
    return null
  }
}

export function setTokens(tokens) {
  try {
    if (tokens) localStorage.setItem(STORAGE_KEY, JSON.stringify(tokens))
    else localStorage.removeItem(STORAGE_KEY)
  } catch {
    // Storage can be unavailable (private mode); the app still works for this tab.
  }
}

export class ApiError extends Error {
  constructor(status, message, data) {
    super(message)
    this.status = status
    this.data = data
  }
}

const FIELD_LABELS = { window_start: 'Arrive after', window_end: 'Arrive before', service_minutes: 'Minutes there', load_kg: 'Load kg', place_id: 'Place' }

function fieldLabel(key) {
  return FIELD_LABELS[key] || key.replace(/_/g, ' ').replace(/^\w/, (c) => c.toUpperCase())
}

function messageFrom(data, status) {
  const detail = data?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail) && detail.length > 0) {
    return detail
      .map((item) => {
        const loc = Array.isArray(item.loc) ? item.loc : []
        const field = loc[loc.length - 1]
        const text = (item.msg || '').replace(/^Value error, /, '')
        // Name the field the way the form does ("Stop 1, Arrive before"), never the raw key.
        const where = []
        const row = loc.findIndex((part, i) => typeof part === 'number' && i > 0)
        if (row > 0) where.push(`${String(loc[row - 1]).replace(/s$/, '').replace(/^\w/, (c) => c.toUpperCase())} ${loc[row] + 1}`)
        if (field && field !== 'body' && typeof field === 'string') where.push(fieldLabel(field))
        return where.length ? `${where.join(', ')}: ${text}` : text
      })
      .join(' ')
  }
  if (status >= 500) {
    return status === 500 && data
      ? 'The PULSE server hit an error. Please try again; if it keeps happening, check the backend logs.'
      : 'The PULSE server is not responding. It may still be starting; wait a minute and try again.'
  }
  return 'Something went wrong. Please try again.'
}

// Text to show the user for any error thrown by api() (or a network failure).
export function errorText(err) {
  if (err instanceof ApiError) return err.message
  return 'Could not reach the PULSE server. Check your connection and try again.'
}

let refreshInFlight = null

async function refreshTokens() {
  const tokens = getTokens()
  if (!tokens?.refresh_token) return false
  if (!refreshInFlight) {
    refreshInFlight = fetch(`${BASE}/auth/refresh`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh_token: tokens.refresh_token }),
    })
      .then(async (response) => {
        if (!response.ok) return false
        setTokens(await response.json())
        return true
      })
      .catch(() => false)
      .finally(() => {
        refreshInFlight = null
      })
  }
  return refreshInFlight
}

export async function api(path, { method = 'GET', body, auth = true, retry = true } = {}) {
  const headers = {}
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  const tokens = getTokens()
  if (auth && tokens?.access_token) headers.Authorization = `Bearer ${tokens.access_token}`

  let response
  try {
    response = await fetch(`${BASE}${path}`, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    })
  } catch {
    throw new ApiError(0, 'Cannot reach the PULSE server. Check that the backend is running.')
  }

  if (response.status === 401 && auth) {
    if (retry && (await refreshTokens())) {
      return api(path, { method, body, auth, retry: false })
    }
    setTokens(null)
    window.dispatchEvent(new Event('pulse:logout'))
  }

  const data = response.status === 204 ? null : await response.json().catch(() => null)
  if (!response.ok) throw new ApiError(response.status, messageFrom(data, response.status), data)
  return data
}

// Downloads a file (such as a CSV report) from an authenticated endpoint.
export async function apiDownload(path, filename) {
  const tokens = getTokens()
  const response = await fetch(`${BASE}${path}`, {
    headers: tokens?.access_token ? { Authorization: `Bearer ${tokens.access_token}` } : {},
  })
  if (!response.ok) {
    const data = await response.json().catch(() => null)
    throw new ApiError(response.status, messageFrom(data, response.status), data)
  }
  const url = URL.createObjectURL(await response.blob())
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
