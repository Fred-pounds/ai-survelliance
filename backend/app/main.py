import os
import time
from typing import Literal, Generator

from fastapi import FastAPI
from fastapi import HTTPException
from fastapi import Query
from fastapi import Request
from fastapi import status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.responses import Response
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
import cv2
import psycopg
import signal
import subprocess
import shutil
from pathlib import Path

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
    AlertIncidentMapOut,
    IncidentAlertListOut,
    IncidentCreateIn,
    IncidentEventLinkIn,
    IncidentListOut,
    IncidentOut,
    IncidentSummaryOut,
    IncidentUpdateIn,
    PersonListOut,
    PersonOut,
    RuleIn,
    RuleListOut,
    RuleOut,
    SourceIn,
    SourceOut,
    SourceListOut,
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

SNAPSHOTS_DIR = Path(__file__).resolve().parents[2] / "data" / "snapshots"
SNAPSHOTS_DIR.mkdir(parents=True, exist_ok=True)

FACES_DIR = Path(__file__).resolve().parents[2] / "data" / "faces"
FACES_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="AI Surveillance Backend", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Serve snapshots directory as static files
app.mount("/snapshots", StaticFiles(directory=str(SNAPSHOTS_DIR)), name="snapshots")
app.mount("/faces", StaticFiles(directory=str(FACES_DIR)), name="faces")


# MJPEG live stream per source
def _mjpeg_generator(source_path: str, camera_id: str) -> Generator[bytes, None, None]:
    streams_dir = Path(__file__).resolve().parents[2] / "data" / "streams"
    stream_file = streams_dir / f"{camera_id}_latest.jpg"
    cap = None
    last_mtime: float = 0.0

    try:
        while True:
            if stream_file.exists():
                if cap is not None:
                    cap.release()
                    cap = None
                try:
                    mtime = stream_file.stat().st_mtime
                    if mtime != last_mtime:
                        data = stream_file.read_bytes()
                        last_mtime = mtime
                        yield (
                            b"--frame\r\n"
                            b"Content-Type: image/jpeg\r\n\r\n" + data + b"\r\n"
                        )
                    else:
                        time.sleep(0.03)
                except OSError:
                    time.sleep(0.03)
            else:
                # Pipeline not yet writing — stream raw frames directly
                if cap is None:
                    cap = cv2.VideoCapture(0 if source_path == "0" else source_path)
                    if not cap.isOpened():
                        cap = None
                        time.sleep(0.5)  # Wait for pipeline to start
                        continue
                ok, frame = cap.read()
                if not ok:
                    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    continue
                _, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 70])
                yield (
                    b"--frame\r\n"
                    b"Content-Type: image/jpeg\r\n\r\n" + jpeg.tobytes() + b"\r\n"
                )
    finally:
        if cap is not None:
            cap.release()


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


@app.delete(
    "/alerts/{alert_id}",
    responses={404: {"model": ApiErrorOut}, 503: {"model": ApiErrorOut}},
)
def delete_alert(alert_id: int) -> JSONResponse:
    try:
        deleted = db.delete_alert(alert_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="alert not found")
        realtime.bus.publish("alerts.cleared", {"count": 1})
        return JSONResponse(content={"deleted": alert_id})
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


@app.get(
    "/incidents/alert-map",
    response_model=AlertIncidentMapOut,
    responses={503: {"model": ApiErrorOut}},
)
def get_alert_incident_map() -> AlertIncidentMapOut:
    try:
        return AlertIncidentMapOut(map=db.get_alert_incident_map())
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


@app.delete(
    "/zones/{zone_id}",
    responses={404: {"model": ApiErrorOut}, 503: {"model": ApiErrorOut}},
)
def delete_zone(zone_id: str) -> JSONResponse:
    try:
        deleted = db.delete_zone(zone_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="zone not found")
        realtime.bus.publish("zone.deleted", {"zone_id": zone_id})
        return JSONResponse(content={"deleted": zone_id})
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


from fastapi import Form, UploadFile, File

# Track running processes: {source_id: subprocess.Popen}
_active_processes: dict[str, subprocess.Popen] = {}


@app.get("/sources", response_model=SourceListOut)
def list_sources() -> SourceListOut:
    try:
        return SourceListOut(sources=db.list_sources())
    except psycopg.Error as exc:
        raise HTTPException(status_code=503, detail="database unavailable") from exc


