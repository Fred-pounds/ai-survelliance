const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000').replace(/\/$/, '')

async function parseJson(response) {
  const text = await response.text()
  const body = text ? JSON.parse(text) : {}
  if (!response.ok) {
    const message = body?.error?.message || body?.detail || `Request failed (${response.status})`
    throw new Error(message)
  }
  return body
}

export async function fetchHealth() {
  const response = await fetch(`${API_BASE_URL}/health`)
  return parseJson(response)
}

export async function fetchHealthMetrics() {
  const response = await fetch(`${API_BASE_URL}/health/metrics`)
  return parseJson(response)
}

export async function fetchAlerts() {
  const response = await fetch(`${API_BASE_URL}/alerts`)
  const body = await parseJson(response)
  return Array.isArray(body.alerts) ? body.alerts : []
}

export async function fetchEvents(filters = {}) {
  const params = new URLSearchParams()
  Object.entries(filters).forEach(([key, value]) => {
    if (value === null || value === undefined || value === '') {
      return
    }
    params.set(key, `${value}`)
  })
  const query = params.toString()
  const response = await fetch(`${API_BASE_URL}/events${query ? `?${query}` : ''}`)
  const body = await parseJson(response)
  return {
    events: Array.isArray(body.events) ? body.events : [],
    total: Number.isFinite(Number(body.total)) ? Number(body.total) : 0,
    limit: Number.isFinite(Number(body.limit)) ? Number(body.limit) : 0,
    offset: Number.isFinite(Number(body.offset)) ? Number(body.offset) : 0,
    sort_by: typeof body.sort_by === 'string' ? body.sort_by : 'timestamp',
    sort_dir: typeof body.sort_dir === 'string' ? body.sort_dir : 'desc',
  }
}

export async function fetchEventById(eventId) {
  const response = await fetch(`${API_BASE_URL}/events/${eventId}`)
  return parseJson(response)
}

export async function clearAlerts() {
  const response = await fetch(`${API_BASE_URL}/alerts`, {
    method: 'DELETE',
  })
  return parseJson(response)
}

export async function fetchIncidents() {
  const response = await fetch(`${API_BASE_URL}/incidents`)
  const body = await parseJson(response)
  return Array.isArray(body.incidents) ? body.incidents : []
}

export async function fetchAlertIncidentMap() {
  const response = await fetch(`${API_BASE_URL}/incidents/alert-map`)
  const body = await parseJson(response)
  return typeof body.map === 'object' && body.map !== null ? body.map : {}
}

