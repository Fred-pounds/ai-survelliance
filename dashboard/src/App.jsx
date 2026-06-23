import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  API_BASE_URL,
  clearAlerts,
  createIncidentAction,
  deleteAlert,
  deleteSource,
  deletePerson,
  deleteZone,
  enrollPerson,
  fetchCameras,
  fetchEvents,
  fetchHealthMetrics,
  fetchAlertIncidentMap,
  fetchIncidents,
  fetchPersons,
  fetchRules,
  fetchSources,
  fetchZones,
  getPersonImageUrl,
  grantZoneAccess,
  revokeZoneAccess,
  startSource,
  stopSource,
  updateIncident,
  uploadVideo,
  upsertSource,
  upsertZone,
  upsertRule,
  getSourceSnapshotUrl,
  getSourceStreamUrl,
  getSnapshotUrl,
} from './api'

const modes = [
  { id: 'monitor', label: 'Command', short: 'CMD' },
  { id: 'logs', label: 'Event Log', short: 'LOG' },
  { id: 'hardware', label: 'Hardware', short: 'HW' },
  { id: 'persons', label: 'Persons', short: 'ID' },
]

const INCIDENT_ACTIONS = {
  acknowledge: { nextStatus: 'acknowledged', actionType: 'acknowledge', label: 'Acknowledge' },
  escalate: { nextStatus: 'in_progress', actionType: 'escalate', label: 'Escalate', priority: 'high' },
  resolve: { nextStatus: 'resolved', actionType: 'resolve', label: 'Resolve' },
}

function isIncidentActionAvailable(status, actionKey) {
  if (status === 'resolved' || status === 'dismissed') return false
  if (actionKey === 'acknowledge') return status === 'open'
  return true
}

function ZoneDrawer({ points, onClick, onClear, onSave, saveLabel = 'Lock Zone', streamUrl }) {
  const containerRef = useRef(null)
  const imgRef = useRef(null)
  const [previewSrc, setPreviewSrc] = useState(null)
  // Pixel bounds of the displayed image within the container (object-fit: contain aware)
  const [imgBounds, setImgBounds] = useState(null)

  useEffect(() => {
    if (!streamUrl) return
    let active = true
    const poll = () => {
      if (!active) return
      const url = `${streamUrl}?t=${Date.now()}`
      const img = new window.Image()
      img.onload = () => { if (active) { setPreviewSrc(url); setTimeout(poll, 150) } }
      img.onerror = () => { if (active) setTimeout(poll, 1000) }
      img.src = url
    }
    poll()
    return () => { active = false }
  }, [streamUrl])

  // Recompute image bounds when each frame loads — captures natural dimensions
  const handleImgLoad = useCallback(() => {
    if (!containerRef.current || !imgRef.current) return
    const natW = imgRef.current.naturalWidth
    const natH = imgRef.current.naturalHeight
    if (!natW || !natH) return
    const rect = containerRef.current.getBoundingClientRect()
    const scale = Math.min(rect.width / natW, rect.height / natH)
    const dispW = natW * scale
    const dispH = natH * scale
    setImgBounds({
      left: (rect.width - dispW) / 2,
      top: (rect.height - dispH) / 2,
      width: dispW,
      height: dispH,
    })
  }, [])

  const handleCanvasClick = (e) => {
    if (!containerRef.current) return
    const rect = containerRef.current.getBoundingClientRect()

    let x, y
    if (imgBounds && imgBounds.width > 0 && imgBounds.height > 0) {
      // Subtract pillarbox/letterbox offset so coords are image-relative (0–1)
      x = (e.clientX - rect.left - imgBounds.left) / imgBounds.width
      y = (e.clientY - rect.top - imgBounds.top) / imgBounds.height
      x = Math.max(0, Math.min(1, x))
      y = Math.max(0, Math.min(1, y))
    } else {
      // Fallback before first image load
      x = (e.clientX - rect.left) / rect.width
      y = (e.clientY - rect.top) / rect.height
    }
    onClick({ x: x.toFixed(4), y: y.toFixed(4) })
  }

  const svgPoints = points.map(p => `${p.x * 100},${p.y * 100}`).join(' ')

  // SVG covers exactly the displayed image area so drawn polygon aligns with video
  const svgStyle = imgBounds
    ? { position: 'absolute', left: imgBounds.left, top: imgBounds.top, width: imgBounds.width, height: imgBounds.height, zIndex: 1 }
    : { position: 'absolute', inset: 0, zIndex: 1 }

  return (
    <div className="zone-drawer">
      <div
        ref={containerRef}
        className="drawer-canvas"
        onClick={handleCanvasClick}
      >
        {previewSrc && (
          <img
            ref={imgRef}
            src={previewSrc}
            alt=""
            onLoad={handleImgLoad}
            style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'contain', pointerEvents: 'none', zIndex: 0 }}
          />
        )}
        <svg viewBox="0 0 100 100" preserveAspectRatio="none" style={svgStyle}>
          {points.length > 2 && (
            <polygon
              points={svgPoints}
              fill="rgba(0, 242, 255, 0.2)"
              stroke="var(--cyan)"
              strokeWidth="0.5"
            />
          )}
          {points.map((p, i) => (
            <circle
              key={i}
              cx={p.x * 100}
              cy={p.y * 100}
              r="1.5"
              fill="var(--cyan)"
            />
          ))}
        </svg>
        <div className="drawer-hint" style={{ zIndex: 2, position: 'relative' }}>Click to define polygon vertices</div>
      </div>
      <div className="drawer-controls">
        <button className="btn-secondary" onClick={onClear}>Clear</button>
        <button className="btn-primary" onClick={onSave} disabled={points.length < 3}>
          {saveLabel}
        </button>
      </div>
    </div>
  )
}