@app.post("/sources", response_model=SourceOut)
def upsert_source(payload: SourceIn) -> SourceOut:
    try:
        source = db.upsert_source(payload)
        realtime.bus.publish("source.updated", {"source_id": source.id})
        return source
    except psycopg.Error as exc:
        raise HTTPException(status_code=503, detail="database unavailable") from exc


@app.delete("/sources/{source_id}")
def delete_source(source_id: str):
    try:
        if source_id in _active_processes:
            stop_source_process(source_id)
        if not db.delete_source(source_id):
            raise HTTPException(status_code=404, detail="source not found")
        realtime.bus.publish("source.deleted", {"source_id": source_id})
        return {"status": "ok"}
    except psycopg.Error as exc:
        raise HTTPException(status_code=503, detail="database unavailable") from exc


@app.get("/sources/{source_id}/stream")
def stream_source(source_id: str):
    """Live MJPEG stream for a given source path."""
    source = db.get_source_by_id(source_id)
    if not source:
        raise HTTPException(status_code=404, detail="source not found")
    return StreamingResponse(
        _mjpeg_generator(source.path, source.id),
        media_type="multipart/x-mixed-replace; boundary=frame",
    )


@app.get("/sources/{source_id}/snapshot")
def snapshot_source(source_id: str):
    """Returns the single latest annotated frame as a JPEG (for polling)."""
    source = db.get_source_by_id(source_id)
    if not source:
        raise HTTPException(status_code=404, detail="source not found")

    streams_dir = Path(__file__).resolve().parents[2] / "data" / "streams"
    stream_file = streams_dir / f"{source_id}_latest.jpg"

    if stream_file.exists():
        try:
            data = stream_file.read_bytes()
            return Response(
                content=data,
                media_type="image/jpeg",
                headers={"Cache-Control": "no-store, no-cache"},
            )
        except OSError:
            pass

    # Fallback: read one frame directly from the source file
    cap = cv2.VideoCapture(0 if source.path == "0" else source.path)
    if not cap.isOpened():
        raise HTTPException(status_code=503, detail="source not available")
    ok, frame = cap.read()
    cap.release()
    if not ok:
        raise HTTPException(status_code=503, detail="failed to read frame")
    _, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
    return Response(
        content=jpeg.tobytes(),
        media_type="image/jpeg",
        headers={"Cache-Control": "no-store, no-cache"},
    )


@app.post("/sources/{source_id}/start", response_model=SourceOut)
def start_source_process(source_id: str) -> SourceOut:
    source = db.get_source_by_id(source_id)
    if not source:
        raise HTTPException(status_code=404, detail="source not found")
    
    if source_id in _active_processes:
        if _active_processes[source_id].poll() is None:
            return source
        else:
            del _active_processes[source_id]

    vision_dir = Path(__file__).resolve().parents[2] / "vision"
    venv_python = vision_dir / "venv" / "bin" / "python3"
    pipeline_script = vision_dir / "src" / "pipeline.py"
    
    backend_port = os.getenv("BACKEND_PORT", "8099")
    model_path = vision_dir / "yolov8n.pt"
    cmd = [
        str(venv_python),
        str(pipeline_script),
        "--source", source.path,
        "--camera-id", source.id,
        "--backend-alert-url", f"http://127.0.0.1:{backend_port}/alerts",
        "--model-name", str(model_path),
        "--headless",
        "--loop",
    ]
    
    try:
        log_dir = Path(__file__).resolve().parents[2] / "data" / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        log_file = open(log_dir / f"{source_id}.log", "w")
        proc = subprocess.Popen(
            cmd,
            cwd=str(vision_dir),
            stdout=log_file,
            stderr=log_file,
        )
        _active_processes[source_id] = proc
        updated = db.update_source_status(source_id, "running", proc.pid)
        realtime.bus.publish("source.updated", {"source_id": source_id, "status": "running"})
        return updated
    except Exception as e:
        db.update_source_status(source_id, "error")
        raise HTTPException(status_code=500, detail=f"failed to start process: {str(e)}")


