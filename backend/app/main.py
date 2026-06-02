import os
import time
from typing import Literal

from fastapi import FastAPI
from fastapi import HTTPException
from fastapi import Query
from fastapi import Request
from fastapi import status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.responses import StreamingResponse
import psycopg

from . import db
from . import realtime
from .schemas import (
    AlertIn,
    AlertListOut,
    AlertOut,
    AuditLogListOut,
    ApiErrorOut,
    CameraListOut,
    ClearAlertsOut,
    EventType,
    EventListOut,
    HealthMetricsOut,
    HealthOut,
    IncidentActionIn,
    IncidentActionType,
    IncidentActionListOut,
    IncidentActionOut,
    IncidentAlertListOut,
    IncidentCreateIn,
    IncidentEventLinkIn,
    IncidentListOut,
    IncidentOut,
    IncidentSummaryOut,
    IncidentUpdateIn,
    RuleIn,
    RuleListOut,
    RuleOut,
    ZoneIn,
    ZoneListOut,
    ZoneOut,
)

APP_STARTED_AT = time.time()
ALLOWED_INCIDENT_TRANSITIONS: dict[str, set[str]] = {
    "open": {"acknowledged", "in_progress", "resolved", "dismissed"},
    "acknowledged": {"in_progress", "resolved", "dismissed"},
    "in_progress": {"resolved", "dismissed"},
    "resolved": set(),
    "dismissed": set(),
}

app = FastAPI(title="AI Surveillance Backend", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def on_startup() -> None:
    if os.getenv("BACKEND_SKIP_DB_STARTUP") == "1":
        return
    db.init_db()


@app.exception_handler(HTTPException)
async def http_exception_handler(_: Request, exc: HTTPException) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {
                "code": f"http_{exc.status_code}",
                "message": str(exc.detail),
            }
        },
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    _: Request, exc: RequestValidationError
) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "code": "validation_error",
                "message": "request validation failed",
                "details": exc.errors(),
            }
        },
    )



@app.get("/health", response_model=HealthOut)
def health() -> HealthOut:
    return HealthOut(status="ok")


@app.get(
    "/health/metrics",
    response_model=HealthMetricsOut,
    responses={503: {"model": ApiErrorOut}},
)
def health_metrics() -> HealthMetricsOut:
    try:
        metrics = db.get_health_metrics()
        return HealthMetricsOut(
            status="ok",
            db_connected=True,
            alerts_total=int(metrics["alerts_total"]),
            incidents_open=int(metrics["incidents_open"]),
            incidents_total=int(metrics["incidents_total"]),
            actions_total=int(metrics["actions_total"]),
            zones_enabled=int(metrics["zones_enabled"]),
            rules_enabled=int(metrics["rules_enabled"]),
            latest_alert_timestamp=(
                float(metrics["latest_alert_timestamp"])
                if metrics["latest_alert_timestamp"] is not None
                else None
            ),
            uptime_seconds=max(0, int(time.time() - APP_STARTED_AT)),
        )
    except psycopg.Error as exc:
        raise HTTPException(status_code=503, detail="database unavailable") from exc


@app.get("/stream")
async def stream(request: Request, since: int = Query(default=0, ge=0)) -> StreamingResponse:
    return StreamingResponse(
        realtime.stream_events(request=request, since=since),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
    )


@app.get(
    "/alerts",
    response_model=AlertListOut,
    responses={503: {"model": ApiErrorOut}},
)
def list_alerts() -> AlertListOut:
    try:
        return AlertListOut(alerts=db.list_alerts())
    except psycopg.Error as exc:
        raise HTTPException(status_code=503, detail="database unavailable") from exc


@app.post("/alerts", response_model=AlertOut, responses={503: {"model": ApiErrorOut}})
def create_alert(alert: AlertIn) -> AlertOut:
    try:
        created = db.create_alert(alert)
        realtime.bus.publish(
            "alert.created",
            {"alert_id": created.id, "event_type": created.event_type},
        )
        return created
    except psycopg.Error as exc:
        raise HTTPException(status_code=503, detail="database unavailable") from exc


@app.delete(
    "/alerts",
    response_model=ClearAlertsOut,
    responses={503: {"model": ApiErrorOut}},
)
def clear_alerts() -> ClearAlertsOut:
    try:
        cleared = db.clear_alerts()
        realtime.bus.publish("alerts.cleared", {"count": cleared})
        return ClearAlertsOut(cleared=cleared)
    except psycopg.Error as exc:
        raise HTTPException(status_code=503, detail="database unavailable") from exc