function mapEventToUI(event) {
  const date = new Date(event.timestamp * 1000)
  const time = date.toLocaleTimeString('en-GB', { hour12: false })
  const isIntrusion = event.event_type === 'intrusion'
  const isAuthorized = event.event_type === 'authorized_access'
  const confPct = event.confidence != null ? Math.round(event.confidence * 100) : null

  return {
    id: `AL-${event.id}`,
    alertId: event.id,
    eventType: event.event_type,
    type: isAuthorized ? 'Authorized' : isIntrusion ? 'Zone Breach' : 'Loitering',
    location: `${event.camera_id} / ${event.zone_id}`,
    time,
    personId: `Person #${event.track_id}`,
    personName: event.person_name || null,
    cameraId: event.camera_id,
    confidence: confPct ?? '--',
    explanation: isAuthorized
      ? `${event.person_name || `Track ${event.track_id}`} was authorized to access ${event.zone_id} at ${time}.`
      : isIntrusion
      ? `Track ${event.track_id} entered restricted zone ${event.zone_id} at ${time}.`
      : `Track ${event.track_id} exceeded dwell threshold in ${event.zone_id}.`,
    status: isAuthorized ? 'authorized' : isIntrusion ? 'critical' : 'threat',
    behaviorLabel: isAuthorized ? 'Authorized' : isIntrusion ? 'Zone Breach' : 'Loitering',
    zoneTag: event.zone_id,
    snapshot_path: event.snapshot_path,
    rawTimestamp: event.timestamp,
  }
}