@app.post("/sources/{source_id}/stop", response_model=SourceOut)
def stop_source_process(source_id: str) -> SourceOut:
    if source_id not in _active_processes:
        # Update DB just in case
        updated = db.update_source_status(source_id, "stopped", None)
        return updated

    proc = _active_processes[source_id]
    try:
        proc.send_signal(signal.SIGTERM)
        proc.wait(timeout=5)
    except Exception:
        proc.kill()
    
    if source_id in _active_processes:
        del _active_processes[source_id]
        
    updated = db.update_source_status(source_id, "stopped", None)
    realtime.bus.publish("source.updated", {"source_id": source_id, "status": "stopped"})
    return updated


@app.post("/upload")
async def upload_video(file: UploadFile = File(...)):
    raw_dir = Path(__file__).resolve().parents[2] / "data" / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)

    file_path = raw_dir / file.filename
    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    return {"filename": file.filename, "path": str(file_path)}


# --- Persons / Face Recognition ---

_face_app = None


def _get_face_app():
    global _face_app
    if _face_app is not None:
        return _face_app
    from insightface.app import FaceAnalysis
    _face_app = FaceAnalysis(name="buffalo_sc", providers=["CPUExecutionProvider"])
    _face_app.prepare(ctx_id=-1, det_size=(320, 320))
    return _face_app


@app.get("/persons", response_model=PersonListOut, responses={503: {"model": ApiErrorOut}})
def list_persons() -> PersonListOut:
    try:
        return PersonListOut(persons=db.list_persons())
    except psycopg.Error as exc:
        raise HTTPException(status_code=503, detail="database unavailable") from exc


@app.post(
    "/persons",
    response_model=PersonOut,
    status_code=status.HTTP_201_CREATED,
    responses={400: {"model": ApiErrorOut}, 422: {"model": ApiErrorOut}, 503: {"model": ApiErrorOut}},
)
async def enroll_person(
    name: str = Form(...),
    file: UploadFile = File(...),
) -> PersonOut:
    suffix = Path(file.filename or "face.jpg").suffix or ".jpg"
    img_filename = f"person_{int(time.time())}_{name.replace(' ', '_')}{suffix}"
    img_path = FACES_DIR / img_filename
    with open(img_path, "wb") as f:
        shutil.copyfileobj(file.file, f)

    img = cv2.imread(str(img_path))
    if img is None:
        img_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="could not read image file")

    try:
        face_app = _get_face_app()
    except Exception as exc:
        img_path.unlink(missing_ok=True)
        raise HTTPException(status_code=503, detail=f"face model unavailable: {exc}") from exc

    faces = face_app.get(img)
    if not faces:
        img_path.unlink(missing_ok=True)
        raise HTTPException(status_code=422, detail="no face detected in uploaded image")

    embedding: list[float] = faces[0].normed_embedding.tolist()
    image_url = f"/faces/{img_filename}"

    try:
        return db.enroll_person(name=name, embedding=embedding, image_path=image_url)
    except psycopg.Error as exc:
        img_path.unlink(missing_ok=True)
        raise HTTPException(status_code=503, detail="database unavailable") from exc


@app.delete(
    "/persons/{person_id}",
    responses={404: {"model": ApiErrorOut}, 503: {"model": ApiErrorOut}},
)
def delete_person(person_id: int) -> JSONResponse:
    try:
        deleted = db.delete_person(person_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="person not found")
        return JSONResponse(content={"deleted": person_id})
    except psycopg.Error as exc:
        raise HTTPException(status_code=503, detail="database unavailable") from exc


@app.post(
    "/persons/{person_id}/zones/{zone_id}",
    responses={404: {"model": ApiErrorOut}, 503: {"model": ApiErrorOut}},
)
def grant_zone_access(person_id: int, zone_id: str) -> JSONResponse:
    try:
        ok = db.grant_zone_access(person_id, zone_id)
        if not ok:
            raise HTTPException(status_code=404, detail="person not found")
        return JSONResponse(content={"person_id": person_id, "zone_id": zone_id, "access": "granted"})
    except psycopg.Error as exc:
        raise HTTPException(status_code=503, detail="database unavailable") from exc


@app.delete(
    "/persons/{person_id}/zones/{zone_id}",
    responses={503: {"model": ApiErrorOut}},
)
def revoke_zone_access(person_id: int, zone_id: str) -> JSONResponse:
    try:
        db.revoke_zone_access(person_id, zone_id)
        return JSONResponse(content={"person_id": person_id, "zone_id": zone_id, "access": "revoked"})
    except psycopg.Error as exc:
        raise HTTPException(status_code=503, detail="database unavailable") from exc
