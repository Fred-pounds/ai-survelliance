import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  API_BASE_URL,
  createIncidentAction,
  fetchCameras,
  fetchEventById,
  fetchEvents,
  fetchHealthMetrics,
  fetchIncidents,
  fetchIncidentSummary,
  fetchRules,
  fetchZones,
  updateIncident,
} from './api'

const controls = [
  { id: 'status', label: 'System Status', short: 'SS' },
  { id: 'grid', label: 'Surveillance Grid', short: 'SG' },
  { id: 'zones', label: 'Zone Control', short: 'ZC' },
  { id: 'feed', label: 'Alert Feed', short: 'AF' },
  { id: 'insights', label: 'Intelligence Insights', short: 'II' },
  { id: 'settings', label: 'Settings', short: 'ST' },
]

const primarySimulationFrame = '/sim-feeds/warehouse-person-scene.svg'
const fallbackSimulationFrame = '/sim-feeds/warehouse-person-scene.svg'

function mapEventToUI(event) {
  const date = new Date(event.timestamp * 1000)
  const time = date.toLocaleTimeString('en-GB', { hour12: false })
  const isIntrusion = event.event_type === 'intrusion'
  const confPct = event.confidence != null ? Math.round(event.confidence * 100) : null

  return {
    id: `AL-${event.id}`,
    alertId: event.id,
    type: isIntrusion ? 'Zone Breach' : 'Loitering',
    location: `${event.camera_id} / ${event.zone_id}`,
    time,
    personId: `Person #${event.track_id}`,
    cameraId: event.camera_id,
    confidence: confPct ?? '--',
    explanation: isIntrusion
      ? `Track ${event.track_id} entered restricted zone ${event.zone_id} at ${time}.`
      : `Track ${event.track_id} exceeded dwell threshold in ${event.zone_id}.`,
    status: isIntrusion ? 'critical' : 'threat',
    behaviorLabel: isIntrusion ? 'Zone Breach' : 'Loitering',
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
  const [loadingData, setLoadingData] = useState(true)
  const [loadError, setLoadError] = useState(null)
  const [actionError, setActionError] = useState(null)

  // --- UI state ---
  const [activeControl, setActiveControl] = useState('feed')
  const [selectedAlertId, setSelectedAlertId] = useState(null)
  const [activeMarkerId, setActiveMarkerId] = useState(null)
  const [streamFrame, setStreamFrame] = useState(primarySimulationFrame)
  const [faceBlurEnabled, setFaceBlurEnabled] = useState(true)
  const [soundEnabled, setSoundEnabled] = useState(true)
  const [autoCycleEnabled, setAutoCycleEnabled] = useState(true)

  // --- Derived UI data ---
  const uiAlerts = useMemo(() => events.map(mapEventToUI), [events])

  const timelineMarkers = useMemo(
    () =>
      uiAlerts.slice(0, 5).map((a, i) => ({
        id: `M-${String(i + 1).padStart(2, '0')}`,
        alertId: a.id,
        time: a.time.slice(0, 5),
        label: a.type,
        tone: a.status,
      })),
    [uiAlerts],
  )

  const intelligenceInsights = useMemo(() => {
    if (events.length === 0) return ['Waiting for event data from pipeline...']
    const now = Date.now() / 1000
    const recent = events.filter((e) => e.timestamp >= now - 600)
    const loiteringCount = recent.filter((e) => e.event_type === 'loitering').length
    const intrusionCount = recent.filter((e) => e.event_type === 'intrusion').length
    const zoneCounts = {}
    events.forEach((e) => {
      zoneCounts[e.zone_id] = (zoneCounts[e.zone_id] || 0) + 1
    })
    const topZone = Object.entries(zoneCounts).sort((a, b) => b[1] - a[1])[0]
    const trackCounts = {}
    events.forEach((e) => {
      trackCounts[e.track_id] = (trackCounts[e.track_id] || 0) + 1
    })
    const topTrack = Object.entries(trackCounts).sort((a, b) => b[1] - a[1])[0]
    const insights = []
    if (loiteringCount > 0)
      insights.push(`${loiteringCount} loitering event(s) in the last 10 minutes.`)
    if (intrusionCount > 0)
      insights.push(`${intrusionCount} zone breach event(s) in the last 10 minutes.`)
    if (topZone)
      insights.push(`${topZone[0]} has the highest activity with ${topZone[1]} total event(s).`)
    if (topTrack && topTrack[1] > 1)
      insights.push(`Track #${topTrack[0]} appeared ${topTrack[1]} times across events.`)
    if (insights.length === 0)
      insights.push('No significant patterns detected in the current observation window.')
    return insights
  }, [events])

  const selectedAlert = useMemo(
    () => uiAlerts.find((a) => a.id === selectedAlertId) || uiAlerts[0] || null,
    [uiAlerts, selectedAlertId],
  )

  const selectedIncident = useMemo(
    () => (selectedAlert ? incidentsByAlertId[selectedAlert.alertId] || null : null),
    [selectedAlert, incidentsByAlertId],
  )

  const threatCount = useMemo(
    () => uiAlerts.filter((a) => a.status === 'threat' || a.status === 'critical').length,
    [uiAlerts],
  )

  const openIncidentCount = useMemo(
    () => incidents.filter((i) => i.status === 'open').length,
    [incidents],
  )

  // --- Load all data ---
  const loadData = useCallback(async () => {
    try {
      const [eventsRes, incidentsRes, metricsRes, camerasRes, zonesRes, rulesRes] =
        await Promise.allSettled([
          fetchEvents({ limit: 50, sort_dir: 'desc' }),
          fetchIncidents(),
          fetchHealthMetrics(),
          fetchCameras(),
          fetchZones(),
          fetchRules(),
        ])

      if (eventsRes.status === 'fulfilled') setEvents(eventsRes.value.events)
      if (incidentsRes.status === 'fulfilled') setIncidents(incidentsRes.value)
      if (metricsRes.status === 'fulfilled') setHealthMetrics(metricsRes.value)
      if (camerasRes.status === 'fulfilled') setCameras(camerasRes.value)
      if (zonesRes.status === 'fulfilled') setZones(zonesRes.value)
      if (rulesRes.status === 'fulfilled') setRules(rulesRes.value)

      // Build alertId → incident map from open incidents
      if (incidentsRes.status === 'fulfilled') {
        const openIncidents = incidentsRes.value.filter((i) =>
          ['open', 'acknowledged', 'in_progress'].includes(i.status),
        )
        const summaries = await Promise.allSettled(
          openIncidents.slice(0, 20).map((i) => fetchIncidentSummary(i.id)),
        )
        const map = {}
        summaries.forEach((s) => {
          if (s.status === 'fulfilled' && s.value) {
            s.value.alerts.forEach((alert) => {
              map[alert.id] = s.value.incident
            })
          }
        })
        setIncidentsByAlertId(map)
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
            const newEvent = await fetchEventById(msg.payload.alert_id)
            setEvents((prev) => {
              if (prev.some((ev) => ev.id === newEvent.id)) return prev
              return [newEvent, ...prev].slice(0, 50)
            })
            fetchHealthMetrics().then(setHealthMetrics).catch(() => {})
            fetchIncidents().then(setIncidents).catch(() => {})
          }
          if (msg.type === 'incident.created' || msg.type === 'incident.updated') {
            fetchIncidents().then(setIncidents).catch(() => {})
          }
          if (msg.type === 'zone.updated' || msg.type === 'rule.updated') {
            fetchZones().then(setZones).catch(() => {})
            fetchRules().then(setRules).catch(() => {})
          }
        } catch (_) {
          // ignore parse errors
        }
      })

      es.onerror = () => {
        es.close()
        setTimeout(connect, 5000)
      }
    }

    connect()
    return () => {
      if (sseRef.current) sseRef.current.close()
    }
  }, [])

  // --- Auto-cycle through alerts ---
  useEffect(() => {
    if (!autoCycleEnabled || uiAlerts.length === 0) return undefined
    const id = window.setInterval(() => {
      setSelectedAlertId((cur) => {
        const idx = uiAlerts.findIndex((a) => a.id === cur)
        const next = idx === uiAlerts.length - 1 ? 0 : idx + 1
        return uiAlerts[next]?.id ?? uiAlerts[0]?.id ?? null
      })
    }, 9000)
    return () => window.clearInterval(id)
  }, [autoCycleEnabled, uiAlerts])

  // Sync timeline marker when selected alert changes
  useEffect(() => {
    const linked = timelineMarkers.find((m) => m.alertId === selectedAlertId)
    if (linked) setActiveMarkerId(linked.id)
  }, [selectedAlertId, timelineMarkers])

  // Auto-select first alert on initial load
  useEffect(() => {
    if (selectedAlertId === null && uiAlerts.length > 0) {
      setSelectedAlertId(uiAlerts[0].id)
    }
  }, [uiAlerts, selectedAlertId])

  // Sync stream frame on camera change
  useEffect(() => {
    setStreamFrame(primarySimulationFrame)
  }, [selectedAlert?.cameraId])

  // --- Action handlers ---
  async function handleResolveAlert(alertId) {
    const incident = incidentsByAlertId[alertId]
    if (!incident) return
    setActionError(null)
    try {
      await updateIncident(incident.id, { status: 'resolved' })
      await createIncidentAction(incident.id, {
        action: 'resolve',
        actor: 'operator',
        note: 'Resolved via Watchtower dashboard.',
      })
      loadData()
    } catch (err) {
      setActionError(`Resolve failed: ${err.message}`)
    }
  }

  async function handleEscalateAlert(alertId) {
    const incident = incidentsByAlertId[alertId]
    if (!incident) return
    setActionError(null)
    try {
      await updateIncident(incident.id, { priority: 'critical' })
      await createIncidentAction(incident.id, {
        action: 'escalate',
        actor: 'operator',
        note: 'Escalated to critical via Watchtower dashboard.',
      })
      loadData()
    } catch (err) {
      setActionError(`Escalate failed: ${err.message}`)
    }
  }

  async function handleAcknowledgeAlert(alertId) {
    const incident = incidentsByAlertId[alertId]
    if (!incident) return
    if (!['open'].includes(incident.status)) return
    setActionError(null)
    try {
      await updateIncident(incident.id, { status: 'acknowledged' })
      await createIncidentAction(incident.id, {
        action: 'acknowledge',
        actor: 'operator',
        note: 'Acknowledged via Watchtower dashboard.',
      })
      loadData()
    } catch (err) {
      setActionError(`Acknowledge failed: ${err.message}`)
    }
  }

  // --- Tab pages ---
  const tabPages = {
    status: {
      title: 'System Status Console',
      subtitle: 'Core health telemetry and service readiness across watchtower infrastructure.',
      cards: healthMetrics
        ? [
            {
              label: 'Backend Status',
              value: healthMetrics.db_connected ? 'Operational' : 'DB Offline',
              note: `Uptime ${Math.floor((healthMetrics.uptime_seconds || 0) / 60)}m ${(healthMetrics.uptime_seconds || 0) % 60}s`,
              tone: healthMetrics.db_connected ? 'ok' : 'critical',
            },
            {
              label: 'Alerts Total',
              value: String(healthMetrics.alerts_total),
              note: healthMetrics.latest_alert_timestamp
                ? `Last: ${new Date(healthMetrics.latest_alert_timestamp * 1000).toLocaleTimeString()}`
                : 'No alerts yet',
              tone: 'normal',
            },
            {
              label: 'Open Incidents',
              value: String(healthMetrics.incidents_open),
              note: `${healthMetrics.incidents_total} total incident(s)`,
              tone: healthMetrics.incidents_open > 0 ? 'warning' : 'ok',
            },
            {
              label: 'Active Zones',
              value: `${healthMetrics.zones_enabled} zone(s)`,
              note: `${healthMetrics.rules_enabled} rule(s) configured`,
              tone: 'normal',
            },
          ]
        : [{ label: 'Loading...', value: '—', note: 'Fetching metrics', tone: 'normal' }],
    },
    grid: {
      title: 'Surveillance Grid',
      subtitle: 'Camera inventory and operator assignment grid for live sector coverage.',
      cards:
        cameras.length > 0
          ? cameras.map((cam) => ({
              label: cam.camera_id,
              value: cam.camera_id,
              note: `${uiAlerts.filter((a) => a.cameraId === cam.camera_id).length} recent event(s)`,
              tone: 'normal',
            }))
          : [
              {
                label: 'No cameras',
                value: 'No data',
                note: 'Start the pipeline to register cameras',
                tone: 'warning',
              },
            ],
    },
    zones: {
      title: 'Zone Control',
      subtitle: 'Protected zone map and policy thresholds for rule-based detections.',
      cards:
        zones.length > 0
          ? zones.map((zone) => {
              const loiterRule = rules.find(
                (r) => r.zone_id === zone.id && r.event_type === 'loitering',
              )
              const intrusionRule = rules.find(
                (r) => r.zone_id === zone.id && r.event_type === 'intrusion',
              )
              const noteLines = []
              if (loiterRule) noteLines.push(`Loiter: ${loiterRule.threshold_seconds}s`)
              if (intrusionRule) noteLines.push(`Intrusion: ${intrusionRule.enabled ? 'on' : 'off'}`)
              if (noteLines.length === 0)
                noteLines.push(zone.enabled ? 'Active — no rules set' : 'Disabled')
              return {
                label: zone.id,
                value: `Camera: ${zone.camera_id}`,
                note: noteLines.join(' · '),
                tone: zone.enabled ? 'normal' : 'warning',
              }
            })
          : [
              {
                label: 'No zones',
                value: 'No data',
                note: 'No zones configured yet',
                tone: 'warning',
              },
            ],
    },
    insights: {
      title: 'Intelligence Insights',
      subtitle: 'Behavioral trends generated by watchtower intelligence models.',
      cards: intelligenceInsights.map((entry, index) => ({
        label: `Insight ${index + 1}`,
        value: entry,
        note: 'Generated from current event stream',
        tone: 'normal',
      })),
    },
    settings: {
      title: 'Watchtower Settings',
      subtitle: 'Operator controls for privacy, escalation, and response behavior.',
      cards: [
        {
          label: 'Face Blur',
          value: faceBlurEnabled ? 'Enabled' : 'Disabled',
          note: 'Privacy masking for displayed stream',
          tone: faceBlurEnabled ? 'ok' : 'warning',
        },
        {
          label: 'Audio Cue',
          value: soundEnabled ? 'Armed' : 'Muted',
          note: 'Alert sound notification policy',
          tone: soundEnabled ? 'normal' : 'warning',
        },
        {
          label: 'Auto Focus',
          value: autoCycleEnabled ? 'Enabled' : 'Manual',
          note: 'Camera switches on incoming alerts',
          tone: autoCycleEnabled ? 'ok' : 'normal',
        },
        {
          label: 'Access Control',
          value: 'Role Level 3',
          note: 'Audit logs running in live mode',
          tone: 'normal',
        },
      ],
    },
  }

  const activePage = tabPages[activeControl]
  const activeCameraProfile = {
    primaryBox: { left: '44.3%', top: '27%', width: '12%', height: '50%' },
  }

  return (
    <div className="watchtower-shell">
      <aside className="tower-panel">
        <div className="brand-block">
          <div className="brand-mark" aria-hidden="true" />
          <div>
            <p className="eyebrow">Command Center</p>
            <h1>Watchtower Operators</h1>
          </div>
        </div>

        <section className={`status-block ${loadError ? 'tone-critical' : 'tone-ok'}`}>
          <header>
            <p className="eyebrow">System Status</p>
            <strong>{loadError ? 'Error' : loadingData ? 'Connecting...' : 'Operational'}</strong>
          </header>
          <p>
            {loadError
              ? loadError
              : loadingData
                ? 'Connecting to backend...'
                : `${cameras.length > 0 ? `${cameras.length} camera(s) linked` : 'Pipeline offline'}, ${zones.length} zones, ${openIncidentCount} open incident(s).`}
          </p>
          {!loadingData && !loadError && (
            <div className="status-grid">
              <div>
                <span>Active Events</span>
                <strong>{String(uiAlerts.length).padStart(2, '0')}</strong>
              </div>
              <div>
                <span>Open Incidents</span>
                <strong>{String(openIncidentCount).padStart(2, '0')}</strong>
              </div>
            </div>
          )}
        </section>

        <section className="control-block">
          <p className="eyebrow">Control Panel</p>
          <nav aria-label="Control Panel" className="control-nav">
            {controls.map((item) => (
              <button
                key={item.id}
                type="button"
                className={item.id === activeControl ? 'control-link active' : 'control-link'}
                onClick={() => setActiveControl(item.id)}
              >
                <span className="control-pill">{item.short}</span>
                <span>{item.label}</span>
              </button>
            ))}
          </nav>
        </section>

        <section className="trust-block">
          <p className="eyebrow">Trust and Control Layer</p>
          <div className="switch-list">
            <label className="switch-row">
              <span>Face Blur</span>
              <button
                type="button"
                className={faceBlurEnabled ? 'toggle active' : 'toggle'}
                onClick={() => setFaceBlurEnabled((v) => !v)}
              >
                {faceBlurEnabled ? 'Enabled' : 'Disabled'}
              </button>
            </label>
            <div className="switch-row static">
              <span>Role Access</span>
              <strong>Level 3</strong>
            </div>
            <div className="switch-row static">
              <span>Access Logs</span>
              <strong className="live-indicator">Live</strong>
            </div>
            <label className="switch-row">
              <span>Audio Cue</span>
              <button
                type="button"
                className={soundEnabled ? 'toggle active' : 'toggle'}
                onClick={() => setSoundEnabled((v) => !v)}
              >
                {soundEnabled ? 'Armed' : 'Muted'}
              </button>
            </label>
            <label className="switch-row">
              <span>Auto Focus</span>
              <button
                type="button"
                className={autoCycleEnabled ? 'toggle active' : 'toggle'}
                onClick={() => setAutoCycleEnabled((v) => !v)}
              >
                {autoCycleEnabled ? 'Enabled' : 'Manual'}
              </button>
            </label>
          </div>
        </section>
      </aside>

      {activeControl === 'feed' ? (
        <main className="command-grid">
          <section className="panel surveillance-view">
            <header className="panel-head">
              <div>
                <p className="eyebrow">Surveillance View</p>
                <h2>
                  {selectedAlert
                    ? `${selectedAlert.cameraId} auto-focused on ${selectedAlert.type.toLowerCase()} incident`
                    : 'No active alerts — pipeline may be offline'}
                </h2>
              </div>
              <div className="head-tags">
                <span className="tag neutral">Zone overlays active</span>
                {selectedAlert && (
                  <span className={`tag ${selectedAlert.status}`}>{selectedAlert.type}</span>
                )}
              </div>
            </header>

            <div className="video-shell">
              <div className={`video-canvas ${selectedAlert?.status ?? ''}`}>
                <img
                  key={selectedAlert?.cameraId}
                  src={streamFrame}
                  alt={`Simulated live stream from ${selectedAlert?.cameraId ?? 'unknown'}`}
                  className={faceBlurEnabled ? 'stream-frame obscured' : 'stream-frame'}
                  onError={() => setStreamFrame(fallbackSimulationFrame)}
                />
                <div className="video-dim" />
                <div className="scan-grid" />
                <div className="stream-meta">
                  <span>{selectedAlert?.cameraId ?? 'N/A'} | LIVE SIM</span>
                  <span>{selectedAlert?.time ?? '--:--:--'}</span>
                </div>
                <div className="zone zone-a">Zone A</div>
                <div className="zone zone-b restricted">Zone B - Restricted</div>
                {selectedAlert && (
                  <div
                    className={faceBlurEnabled ? 'track-box active blur' : 'track-box active'}
                    style={activeCameraProfile.primaryBox}
                  >
                    <span>{selectedAlert.personId}</span>
                  </div>
                )}
                {selectedAlert && (
                  <div className={`incident-banner ${selectedAlert.status}`}>
                    <strong>{selectedAlert.behaviorLabel}</strong>
                    <span>{selectedAlert.location}</span>
                  </div>
                )}
              </div>

              <aside className="intelligence-panel">
                <p className="eyebrow">Watchtower Intelligence</p>
                {intelligenceInsights.map((item) => (
                  <div key={item} className="insight-row">
                    <span className="dot" />
                    <p>{item}</p>
                  </div>
                ))}
              </aside>
            </div>
          </section>

          <aside className="panel alert-feed">
            <header className="panel-head">
              <div>
                <p className="eyebrow">Alert Feed</p>
                <h2>Live intelligence stream</h2>
              </div>
              <span className="tag threat">
                {threatCount} threat{threatCount !== 1 ? 's' : ''}
              </span>
            </header>

            {actionError && (
              <p
                style={{
                  padding: '8px 16px',
                  color: 'var(--red)',
                  fontSize: '12px',
                  borderBottom: '1px solid rgba(255,98,119,0.2)',
                }}
              >
                {actionError}
              </p>
            )}

            <div className="feed-list">
              {loadingData ? (
                <p style={{ padding: '16px', color: 'var(--muted)' }}>Loading events…</p>
              ) : uiAlerts.length === 0 ? (
                <p style={{ padding: '16px', color: 'var(--muted)', lineHeight: 1.5 }}>
                  No events yet. Start the mock pipeline:
                  <br />
                  <code style={{ fontSize: '11px' }}>
                    cd vision/src && python mock_pipeline.py
                  </code>
                </p>
              ) : (
                uiAlerts.map((alert) => {
                  const linkedIncident = incidentsByAlertId[alert.alertId]
                  const canResolve =
                    linkedIncident &&
                    ['open', 'acknowledged', 'in_progress'].includes(linkedIncident.status)
                  const canEscalate =
                    linkedIncident && linkedIncident.priority !== 'critical'

                  return (
                    <article
                      key={alert.id}
                      className={alert.id === selectedAlertId ? 'alert-card active' : 'alert-card'}
                    >
                      <button
                        type="button"
                        className="alert-main"
                        onClick={() => {
                          setSelectedAlertId(alert.id)
                          setAutoCycleEnabled(false)
                        }}
                      >
                        <div className="alert-headline">
                          <span className={`tag ${alert.status}`}>{alert.type}</span>
                          <span>{alert.time}</span>
                        </div>
                        <strong>{alert.location}</strong>
                        <div className="alert-meta">
                          <span>{alert.personId}</span>
                          {alert.confidence !== '--' && (
                            <span>{alert.confidence}% confidence</span>
                          )}
                        </div>
                        <p>{alert.explanation}</p>
                      </button>
                      <div className="alert-actions">
                        <button
                          type="button"
                          onClick={() => {
                            setSelectedAlertId(alert.id)
                            setAutoCycleEnabled(false)
                          }}
                        >
                          View Event
                        </button>
                        <button
                          type="button"
                          disabled={!alert.snapshot_path}
                          style={{ opacity: alert.snapshot_path ? 1 : 0.4 }}
                          onClick={() => {
                            if (alert.snapshot_path) {
                              window.open(`${API_BASE_URL}/snapshots/${alert.snapshot_path}`, '_blank')
                            }
                          }}
                        >
                          Snapshot
                        </button>
                        <button
                          type="button"
                          disabled={!canResolve}
                          style={{ opacity: canResolve ? 1 : 0.4 }}
                          onClick={() => handleResolveAlert(alert.alertId)}
                        >
                          Resolve
                        </button>
                        <button
                          type="button"
                          className="danger"
                          disabled={!canEscalate}
                          style={{ opacity: canEscalate ? 1 : 0.4 }}
                          onClick={() => handleEscalateAlert(alert.alertId)}
                        >
                          Escalate
                        </button>
                      </div>
                    </article>
                  )
                })
              )}
            </div>
          </aside>

          <section className="panel timeline-panel">
            <header className="panel-head">
              <div>
                <p className="eyebrow">Event Timeline</p>
                <h2>Click marker to jump to event</h2>
              </div>
              <div className="timeline-controls">
                <button type="button">Rewind</button>
                <button type="button" className="primary">
                  Play
                </button>
                <button type="button">Next Marker</button>
              </div>
            </header>

            <div className="timeline-track">
              <div className="timeline-line" />
              {timelineMarkers.length === 0 ? (
                <p style={{ color: 'var(--muted)', fontSize: '12px', padding: '0 16px' }}>
                  No events to display
                </p>
              ) : (
                timelineMarkers.map((marker) => (
                  <button
                    key={marker.id}
                    type="button"
                    className={
                      activeMarkerId === marker.id
                        ? `timeline-dot ${marker.tone} active`
                        : `timeline-dot ${marker.tone}`
                    }
                    onClick={() => {
                      setActiveMarkerId(marker.id)
                      setSelectedAlertId(marker.alertId)
                      setAutoCycleEnabled(false)
                    }}
                  >
                    <span>{marker.time}</span>
                    <strong>{marker.label}</strong>
                  </button>
                ))
              )}
            </div>
          </section>

          <aside className="panel details-panel">
            <header className="panel-head">
              <div>
                <p className="eyebrow">Incident Details</p>
                <h2>{selectedAlert?.id ?? '—'}</h2>
              </div>
              {selectedAlert && (
                <span className={`tag ${selectedAlert.status}`}>{selectedAlert.zoneTag}</span>
              )}
            </header>

            {selectedAlert ? (
              <>
                <div className="details-grid">
                  <div className="detail-item">
                    <span>Location</span>
                    <strong>{selectedAlert.location}</strong>
                  </div>
                  <div className="detail-item">
                    <span>Tracking ID</span>
                    <strong>{selectedAlert.personId}</strong>
                  </div>
                  <div className="detail-item">
                    <span>Confidence</span>
                    <strong>
                      {selectedAlert.confidence !== '--'
                        ? `${selectedAlert.confidence}%`
                        : 'N/A'}
                    </strong>
                  </div>
                  <div className="detail-item">
                    <span>Behavior</span>
                    <strong>{selectedAlert.type}</strong>
                  </div>
                  {selectedIncident && (
                    <>
                      <div className="detail-item">
                        <span>Incident ID</span>
                        <strong>INC-{selectedIncident.id}</strong>
                      </div>
                      <div className="detail-item">
                        <span>Status</span>
                        <strong style={{ textTransform: 'capitalize' }}>
                          {selectedIncident.status.replace('_', ' ')}
                        </strong>
                      </div>
                      <div className="detail-item">
                        <span>Priority</span>
                        <strong style={{ textTransform: 'capitalize' }}>
                          {selectedIncident.priority}
                        </strong>
                      </div>
                      <div className="detail-item">
                        <span>Linked Events</span>
                        <strong>{selectedIncident.linked_event_count}</strong>
                      </div>
                    </>
                  )}
                </div>

                <div className="explain-card">
                  <p className="eyebrow">Explanation</p>
                  <p>{selectedAlert.explanation}</p>
                </div>

                {selectedIncident && (
                  <div
                    style={{
                      marginTop: '12px',
                      display: 'flex',
                      gap: '8px',
                      flexWrap: 'wrap',
                    }}
                  >
                    {selectedIncident.status === 'open' && (
                      <button
                        type="button"
                        style={{
                          fontSize: '12px',
                          padding: '6px 12px',
                          background: 'rgba(95,175,255,0.15)',
                          border: '1px solid rgba(95,175,255,0.3)',
                          borderRadius: '6px',
                          color: 'var(--blue)',
                          cursor: 'pointer',
                        }}
                        onClick={() => handleAcknowledgeAlert(selectedAlert.alertId)}
                      >
                        Acknowledge
                      </button>
                    )}
                    {['open', 'acknowledged', 'in_progress'].includes(
                      selectedIncident.status,
                    ) && (
                      <button
                        type="button"
                        style={{
                          fontSize: '12px',
                          padding: '6px 12px',
                          background: 'rgba(98,214,168,0.15)',
                          border: '1px solid rgba(98,214,168,0.3)',
                          borderRadius: '6px',
                          color: 'var(--green)',
                          cursor: 'pointer',
                        }}
                        onClick={() => handleResolveAlert(selectedAlert.alertId)}
                      >
                        Mark Resolved
                      </button>
                    )}
                  </div>
                )}
              </>
            ) : (
              <p style={{ padding: '16px', color: 'var(--muted)' }}>No event selected.</p>
            )}
          </aside>
        </main>
      ) : (
        <main className="tab-page">
          <section className="panel page-hero">
            <p className="eyebrow">
              {controls.find((item) => item.id === activeControl)?.label}
            </p>
            <h2>{activePage.title}</h2>
            <p>{activePage.subtitle}</p>
          </section>

          <section className="page-grid">
            {activePage.cards.map((card) => (
              <article
                key={`${activeControl}-${card.label}`}
                className={`panel page-card ${card.tone}`}
              >
                <p className="eyebrow">{card.label}</p>
                <h3>{card.value}</h3>
                <p>{card.note}</p>
              </article>
            ))}
          </section>
        </main>
      )}
    </div>
  )
}

export default App