@app.get(
    "/events",
    response_model=EventListOut,
    responses={503: {"model": ApiErrorOut}},
)
def list_events(
    camera_id: str | None = Query(default=None),
    zone_id: str | None = Query(default=None),
    event_type: EventType | None = Query(default=None),
    incident_id: int | None = Query(default=None, ge=1),
    from_ts: float | None = Query(default=None),
    to_ts: float | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    sort_by: Literal["timestamp", "id"] = Query(default="timestamp"),
    sort_dir: Literal["asc", "desc"] = Query(default="desc"),
) -> EventListOut:
    try:
        events = db.list_events(
            camera_id=camera_id,
            zone_id=zone_id,
            event_type=event_type,
            incident_id=incident_id,
            from_ts=from_ts,
            to_ts=to_ts,
            limit=limit,
            offset=offset,
            sort_by=sort_by,
            sort_dir=sort_dir,
        )
        total = db.count_events(
            camera_id=camera_id,
            zone_id=zone_id,
            event_type=event_type,
            incident_id=incident_id,
            from_ts=from_ts,
            to_ts=to_ts,
        )
        return EventListOut(
            events=events,
            total=total,
            limit=limit,
            offset=offset,
            sort_by=sort_by,
            sort_dir=sort_dir,
        )
    except psycopg.Error as exc:
        raise HTTPException(status_code=503, detail="database unavailable") from exc


@app.get(
    "/events/{event_id}",
    response_model=AlertOut,
    responses={404: {"model": ApiErrorOut}, 503: {"model": ApiErrorOut}},
)
def get_event(event_id: int) -> AlertOut:
    try:
        event = db.get_event_by_id(event_id)
        if event is None:
            raise HTTPException(status_code=404, detail="event not found")
        return event
    except psycopg.Error as exc:
        raise HTTPException(status_code=503, detail="database unavailable") from exc