function App() {
  // --- Data state ---
  const [events, setEvents] = useState([])
  const [incidents, setIncidents] = useState([])
  const [incidentsByAlertId, setIncidentsByAlertId] = useState({})
  const [healthMetrics, setHealthMetrics] = useState(null)
  const [cameras, setCameras] = useState([])
  const [zones, setZones] = useState([])
  const [rules, setRules] = useState([])
  const [sources, setSources] = useState([])
  const [persons, setPersons] = useState([])
  const [loadingData, setLoadingData] = useState(true)
  const [loadError, setLoadError] = useState(null)
  const [actionError, setActionError] = useState(null)

  // --- UI state ---
  const [activeMode, setActiveMode] = useState('monitor')
  const [selectedAlertId, setSelectedAlertId] = useState(null)
  const [autoCycleEnabled, setAutoCycleEnabled] = useState(true)

  // --- Derived UI data ---
  const uiAlerts = useMemo(() => events.map(mapEventToUI), [events])
  const securityAlerts = useMemo(() => uiAlerts.filter(a => a.eventType !== 'authorized_access'), [uiAlerts])
  const accessLog = useMemo(() => uiAlerts.filter(a => a.eventType === 'authorized_access'), [uiAlerts])

  const selectedAlert = useMemo(
    () => uiAlerts.find((a) => a.id === selectedAlertId) || uiAlerts[0] || null,
    [uiAlerts, selectedAlertId],
  )

  const openIncidentCount = useMemo(
    () => incidents.filter((i) => ['open', 'acknowledged', 'in_progress'].includes(i.status)).length,
    [incidents],
  )

  // --- Load all data ---
  const loadData = useCallback(async () => {
    try {
      const results = await Promise.allSettled([
        fetchEvents({ limit: 50, sort_dir: 'desc' }),
        fetchIncidents(),
        fetchHealthMetrics(),
        fetchCameras(),
        fetchZones(),
        fetchRules(),
        fetchSources(),
        fetchPersons(),
      ])

      const [e, i, m, c, z, r, s, p] = results
      if (e.status === 'fulfilled') setEvents(e.value.events)
      if (i.status === 'fulfilled') setIncidents(i.value)
      if (m.status === 'fulfilled') setHealthMetrics(m.value)
      if (c.status === 'fulfilled') setCameras(c.value)
      if (z.status === 'fulfilled') setZones(z.value)
      if (r.status === 'fulfilled') setRules(r.value)
      if (s.status === 'fulfilled') setSources(s.value)
      if (p.status === 'fulfilled') setPersons(p.value)

      // Alert to Incident mapping — single query instead of one request per incident
      try {
        const alertMap = await fetchAlertIncidentMap()
        setIncidentsByAlertId(alertMap)
      } catch (_) {
        setIncidentsByAlertId({})
      }

      setLoadError(null)
    } catch (err) {
      setLoadError(err.message || 'Failed to load data')
    } finally {
      setLoadingData(false)
    }
  }, [])

  useEffect(() => {
    loadData()
  }, [loadData])

  // --- SSE real-time updates ---
  const sseRef = useRef(null)
  useEffect(() => {
    function connect() {
      if (sseRef.current) sseRef.current.close()
      const es = new EventSource(`${API_BASE_URL}/stream`)
      sseRef.current = es

      es.addEventListener('update', async (e) => {
        try {
          const msg = JSON.parse(e.data)
          if (msg.type === 'alert.created') {
            loadData() // Refresh on new alerts
          }
          if (msg.type === 'incident.created' || msg.type === 'incident.updated') {
            loadData()
          }
          if (msg.type === 'source.updated' || msg.type === 'source.deleted') {
            loadData()
          }
        } catch (_) {}
      })

      es.onerror = () => {
        es.close()
        setTimeout(connect, 5000)
      }
    }
    connect()
    return () => sseRef.current?.close()
  }, [loadData])

  // --- Auto-cycle through alerts ---
  useEffect(() => {
    if (!autoCycleEnabled || uiAlerts.length === 0) return undefined
    const id = window.setInterval(() => {
      setSelectedAlertId((cur) => {
        const idx = uiAlerts.findIndex((a) => a.id === cur)
        const next = idx === uiAlerts.length - 1 ? 0 : idx + 1
        return uiAlerts[next]?.id ?? uiAlerts[0]?.id ?? null
      })
    }, 8000)
    return () => window.clearInterval(id)
  }, [autoCycleEnabled, uiAlerts])

  // --- Action handlers ---
  async function handleAction(alertId, actionType) {
    const alert = uiAlerts.find((a) => a.id === alertId)
    const config = INCIDENT_ACTIONS[actionType]
    if (!alert || !config) return

    const incident = incidentsByAlertId[alert.alertId]
    if (!incident) {
      setActionError('No incident linked to this alert yet')
      return
    }

    setActionError(null)
    try {
      if (incident.status !== config.nextStatus || config.priority) {
        const patch = { status: config.nextStatus }
        if (config.priority) patch.priority = config.priority
        await updateIncident(incident.id, patch)
      }
      await createIncidentAction(incident.id, {
        action: config.actionType,
        actor: 'dashboard-operator',
      })
      loadData()
    } catch (err) {
      setActionError(`${config.label} failed: ${err.message}`)
    }
  }

  const [newSource, setNewSource] = useState({ id: '', name: '', type: 'webcam', path: '' })
  const [uploadProgress, setUploadProgress] = useState(null)

  // --- Log filter state ---
  const [logFilter, setLogFilter] = useState({ type: 'all', camera: 'all' })

  const filteredAlerts = useMemo(() => {
    return uiAlerts.filter(a => {
      if (logFilter.type !== 'all' && a.status !== logFilter.type) return false
      if (logFilter.camera !== 'all' && a.cameraId !== logFilter.camera) return false
      return true
    })
  }, [uiAlerts, logFilter])

  const uniqueCameras = useMemo(() => [...new Set(uiAlerts.map(a => a.cameraId))], [uiAlerts])

  // --- Live stream source selection ---
  const activeSource = useMemo(() => sources.find(s => s.status === 'running'), [sources])
  const [liveFrameSrc, setLiveFrameSrc] = useState(null)

  useEffect(() => {
    if (!activeSource) { setLiveFrameSrc(null); return }
    let active = true
    const snap = () => `${getSourceSnapshotUrl(activeSource.id)}?t=${Date.now()}`
    setLiveFrameSrc(snap())
    const poll = () => {
      if (!active) return
      const url = snap()
      const img = new window.Image()
      img.onload = () => { if (active) { setLiveFrameSrc(url); setTimeout(poll, 100) } }
      img.onerror = () => { if (active) setTimeout(poll, 800) }
      img.src = url
    }
    setTimeout(poll, 100)
    return () => { active = false }
  }, [activeSource?.id])

  // --- Persons State ---
  const [enrollForm, setEnrollForm] = useState({ name: '', file: null })
  const [enrollStatus, setEnrollStatus] = useState(null)

  async function handleEnroll() {
    if (!enrollForm.name.trim() || !enrollForm.file) return
    setEnrollStatus('Enrolling...')
    try {
      await enrollPerson(enrollForm.name.trim(), enrollForm.file)
      setEnrollForm({ name: '', file: null })
      setEnrollStatus(null)
      loadData()
    } catch (err) {
      setEnrollStatus(null)
      setActionError(`Enroll failed: ${err.message}`)
    }
  }

  async function handleDeletePerson(personId) {
    if (!window.confirm('Remove this person from the system?')) return
    try {
      await deletePerson(personId)
      loadData()
    } catch (err) {
      setActionError(`Delete failed: ${err.message}`)
    }
  }

  async function handleGrantAccess(personId, zoneId) {
    try {
      await grantZoneAccess(personId, zoneId)
      loadData()
    } catch (err) {
      setActionError(`Grant access failed: ${err.message}`)
    }
  }

  async function handleRevokeAccess(personId, zoneId) {
    try {
      await revokeZoneAccess(personId, zoneId)
      loadData()
    } catch (err) {
      setActionError(`Revoke access failed: ${err.message}`)
    }
  }

  function renderPersons() {
    const unassignedZones = (person) =>
      zones.filter(z => !person.authorized_zones.includes(z.id))

    return (
      <div className="hardware-console">
        <header className="console-head">
          <h1>Persons Registry</h1>
          <p>Enroll authorized individuals to suppress false-positive alerts in their permitted zones</p>
        </header>

        <div className="hardware-grid">
          <section className="registration-panel">
            <h3>Enroll New Person</h3>
            <div className="form-group">
              <input
                placeholder="Full name"
                value={enrollForm.name}
                onChange={e => setEnrollForm({ ...enrollForm, name: e.target.value })}
              />
              <div className="upload-box">
                <label>
                  <input
                    type="file"
                    accept="image/*"
                    hidden
                    onChange={e => setEnrollForm({ ...enrollForm, file: e.target.files[0] || null })}
                  />
                  <span className="btn-secondary">
                    {enrollForm.file ? enrollForm.file.name : 'Choose face photo'}
                  </span>
                </label>
              </div>
              <button
                className="btn-primary"
                onClick={handleEnroll}
                disabled={!enrollForm.name.trim() || !enrollForm.file || !!enrollStatus}
              >
                {enrollStatus || 'Enroll'}
              </button>
            </div>
            <p className="section-eyebrow" style={{ marginTop: 16 }}>
              Use a clear frontal photo. One photo per person is enough.
            </p>
          </section>

          <section className="inventory-panel">
            <h3>Enrolled Persons ({persons.length})</h3>
            {persons.length === 0 ? (
              <p className="empty-note" style={{ marginTop: 16 }}>No persons enrolled yet.</p>
            ) : (
              <div className="source-items">
                {persons.map(person => (
                  <div key={person.id} className="person-card">
                    <div className="person-photo">
                      {person.image_path ? (
                        <img src={getPersonImageUrl(person.image_path)} alt={person.name} />
                      ) : (
                        <div className="person-photo-placeholder">?</div>
                      )}
                    </div>
                    <div className="person-info">
                      <strong>{person.name}</strong>
                      <div className="person-zones">
                        {person.authorized_zones.length === 0 ? (
                          <span className="zone-tag-rule" style={{ opacity: 0.4 }}>no zone access</span>
                        ) : (
                          person.authorized_zones.map(zid => (
                            <span key={zid} className="zone-tag-rule">
                              {zid.replace(/^z-[^-]+-\d+-/, 'zone-')}
                              <button
                                className="zone-tag-revoke"
                                title="Revoke access"
                                onClick={() => handleRevokeAccess(person.id, zid)}
                              >×</button>
                            </span>
                          ))
                        )}
                      </div>
                      {unassignedZones(person).length > 0 && (
                        <select
                          className="person-zone-select"
                          defaultValue=""
                          onChange={e => {
                            if (e.target.value) handleGrantAccess(person.id, e.target.value)
                            e.target.value = ''
                          }}
                        >
                          <option value="" disabled>+ Grant zone access</option>
                          {unassignedZones(person).map(z => (
                            <option key={z.id} value={z.id}>
                              {z.id.replace(/^z-[^-]+-\d+-/, 'zone-')} ({z.camera_id})
                            </option>
                          ))}
                        </select>
                      )}
                    </div>
                    <button className="del" onClick={() => handleDeletePerson(person.id)}>×</button>
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>
      </div>
    )
  }

  // --- Zone Drawing State ---
  const [configuringSource, setConfiguringSource] = useState(null)
  const [drawPoints, setDrawPoints] = useState([])
  const [ruleConfig, setRuleConfig] = useState({ loiterSeconds: 30, intrusionEnabled: true })
  const [editingZoneId, setEditingZoneId] = useState(null)

  function handleEditZone(zone) {
    const src = sources.find(s => s.id === zone.camera_id)
    if (!src) { setActionError('Source not found for this zone'); return }
    const pts = zone.polygon.split(';').map(pt => {
      const [x, y] = pt.split(',')
      return { x: parseFloat(x).toFixed(3), y: parseFloat(y).toFixed(3) }
    })
    const zoneRules = rules.filter(r => r.zone_id === zone.id)
    const loiterRule = zoneRules.find(r => r.event_type === 'loitering')
    const intrusionRule = zoneRules.find(r => r.event_type === 'intrusion')
    setConfiguringSource(src)
    setEditingZoneId(zone.id)
    setDrawPoints(pts)
    setRuleConfig({
      loiterSeconds: loiterRule?.threshold_seconds ?? 30,
      intrusionEnabled: !!intrusionRule?.enabled,
    })
  }

  async function handleAddSource() {
    if (!newSource.id || !newSource.name || !newSource.path) return
    try {
      await upsertSource(newSource)
      setNewSource({ id: '', name: '', type: 'webcam', path: '' })
      loadData()
    } catch (err) {
      setActionError(`Source error: ${err.message}`)
    }
  }

  async function handleToggleSource(source) {
    try {
      source.status === 'running' ? await stopSource(source.id) : await startSource(source.id)
      loadData()
    } catch (err) {
      setActionError(`Toggle error: ${err.message}`)
    }
  }

  async function handleFileChange(e) {
    const file = e.target.files[0]
    if (!file) return
    setUploadProgress('Uploading...')
    try {
      const res = await uploadVideo(file)
      await upsertSource({
        id: `file-${Date.now()}`,
        name: file.name,
        type: 'file',
        path: res.path,
      })
      setUploadProgress(null)
      loadData()
    } catch (err) {
      setUploadProgress(null)
      setActionError(`Upload failed: ${err.message}`)
    }
  }

  async function handleSaveZone() {
    if (!configuringSource || drawPoints.length < 3) return
    const zoneId = editingZoneId || `z-${configuringSource.id}-${Date.now()}`
    const polygonSpec = drawPoints.map(p => `${p.x},${p.y}`).join(';')

    try {
      await upsertZone(zoneId, {
        camera_id: configuringSource.id,
        polygon: polygonSpec,
        description: `Visual zone for ${configuringSource.name}`
      })
      await upsertRule(zoneId, 'loitering', {
        enabled: true,
        threshold_seconds: ruleConfig.loiterSeconds,
        cooldown_seconds: 60
      })
      if (ruleConfig.intrusionEnabled) {
        await upsertRule(zoneId, 'intrusion', {
          enabled: true,
          threshold_seconds: 0,
          cooldown_seconds: 5
        })
      }
      setDrawPoints([])
      setConfiguringSource(null)
      setEditingZoneId(null)
      loadData()
    } catch (err) {
      setActionError(`Failed to save zone: ${err.message}`)
    }
  }

  // --- Render Helpers ---
  function renderMonitor() {
    return (
      <div className="sentinel-monitor">
        <div className="viewport-shell">
          <div className="video-canvas">
            {activeSource && liveFrameSrc ? (
              <img
                src={liveFrameSrc}
                alt="Live Stream"
                className="live-stream-img"
              />
            ) : (
              <div className="signal-lost">
                <div className="glitch-text">NO SIGNAL</div>
                <p>Start a source in Hardware console</p>
              </div>
            )}
            
            <div className="scan-lines" />
            <div className="corner-accents" />
            
            {/* Overlay Feed: recent security alerts + authorized events */}
            <div className="overlay-feed">
              {uiAlerts.slice(0, 4).map((alert) => (
                <div key={alert.id} className={`overlay-alert ${alert.status}`}>
                  <div className="alert-badge">{alert.type}</div>
                  <div className="alert-content">
                    <strong>{alert.eventType === 'authorized_access' ? (alert.personName || alert.cameraId) : alert.cameraId}</strong>
                    <span>{alert.zoneTag}</span>
                  </div>
                  <div className="alert-time">{alert.time}</div>
                </div>
              ))}
            </div>
          </div>
        </div>

        <aside className="monitor-sidebar">
          <div className="sidebar-section">
            <p className="section-eyebrow">Active Alerts</p>
            <div className="alert-list">
              {securityAlerts.length === 0 ? (
                <p className="empty-note">Awaiting sensor data...</p>
              ) : (
                securityAlerts.map(alert => (
                  <div key={alert.id} className={`lite-alert-card ${alert.status}`}>
                    <div className="flex justify-between items-center mb-1">
                      <span className="text-xs font-bold">{alert.type}</span>
                      <span className="text-[10px] opacity-60">{alert.time}</span>
                    </div>
                    <p className="text-xs opacity-80 truncate">{alert.location}</p>
                  </div>
                ))
              )}
            </div>
          </div>

          {accessLog.length > 0 && (
            <div className="sidebar-section">
              <p className="section-eyebrow">Access Log</p>
              <div className="alert-list">
                {accessLog.slice(0, 6).map(entry => (
                  <div key={entry.id} className="access-log-entry">
                    <div className="access-log-header">
                      <span className="access-badge">✓ Authorized</span>
                      <span className="access-log-time">{entry.time}</span>
                    </div>
                    <p className="access-log-name">{entry.personName || `Track ${entry.personId}`}</p>
                    <p className="access-log-zone">{entry.zoneTag}</p>
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="sidebar-section mt-auto">
            <p className="section-eyebrow">System Health</p>
            <div className="health-grid">
              <div className="health-stat">
                <span>Sources</span>
                <strong>{sources.length}</strong>
              </div>
              <div className="health-stat">
                <span>Active</span>
                <strong>{sources.filter(s => s.status === 'running').length}</strong>
              </div>
            </div>
          </div>
        </aside>
      </div>
    )
  }

  function renderHardware() {
    return (
      <div className="hardware-console">
        <header className="console-head">
          <h1>Source Infrastructure</h1>
          <p>Register and manage AI vision pipelines</p>
        </header>

        <div className="hardware-grid">
          <section className="registration-panel">
            <h3>Add New Source</h3>
            <div className="form-group">
              <input
                placeholder="ID (e.g. cam-front)"
                value={newSource.id}
                onChange={e => setNewSource({ ...newSource, id: e.target.value })}
              />
              <input
                placeholder="Label"
                value={newSource.name}
                onChange={e => setNewSource({ ...newSource, name: e.target.value })}
              />
              <select
                value={newSource.type}
                onChange={e => setNewSource({ ...newSource, type: e.target.value })}
              >
                <option value="webcam">Webcam</option>
                <option value="rtsp">RTSP Stream</option>
                <option value="file">Local Video</option>
              </select>
              <input
                placeholder="Path / Index"
                value={newSource.path}
                onChange={e => setNewSource({ ...newSource, path: e.target.value })}
              />
              <button className="btn-primary" onClick={handleAddSource}>Register</button>
            </div>

            <div className="upload-box">
              <label>
                <input type="file" onChange={handleFileChange} accept="video/*,.mov,.MOV,.mp4,.MP4,.avi,.mkv,.webm" hidden />
                <span className="btn-secondary">{uploadProgress || 'Upload & Sync File'}</span>
              </label>
            </div>
          </section>

          {configuringSource && (
            <section className="registration-panel">
              <div className="flex justify-between items-center mb-6">
                <h3>{editingZoneId ? `Edit Zone` : `New Zone`}: {configuringSource.name}</h3>
                <button className="btn-secondary text-[10px]" onClick={() => { setConfiguringSource(null); setEditingZoneId(null); setDrawPoints([]) }}>CANCEL</button>
              </div>

              <ZoneDrawer
                points={drawPoints}
                onClick={(p) => setDrawPoints([...drawPoints, p])}
                onClear={() => setDrawPoints([])}
                onSave={handleSaveZone}
                saveLabel={editingZoneId ? 'Update Zone' : 'Lock Zone'}
                streamUrl={getSourceSnapshotUrl(configuringSource.id)}
              />

              <div className="form-group mt-6">
                <div className="flex justify-between items-center bg-slate p-3 rounded-xl border border-border">
                  <span className="text-xs opacity-60">Intrusion Detection</span>
                  <input
                    type="checkbox"
                    checked={ruleConfig.intrusionEnabled}
                    onChange={e => setRuleConfig({...ruleConfig, intrusionEnabled: e.target.checked})}
                  />
                </div>
                <div className="flex flex-col gap-2 bg-slate p-3 rounded-xl border border-border">
                  <span className="text-xs opacity-60">Loiter Threshold: {ruleConfig.loiterSeconds}s</span>
                  <input
                    type="range" min="5" max="300" step="5"
                    value={ruleConfig.loiterSeconds}
                    onChange={e => setRuleConfig({...ruleConfig, loiterSeconds: parseInt(e.target.value)})}
                  />
                </div>
              </div>
            </section>
          )}

          <section className="inventory-panel">
            <h3>Active Inventory</h3>
            <div className="source-items">
              {sources.map(src => (
                <div key={src.id} className="source-item">
                  <div className="source-info">
                    <strong>{src.name}</strong>
                    <span>{src.type} · {src.path}</span>
                  </div>
                  <div className="source-actions">
                    <button
                      className={src.status === 'running' ? 'stop' : 'start'}
                      onClick={() => handleToggleSource(src)}
                    >
                      {src.status === 'running' ? 'STOP' : 'START'}
                    </button>
                    <button
                      className="btn-secondary px-3"
                      onClick={() => { setConfiguringSource(src); setEditingZoneId(null); setDrawPoints([]) }}
                    >
                      + ZONE
                    </button>
                    <button className="del" onClick={() => deleteSource(src.id).then(loadData).catch(err => setActionError(`Delete failed: ${err.message}`))}>
                      ×
                    </button>
                  </div>
                </div>
              ))}
            </div>

            {zones.length > 0 && (
              <div className="zone-management-panel">
                <div className="zone-mgmt-header">
                  <h3>Zones</h3>
                  <span className="text-[10px] opacity-40">{zones.length} configured</span>
                </div>
                {zones.map(z => {
                  const zoneRules = rules.filter(r => r.zone_id === z.id)
                  const loiterRule = zoneRules.find(r => r.event_type === 'loitering')
                  const intrusionRule = zoneRules.find(r => r.event_type === 'intrusion')
                  return (
                    <div key={z.id} className="zone-mgmt-row">
                      <div className="zone-mgmt-info">
                        <span className="zone-mgmt-name">{z.id.replace(/^z-[^-]+-\d+-/, 'zone-') || z.id}</span>
                        <div className="zone-mgmt-tags">
                          <span className="zone-tag-cam">{z.camera_id.slice(0, 16)}</span>
                          {loiterRule && <span className="zone-tag-rule">loiter {loiterRule.threshold_seconds}s</span>}
                          {intrusionRule?.enabled && <span className="zone-tag-rule intrusion">intrusion</span>}
                        </div>
                      </div>
                      <div className="zone-mgmt-actions">
                        <button className="btn-secondary" style={{ fontSize: 10, padding: '3px 10px' }} onClick={() => handleEditZone(z)}>Edit</button>
                        <button className="del" onClick={() => {
                          if (!window.confirm(`Delete zone ${z.id}?`)) return
                          deleteZone(z.id).then(loadData).catch(err => setActionError(`Delete zone failed: ${err.message}`))
                        }}>×</button>
                      </div>
                    </div>
                  )
                })}
              </div>
            )}
          </section>
        </div>
      </div>
    )
  }

  function renderLogs() {
    return (
      <div className="event-log-console">
        <header className="console-head">
          <h1>Event Log</h1>
          <p>Historical alert records with filtering and evidence review</p>
        </header>

        <div className="log-filters">
          <select
            value={logFilter.type}
            onChange={e => setLogFilter({ ...logFilter, type: e.target.value })}
          >
            <option value="all">All Types</option>
            <option value="critical">Zone Breach</option>
            <option value="threat">Loitering</option>
          </select>
          <select
            value={logFilter.camera}
            onChange={e => setLogFilter({ ...logFilter, camera: e.target.value })}
          >
            <option value="all">All Cameras</option>
            {uniqueCameras.map(c => (
              <option key={c} value={c}>{c}</option>
            ))}
          </select>
          <span className="log-count">{filteredAlerts.length} events</span>
          <button
            className="btn-secondary"
            style={{ marginLeft: 'auto', fontSize: 11, padding: '4px 12px' }}
            onClick={() => {
              if (!window.confirm('Clear all logs?')) return
              clearAlerts().then(loadData).catch(err => setActionError(`Clear failed: ${err.message}`))
            }}
          >Clear All</button>
        </div>

        <div className="log-table">
          {filteredAlerts.length === 0 ? (
            <div className="log-empty">No events recorded. Waiting for detections...</div>
          ) : (
            filteredAlerts.map(alert => {
              const incident = incidentsByAlertId[alert.alertId]
              return (
                <div key={alert.id} className={`log-row ${alert.status}`}>
                  <div className="log-snapshot">
                    {alert.snapshot_path ? (
                      <img src={getSnapshotUrl(alert.snapshot_path)} alt="Evidence" className="snap-thumb" />
                    ) : (
                      <div className="snap-placeholder">No Image</div>
                    )}
                  </div>
                  <div className="log-info">
                    <span className="log-type">{alert.type}</span>
                    <strong className="log-cam">{alert.cameraId}</strong>
                    <span className="log-zone">{alert.zoneTag}</span>
                    <span className="log-person">{alert.personId}</span>
                  </div>
                  <div className="log-time">{alert.time}</div>
                  <div className={`log-severity-badge ${alert.status}`}>{alert.status}</div>
                  <div className="log-incident">
                    {incident ? (
                      <>
                        <span className={`incident-pill ${incident.status}`}>
                          {incident.status.replace('_', ' ')}
                        </span>
                        <div className="incident-actions">
                          {Object.entries(INCIDENT_ACTIONS).map(([key, cfg]) => (
                            <button
                              key={key}
                              disabled={!isIncidentActionAvailable(incident.status, key)}
                              onClick={() => handleAction(alert.id, key)}
                              title={cfg.label}
                            >
                              {cfg.label.slice(0, 3).toUpperCase()}
                            </button>
                          ))}
                        </div>
                      </>
                    ) : (
                      <span className="incident-pill none">No incident</span>
                    )}
                  </div>
                  <button
                    className="del"
                    style={{ marginLeft: 8, alignSelf: 'center', flexShrink: 0 }}
                    title="Delete this log entry"
                    onClick={() => deleteAlert(alert.alertId).then(loadData).catch(err => setActionError(`Delete failed: ${err.message}`))}
                  >×</button>
                </div>
              )
            })
          )}
        </div>
      </div>
    )
  }

  return (
    <div className="sentinel-shell">
      <nav className="sentinel-nav">
        <div className="nav-logo" />
        <div className="nav-modes">
          {modes.map(m => (
            <button
              key={m.id}
              className={activeMode === m.id ? 'active' : ''}
              onClick={() => setActiveMode(m.id)}
            >
              <div className="mode-icon">{m.short}</div>
              <span>{m.label}</span>
            </button>
          ))}
        </div>
        <div className="nav-status">
          <div className={`status-orb ${loadError ? 'error' : 'ok'}`} />
        </div>
      </nav>

      <main className="sentinel-content">
        {activeMode === 'monitor' && renderMonitor()}
        {activeMode === 'logs' && renderLogs()}
        {activeMode === 'hardware' && renderHardware()}
        {activeMode === 'persons' && renderPersons()}
      </main>

      {actionError && (
        <div className="error-toast" onClick={() => setActionError(null)}>
          {actionError}
        </div>
      )}
    </div>
  )
}

export default App
