from typing import Literal

from pydantic import BaseModel, Field


EventType = Literal["loitering", "intrusion", "authorized_access"]
SourceType = Literal["webcam", "rtsp", "file"]
SourceStatus = Literal["stopped", "running", "error"]
IncidentStatus = Literal["open", "acknowledged", "in_progress", "resolved", "dismissed"]
IncidentPriority = Literal["low", "medium", "high", "critical"]
IncidentActionType = Literal["acknowledge", "assign", "escalate", "resolve", "dismiss", "note"]


class AlertIn(BaseModel):
    timestamp: float
    camera_id: str
    track_id: int
    zone_id: str
    event_type: EventType
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    snapshot_path: str | None = None
    person_name: str | None = None


class AlertOut(AlertIn):
    id: int


class IncidentOut(BaseModel):
    id: int
    status: IncidentStatus
    priority: IncidentPriority
    assignee: str | None = None
    opened_at: str
    updated_at: str
    resolved_at: str | None = None
    linked_event_count: int = 0


class IncidentListOut(BaseModel):
    incidents: list[IncidentOut]


class IncidentCreateIn(BaseModel):
    priority: IncidentPriority = "medium"
    assignee: str | None = None
    status: IncidentStatus = "open"


class IncidentUpdateIn(BaseModel):
    status: IncidentStatus | None = None
    priority: IncidentPriority | None = None
    assignee: str | None = None


class IncidentActionIn(BaseModel):
    action: IncidentActionType
    actor: str = Field(min_length=1, max_length=128)
    note: str | None = Field(default=None, max_length=1000)


class IncidentActionOut(BaseModel):
    id: int
    incident_id: int
    action: IncidentActionType
    actor: str
    note: str | None = None
    created_at: str


class IncidentActionListOut(BaseModel):
    actions: list[IncidentActionOut]


class AuditLogListOut(BaseModel):
    logs: list[IncidentActionOut]
    total: int
    limit: int
    offset: int


class IncidentEventLinkIn(BaseModel):
    alert_id: int


class IncidentAlertListOut(BaseModel):
    alerts: list[AlertOut]


class CameraOut(BaseModel):
    camera_id: str


class CameraListOut(BaseModel):
    cameras: list[CameraOut]


class ZoneIn(BaseModel):
    camera_id: str = Field(min_length=1, max_length=128)
    polygon: str = Field(min_length=3, max_length=4000)
    enabled: bool = True


class ZoneOut(ZoneIn):
    id: str
    updated_at: str


class ZoneListOut(BaseModel):
    zones: list[ZoneOut]


class RuleIn(BaseModel):
    threshold_seconds: float = Field(ge=0.0, le=86400.0)
    cooldown_seconds: float = Field(ge=0.0, le=86400.0)
    active_schedule: str | None = Field(default=None, max_length=256)
    enabled: bool = True


class RuleOut(RuleIn):
    zone_id: str
    event_type: EventType
    updated_at: str


class RuleListOut(BaseModel):
    rules: list[RuleOut]


class HealthOut(BaseModel):
    status: str


class HealthMetricsOut(BaseModel):
    status: str
    db_connected: bool
    alerts_total: int
    incidents_open: int
    incidents_total: int
    actions_total: int
    zones_enabled: int
    rules_enabled: int
    latest_alert_timestamp: float | None = None
    uptime_seconds: int


class AlertListOut(BaseModel):
    alerts: list[AlertOut]


class EventListOut(BaseModel):
    events: list[AlertOut]
    total: int
    limit: int
    offset: int
    sort_by: str
    sort_dir: str


class ClearAlertsOut(BaseModel):
    cleared: int


class AlertIncidentMapOut(BaseModel):
    map: dict[int, IncidentOut]


class IncidentSummaryOut(BaseModel):
    incident: IncidentOut
    alerts: list[AlertOut]
    actions: list[IncidentActionOut]


class ApiErrorDetail(BaseModel):
    code: str
    message: str
    details: list[dict] | None = None


class ApiErrorOut(BaseModel):
    error: ApiErrorDetail


class SourceIn(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=128)
    type: SourceType
    path: str = Field(min_length=1, max_length=512)


class SourceOut(SourceIn):
    status: SourceStatus
    pid: int | None = None
    created_at: str
    updated_at: str


class SourceListOut(BaseModel):
    sources: list[SourceOut]


class PersonOut(BaseModel):
    id: int
    name: str
    image_path: str | None = None
    embedding: list[float]
    authorized_zones: list[str] = []
    created_at: str


class PersonListOut(BaseModel):
    persons: list[PersonOut]