@app.get(
    "/audit/logs",
    response_model=AuditLogListOut,
    responses={503: {"model": ApiErrorOut}},
)
def list_audit_logs(
    actor: str | None = Query(default=None),
    action: IncidentActionType | None = Query(default=None),
    incident_id: int | None = Query(default=None, ge=1),
    limit: int = Query(default=100, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
) -> AuditLogListOut:
    try:
        logs, total = db.list_audit_logs(
            actor=actor,
            action=action,
            incident_id=incident_id,
            limit=limit,
            offset=offset,
        )
        return AuditLogListOut(logs=logs, total=total, limit=limit, offset=offset)
    except psycopg.Error as exc:
        raise HTTPException(status_code=503, detail="database unavailable") from exc


@app.get(
    "/incidents",
    response_model=IncidentListOut,
    responses={503: {"model": ApiErrorOut}},
)
def list_incidents() -> IncidentListOut:
    try:
        return IncidentListOut(incidents=db.list_incidents())
    except psycopg.Error as exc:
        raise HTTPException(status_code=503, detail="database unavailable") from exc


@app.post(
    "/incidents",
    response_model=IncidentOut,
    responses={503: {"model": ApiErrorOut}},
)
def create_incident(payload: IncidentCreateIn) -> IncidentOut:
    try:
        created = db.create_incident(payload)
        realtime.bus.publish("incident.created", {"incident_id": created.id})
        return created
    except psycopg.Error as exc:
        raise HTTPException(status_code=503, detail="database unavailable") from exc


@app.patch(
    "/incidents/{incident_id}",
    response_model=IncidentOut,
    responses={404: {"model": ApiErrorOut}, 409: {"model": ApiErrorOut}, 503: {"model": ApiErrorOut}},
)
def update_incident(incident_id: int, payload: IncidentUpdateIn) -> IncidentOut:
    try:
        if payload.status is not None:
            existing = db.get_incident_by_id(incident_id)
            if existing is None:
                raise HTTPException(status_code=404, detail="incident not found")
            if payload.status != existing.status:
                allowed = ALLOWED_INCIDENT_TRANSITIONS.get(existing.status, set())
                if payload.status not in allowed:
                    raise HTTPException(
                        status_code=409,
                        detail=f"invalid status transition: {existing.status} -> {payload.status}",
                    )
        updated = db.update_incident(incident_id, payload)
        if updated is None:
            raise HTTPException(status_code=404, detail="incident not found")
        realtime.bus.publish(
            "incident.updated",
            {"incident_id": updated.id, "status": updated.status},
        )
        return updated
    except psycopg.Error as exc:
        raise HTTPException(status_code=503, detail="database unavailable") from exc


@app.post(
    "/incidents/{incident_id}/actions",
    response_model=IncidentActionOut,
    status_code=status.HTTP_201_CREATED,
    responses={404: {"model": ApiErrorOut}, 503: {"model": ApiErrorOut}},
)
def create_incident_action(
    incident_id: int, payload: IncidentActionIn
) -> IncidentActionOut:
    try:
        created = db.create_incident_action(incident_id, payload)
        if created is None:
            raise HTTPException(status_code=404, detail="incident not found")
        realtime.bus.publish(
            "incident.action_created",
            {"incident_id": created.incident_id, "action_id": created.id},
        )
        return created
    except psycopg.Error as exc:
        raise HTTPException(status_code=503, detail="database unavailable") from exc


@app.get(
    "/incidents/{incident_id}/actions",
    response_model=IncidentActionListOut,
    responses={404: {"model": ApiErrorOut}, 503: {"model": ApiErrorOut}},
)
def list_incident_actions(incident_id: int) -> IncidentActionListOut:
    try:
        actions = db.list_incident_actions(incident_id)
        if actions is None:
            raise HTTPException(status_code=404, detail="incident not found")
        return IncidentActionListOut(actions=actions)
    except psycopg.Error as exc:
        raise HTTPException(status_code=503, detail="database unavailable") from exc


@app.post(
    "/incidents/{incident_id}/events",
    response_model=IncidentOut,
    responses={404: {"model": ApiErrorOut}, 503: {"model": ApiErrorOut}},
)
def link_incident_alert(incident_id: int, payload: IncidentEventLinkIn) -> IncidentOut:
    try:
        updated = db.link_alert_to_incident(incident_id, payload.alert_id)
        if updated is None:
            raise HTTPException(status_code=404, detail="incident or alert not found")
        realtime.bus.publish(
            "incident.alert_linked",
            {"incident_id": updated.id, "alert_id": payload.alert_id},
        )
        return updated
    except psycopg.Error as exc:
        raise HTTPException(status_code=503, detail="database unavailable") from exc


@app.get(
    "/incidents/{incident_id}/events",
    response_model=IncidentAlertListOut,
    responses={404: {"model": ApiErrorOut}, 503: {"model": ApiErrorOut}},
)
def list_incident_alerts(incident_id: int) -> IncidentAlertListOut:
    try:
        alerts = db.list_incident_alerts(incident_id)
        if alerts is None:
            raise HTTPException(status_code=404, detail="incident not found")
        return IncidentAlertListOut(alerts=alerts)
    except psycopg.Error as exc:
        raise HTTPException(status_code=503, detail="database unavailable") from exc


@app.get(
    "/incidents/{incident_id}/summary",
    response_model=IncidentSummaryOut,
    responses={404: {"model": ApiErrorOut}, 503: {"model": ApiErrorOut}},
)
def get_incident_summary(incident_id: int) -> IncidentSummaryOut:
    try:
        summary = db.get_incident_summary(incident_id)
        if summary is None:
            raise HTTPException(status_code=404, detail="incident not found")
        return summary
    except psycopg.Error as exc:
        raise HTTPException(status_code=503, detail="database unavailable") from exc


@app.get(
    "/cameras",
    response_model=CameraListOut,
    responses={503: {"model": ApiErrorOut}},
)
def list_cameras() -> CameraListOut:
    try:
        return CameraListOut(cameras=db.list_cameras())
    except psycopg.Error as exc:
        raise HTTPException(status_code=503, detail="database unavailable") from exc


@app.get(
    "/zones",
    response_model=ZoneListOut,
    responses={503: {"model": ApiErrorOut}},
)
def list_zones() -> ZoneListOut:
    try:
        return ZoneListOut(zones=db.list_zones())
    except psycopg.Error as exc:
        raise HTTPException(status_code=503, detail="database unavailable") from exc


@app.put(
    "/zones/{zone_id}",
    response_model=ZoneOut,
    responses={503: {"model": ApiErrorOut}},
)
def upsert_zone(zone_id: str, payload: ZoneIn) -> ZoneOut:
    try:
        updated = db.upsert_zone(zone_id, payload)
        realtime.bus.publish("zone.updated", {"zone_id": updated.id})
        return updated
    except psycopg.Error as exc:
        raise HTTPException(status_code=503, detail="database unavailable") from exc


@app.get(
    "/rules",
    response_model=RuleListOut,
    responses={503: {"model": ApiErrorOut}},
)
def list_rules() -> RuleListOut:
    try:
        return RuleListOut(rules=db.list_rules())
    except psycopg.Error as exc:
        raise HTTPException(status_code=503, detail="database unavailable") from exc


@app.put(
    "/rules/{zone_id}/{event_type}",
    response_model=RuleOut,
    responses={404: {"model": ApiErrorOut}, 503: {"model": ApiErrorOut}},
)
def upsert_rule(zone_id: str, event_type: EventType, payload: RuleIn) -> RuleOut:
    try:
        updated = db.upsert_rule(zone_id, event_type, payload)
        if updated is None:
            raise HTTPException(status_code=404, detail="zone not found")
        realtime.bus.publish(
            "rule.updated",
            {"zone_id": updated.zone_id, "event_type": updated.event_type},
        )
        return updated
    except psycopg.Error as exc:
        raise HTTPException(status_code=503, detail="database unavailable") from exc
