export async function api(path, { method = 'GET', body } = {}) {
  const multipart = body instanceof FormData
  const response = await fetch('/api' + path, {
    method,
    credentials: 'same-origin',
    headers: {
      ...(!['GET', 'HEAD'].includes(method) ? { 'X-Ortolab-Request': '1' } : {}),
      ...(body && !multipart ? { 'Content-Type': 'application/json' } : {}),
    },
    body: body && !multipart ? JSON.stringify(body) : body,
  })
  if (response.status === 204) return null
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}))
    const error = new Error(payload.error || 'Sunucu isteği tamamlanamadı.')
    error.status = response.status
    throw error
  }
  return response.json()
}

export async function apiFile(path) {
  const response = await fetch('/api' + path, { credentials: 'same-origin' })
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}))
    throw new Error(payload.error || 'Dosya indirilemedi.')
  }
  return response.blob()
}