export async function updateIncident(incidentId, payload) {
  const response = await fetch(`${API_BASE_URL}/incidents/${incidentId}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  return parseJson(response)
}

export async function createIncident(payload = {}) {
  const response = await fetch(`${API_BASE_URL}/incidents`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  return parseJson(response)
}

export async function fetchIncidentActions(incidentId) {
  const response = await fetch(`${API_BASE_URL}/incidents/${incidentId}/actions`)
  const body = await parseJson(response)
  return Array.isArray(body.actions) ? body.actions : []
}

export async function createIncidentAction(incidentId, payload) {
  const response = await fetch(`${API_BASE_URL}/incidents/${incidentId}/actions`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  return parseJson(response)
}

export async function linkIncidentAlert(incidentId, alertId) {
  const response = await fetch(`${API_BASE_URL}/incidents/${incidentId}/events`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ alert_id: alertId }),
  })
  return parseJson(response)
}

export async function fetchIncidentAlerts(incidentId) {
  const response = await fetch(`${API_BASE_URL}/incidents/${incidentId}/events`)
  const body = await parseJson(response)
  return Array.isArray(body.alerts) ? body.alerts : []
}

export async function fetchIncidentSummary(incidentId) {
  const response = await fetch(`${API_BASE_URL}/incidents/${incidentId}/summary`)
  return parseJson(response)
}

export async function fetchAuditLogs(filters = {}) {
  const params = new URLSearchParams()
  Object.entries(filters).forEach(([key, value]) => {
    if (value === null || value === undefined || value === '') {
      return
    }
    params.set(key, `${value}`)
  })
  const query = params.toString()
  const response = await fetch(`${API_BASE_URL}/audit/logs${query ? `?${query}` : ''}`)
  const body = await parseJson(response)
  return {
    logs: Array.isArray(body.logs) ? body.logs : [],
    total: Number.isFinite(Number(body.total)) ? Number(body.total) : 0,
    limit: Number.isFinite(Number(body.limit)) ? Number(body.limit) : 0,
    offset: Number.isFinite(Number(body.offset)) ? Number(body.offset) : 0,
  }
}

export async function fetchCameras() {
  const response = await fetch(`${API_BASE_URL}/cameras`)
  const body = await parseJson(response)
  return Array.isArray(body.cameras) ? body.cameras : []
}

export async function fetchZones() {
  const response = await fetch(`${API_BASE_URL}/zones`)
  const body = await parseJson(response)
  return Array.isArray(body.zones) ? body.zones : []
}

export async function upsertZone(zoneId, payload) {
  const response = await fetch(`${API_BASE_URL}/zones/${encodeURIComponent(zoneId)}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  return parseJson(response)
}

export async function fetchRules() {
  const response = await fetch(`${API_BASE_URL}/rules`)
  const body = await parseJson(response)
  return Array.isArray(body.rules) ? body.rules : []
}

export async function upsertRule(zoneId, eventType, payload) {
  const response = await fetch(
    `${API_BASE_URL}/rules/${encodeURIComponent(zoneId)}/${encodeURIComponent(eventType)}`,
    {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }
  )
  return parseJson(response)
}

export async function fetchSources() {
  const response = await fetch(`${API_BASE_URL}/sources`)
  const body = await parseJson(response)
  return Array.isArray(body.sources) ? body.sources : []
}

export async function upsertSource(payload) {
  const response = await fetch(`${API_BASE_URL}/sources`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  return parseJson(response)
}

export async function deleteSource(sourceId) {
  const response = await fetch(`${API_BASE_URL}/sources/${encodeURIComponent(sourceId)}`, {
    method: 'DELETE',
  })
  return parseJson(response)
}

export async function startSource(sourceId) {
  const response = await fetch(`${API_BASE_URL}/sources/${encodeURIComponent(sourceId)}/start`, {
    method: 'POST',
  })
  return parseJson(response)
}

export async function stopSource(sourceId) {
  const response = await fetch(`${API_BASE_URL}/sources/${encodeURIComponent(sourceId)}/stop`, {
    method: 'POST',
  })
  return parseJson(response)
}

export async function uploadVideo(file) {
  const formData = new FormData()
  formData.append('file', file)
  const response = await fetch(`${API_BASE_URL}/upload`, {
    method: 'POST',
    body: formData,
  })
  return parseJson(response)
}

export async function deleteZone(zoneId) {
  const response = await fetch(`${API_BASE_URL}/zones/${encodeURIComponent(zoneId)}`, {
    method: 'DELETE',
  })
  return parseJson(response)
}

export async function deleteAlert(alertId) {
  const response = await fetch(`${API_BASE_URL}/alerts/${encodeURIComponent(alertId)}`, {
    method: 'DELETE',
  })
  return parseJson(response)
}

export function getSourceStreamUrl(sourceId) {
  return `${API_BASE_URL}/sources/${encodeURIComponent(sourceId)}/stream`
}

export function getSourceSnapshotUrl(sourceId) {
  return `${API_BASE_URL}/sources/${encodeURIComponent(sourceId)}/snapshot`
}

export function getSnapshotUrl(snapshotPath) {
  if (!snapshotPath) return null
  if (snapshotPath.startsWith('http')) return snapshotPath
  return `${API_BASE_URL}${snapshotPath}`
}

export async function fetchPersons() {
  const response = await fetch(`${API_BASE_URL}/persons`)
  const body = await parseJson(response)
  return Array.isArray(body.persons) ? body.persons : []
}

export async function enrollPerson(name, imageFile) {
  const formData = new FormData()
  formData.append('name', name)
  formData.append('file', imageFile)
  const response = await fetch(`${API_BASE_URL}/persons`, {
    method: 'POST',
    body: formData,
  })
  return parseJson(response)
}

export async function deletePerson(personId) {
  const response = await fetch(`${API_BASE_URL}/persons/${encodeURIComponent(personId)}`, {
    method: 'DELETE',
  })
  return parseJson(response)
}

export async function grantZoneAccess(personId, zoneId) {
  const response = await fetch(
    `${API_BASE_URL}/persons/${encodeURIComponent(personId)}/zones/${encodeURIComponent(zoneId)}`,
    { method: 'POST' }
  )
  return parseJson(response)
}

export async function revokeZoneAccess(personId, zoneId) {
  const response = await fetch(
    `${API_BASE_URL}/persons/${encodeURIComponent(personId)}/zones/${encodeURIComponent(zoneId)}`,
    { method: 'DELETE' }
  )
  return parseJson(response)
}

export function getPersonImageUrl(imagePath) {
  if (!imagePath) return null
  if (imagePath.startsWith('http')) return imagePath
  return `${API_BASE_URL}${imagePath}`
}

export { API_BASE_URL }
