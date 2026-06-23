import os
from pathlib import Path
from datetime import datetime, timezone

import psycopg

from .schemas import (
    AlertIn,
    AlertOut,
    CameraOut,
    IncidentSummaryOut,
    IncidentActionIn,
    IncidentActionOut,
    IncidentCreateIn,
    IncidentOut,
    IncidentUpdateIn,
    PersonOut,
    RuleIn,
    RuleOut,
    SourceIn,
    SourceOut,
    SourceListOut,
    ZoneIn,
    ZoneOut,
)


def get_db_dsn() -> str:
    return os.getenv(
        "BACKEND_DB_DSN",
        "postgresql://surveillance:surveillance@127.0.0.1:5432/surveillance",
    )


def init_db() -> None:
    run_migrations()


def get_incident_correlation_window_seconds() -> float:
    raw = os.getenv("BACKEND_INCIDENT_CORRELATION_WINDOW_S", "300")
    try:
        value = float(raw)
    except ValueError:
        return 300.0
    return value if value >= 0 else 300.0


def run_migrations() -> None:
    migrations_dir = Path(__file__).resolve().parent.parent / "migrations"
    migrations = sorted(migrations_dir.glob("*.sql"))
    with psycopg.connect(get_db_dsn()) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version TEXT PRIMARY KEY,
                    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
                """
            )
            cur.execute("SELECT version FROM schema_migrations")
            applied = {row[0] for row in cur.fetchall()}

            for migration_path in migrations:
                version = migration_path.name
                if version in applied:
                    continue
                sql = migration_path.read_text(encoding="utf-8")
                cur.execute(sql)
                cur.execute(
                    "INSERT INTO schema_migrations (version) VALUES (%s)",
                    (version,),
                )


def list_alerts() -> list[AlertOut]:
    sql = """
    SELECT id, timestamp, camera_id, track_id, zone_id, event_type, confidence, snapshot_path, person_name
    FROM alerts
    ORDER BY id DESC
    """
    with psycopg.connect(get_db_dsn()) as conn:
        with conn.cursor() as cur:
            cur.execute(sql)
            rows = cur.fetchall()
    return [
        AlertOut(
            id=row[0],
            timestamp=row[1],
            camera_id=row[2],
            track_id=row[3],
            zone_id=row[4],
            event_type=row[5],
            confidence=row[6],
            snapshot_path=row[7],
            person_name=row[8],
        )
        for row in rows
    ]


def create_alert(alert: AlertIn) -> AlertOut:
    sql = """
    INSERT INTO alerts (timestamp, camera_id, track_id, zone_id, event_type, confidence, snapshot_path, person_name)
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
    RETURNING id, timestamp, camera_id, track_id, zone_id, event_type, confidence, snapshot_path, person_name
    """
    incident_correlation_after_ts = (
        alert.timestamp - get_incident_correlation_window_seconds()
    )
    with psycopg.connect(get_db_dsn()) as conn:
        with conn.cursor() as cur:
            cur.execute(
                sql,
                (
                    alert.timestamp,
                    alert.camera_id,
                    alert.track_id,
                    alert.zone_id,
                    alert.event_type,
                    alert.confidence,
                    alert.snapshot_path,
                    alert.person_name,
                ),
            )
            row = cur.fetchone()
            if row is None:
                raise RuntimeError("failed to insert alert")
            alert_id = row[0]

            # Don't auto-create incidents for authorized access — these are not threats
            if alert.event_type != "authorized_access":
                incident_id = _find_matching_active_incident(
                    cur=cur,
                    alert=alert,
                    recent_after_ts=incident_correlation_after_ts,
                )
                if incident_id is None:
                    incident_id = _create_incident_for_alert(cur=cur, alert=alert)
                _link_alert_to_incident_in_tx(
                    cur=cur,
                    incident_id=incident_id,
                    alert_id=alert_id,
                    event_type=alert.event_type,
                )

    if row is None:
        raise RuntimeError("failed to insert and correlate alert")

    return AlertOut(
        id=row[0],
        timestamp=row[1],
        camera_id=row[2],
        track_id=row[3],
        zone_id=row[4],
        event_type=row[5],
        confidence=row[6],
        snapshot_path=row[7],
        person_name=row[8],
    )


def clear_alerts() -> int:
    with psycopg.connect(get_db_dsn()) as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM alerts")
            return cur.rowcount


def delete_alert(alert_id: int) -> bool:
    with psycopg.connect(get_db_dsn()) as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM alerts WHERE id = %s", (alert_id,))
            return cur.rowcount > 0


def get_health_metrics() -> dict[str, int | float | None]:
    sql = """
    SELECT
        (SELECT COUNT(*) FROM alerts) AS alerts_total,
        (SELECT MAX(timestamp) FROM alerts) AS latest_alert_timestamp,
        (SELECT COUNT(*) FROM incidents) AS incidents_total,
        (
            SELECT COUNT(*)
            FROM incidents
            WHERE status IN ('open', 'acknowledged', 'in_progress')
        ) AS incidents_open,
        (SELECT COUNT(*) FROM incident_actions) AS actions_total,
        (SELECT COUNT(*) FROM zones WHERE enabled = TRUE) AS zones_enabled,
        (SELECT COUNT(*) FROM rules WHERE enabled = TRUE) AS rules_enabled
    """
    with psycopg.connect(get_db_dsn()) as conn:
        with conn.cursor() as cur:
            cur.execute(sql)
            row = cur.fetchone()
    if row is None:
        return {
            "alerts_total": 0,
            "latest_alert_timestamp": None,
            "incidents_total": 0,
            "incidents_open": 0,
            "actions_total": 0,
            "zones_enabled": 0,
            "rules_enabled": 0,
        }
    return {
        "alerts_total": int(row[0]),
        "latest_alert_timestamp": float(row[1]) if row[1] is not None else None,
        "incidents_total": int(row[2]),
        "incidents_open": int(row[3]),
        "actions_total": int(row[4]),
        "zones_enabled": int(row[5]),
        "rules_enabled": int(row[6]),
    }


def _to_iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def _priority_for_event_type(event_type: str) -> str:
    return "high" if event_type == "intrusion" else "medium"


def _find_matching_active_incident(
    cur: psycopg.Cursor, alert: AlertIn, recent_after_ts: float
) -> int | None:
    cur.execute(
        """
        SELECT i.id
        FROM incidents i
        JOIN incident_events ie ON ie.incident_id = i.id
        JOIN alerts a ON a.id = ie.alert_id
        WHERE
            i.status IN ('open', 'acknowledged', 'in_progress')
            AND a.camera_id = %s
            AND a.zone_id = %s
            AND a.event_type = %s
        GROUP BY i.id
        HAVING MAX(a.timestamp) >= %s
        ORDER BY MAX(a.timestamp) DESC, i.id DESC
        LIMIT 1
        """,
        (alert.camera_id, alert.zone_id, alert.event_type, recent_after_ts),
    )
    row = cur.fetchone()
    if row is None:
        return None
    return row[0]


def _create_incident_for_alert(cur: psycopg.Cursor, alert: AlertIn) -> int:
    cur.execute(
        """
        INSERT INTO incidents (status, priority, assignee)
        VALUES ('open', %s, NULL)
        RETURNING id
        """,
        (_priority_for_event_type(alert.event_type),),
    )
    row = cur.fetchone()
    if row is None:
        raise RuntimeError("failed to create incident for alert")
    return row[0]


def _link_alert_to_incident_in_tx(
    cur: psycopg.Cursor, incident_id: int, alert_id: int, event_type: str
) -> None:
    cur.execute(
        """
        INSERT INTO incident_events (incident_id, alert_id)
        VALUES (%s, %s)
        ON CONFLICT (incident_id, alert_id) DO NOTHING
        """,
        (incident_id, alert_id),
    )
    cur.execute(
        "UPDATE incidents SET updated_at = NOW() WHERE id = %s",
        (incident_id,),
    )
    cur.execute(
        """
        INSERT INTO incident_actions (incident_id, action, actor, note)
        VALUES (%s, 'note', 'system', %s)
        """,
        (incident_id, f"Auto-linked {event_type} alert #{alert_id}"),
    )


def list_incidents() -> list[IncidentOut]:
    sql = """
    SELECT
        i.id,
        i.status,
        i.priority,
        i.assignee,
        i.opened_at,
        i.updated_at,
        i.resolved_at,
        COUNT(ie.alert_id) AS linked_event_count
    FROM incidents i
    LEFT JOIN incident_events ie ON ie.incident_id = i.id
    GROUP BY i.id
    ORDER BY i.updated_at DESC
    """
    with psycopg.connect(get_db_dsn()) as conn:
        with conn.cursor() as cur:
            cur.execute(sql)
            rows = cur.fetchall()
    return [
        IncidentOut(
            id=row[0],
            status=row[1],
            priority=row[2],
            assignee=row[3],
            opened_at=_to_iso(row[4]) or "",
            updated_at=_to_iso(row[5]) or "",
            resolved_at=_to_iso(row[6]),
            linked_event_count=row[7],
        )
        for row in rows
    ]


def get_incident_by_id(incident_id: int) -> IncidentOut | None:
    with psycopg.connect(get_db_dsn()) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    i.id,
                    i.status,
                    i.priority,
                    i.assignee,
                    i.opened_at,
                    i.updated_at,
                    i.resolved_at,
                    COUNT(ie.alert_id) AS linked_event_count
                FROM incidents i
                LEFT JOIN incident_events ie ON ie.incident_id = i.id
                WHERE i.id = %s
                GROUP BY i.id
                """,
                (incident_id,),
            )
            row = cur.fetchone()
    if row is None:
        return None
    return IncidentOut(
        id=row[0],
        status=row[1],
        priority=row[2],
        assignee=row[3],
        opened_at=_to_iso(row[4]) or "",
        updated_at=_to_iso(row[5]) or "",
        resolved_at=_to_iso(row[6]),
        linked_event_count=row[7],
    )


def _build_event_filters(
    camera_id: str | None = None,
    zone_id: str | None = None,
    event_type: str | None = None,
    incident_id: int | None = None,
    from_ts: float | None = None,
    to_ts: float | None = None,
) -> tuple[str, list[object]]:
    filters: list[str] = []
    params: list[object] = []

    if camera_id:
        filters.append("a.camera_id = %s")
        params.append(camera_id)
    if zone_id:
        filters.append("a.zone_id = %s")
        params.append(zone_id)
    if event_type:
        filters.append("a.event_type = %s")
        params.append(event_type)
    if incident_id is not None:
        filters.append(
            """
            EXISTS (
                SELECT 1
                FROM incident_events ie
                WHERE ie.alert_id = a.id AND ie.incident_id = %s
            )
            """
        )
        params.append(incident_id)
    if from_ts is not None:
        filters.append("a.timestamp >= %s")
        params.append(from_ts)
    if to_ts is not None:
        filters.append("a.timestamp <= %s")
        params.append(to_ts)

    where_sql = f"WHERE {' AND '.join(filters)}" if filters else ""
    return where_sql, params


def list_events(
    camera_id: str | None = None,
    zone_id: str | None = None,
    event_type: str | None = None,
    incident_id: int | None = None,
    from_ts: float | None = None,
    to_ts: float | None = None,
    limit: int = 200,
    offset: int = 0,
    sort_by: str = "timestamp",
    sort_dir: str = "desc",
) -> list[AlertOut]:
    where_sql, params = _build_event_filters(
        camera_id=camera_id,
        zone_id=zone_id,
        event_type=event_type,
        incident_id=incident_id,
        from_ts=from_ts,
        to_ts=to_ts,
    )
    sort_column = "a.id" if sort_by == "id" else "a.timestamp"
    sort_direction = "ASC" if sort_dir == "asc" else "DESC"
    sql = f"""
    SELECT
        a.id,
        a.timestamp,
        a.camera_id,
        a.track_id,
        a.zone_id,
        a.event_type,
        a.confidence,
        a.snapshot_path,
        a.person_name
    FROM alerts a
    {where_sql}
    ORDER BY {sort_column} {sort_direction}, a.id DESC
    LIMIT %s
    OFFSET %s
    """
    params.extend([limit, offset])

    with psycopg.connect(get_db_dsn()) as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
    return [
        AlertOut(
            id=row[0],
            timestamp=row[1],
            camera_id=row[2],
            track_id=row[3],
            zone_id=row[4],
            event_type=row[5],
            confidence=row[6],
            snapshot_path=row[7],
            person_name=row[8],
        )
        for row in rows
    ]


def count_events(
    camera_id: str | None = None,
    zone_id: str | None = None,
    event_type: str | None = None,
    incident_id: int | None = None,
    from_ts: float | None = None,
    to_ts: float | None = None,
) -> int:
    where_sql, params = _build_event_filters(
        camera_id=camera_id,
        zone_id=zone_id,
        event_type=event_type,
        incident_id=incident_id,
        from_ts=from_ts,
        to_ts=to_ts,
    )
    sql = f"""
    SELECT COUNT(*)
    FROM alerts a
    {where_sql}
    """
    with psycopg.connect(get_db_dsn()) as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            row = cur.fetchone()
    return int(row[0]) if row is not None else 0


def get_event_by_id(event_id: int) -> AlertOut | None:
    with psycopg.connect(get_db_dsn()) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, timestamp, camera_id, track_id, zone_id, event_type, confidence, snapshot_path, person_name
                FROM alerts
                WHERE id = %s
                """,
                (event_id,),
            )
            row = cur.fetchone()
    if row is None:
        return None
    return AlertOut(
        id=row[0],
        timestamp=row[1],
        camera_id=row[2],
        track_id=row[3],
        zone_id=row[4],
        event_type=row[5],
        confidence=row[6],
        snapshot_path=row[7],
        person_name=row[8],
    )


def get_incident_summary(incident_id: int) -> IncidentSummaryOut | None:
    incident = get_incident_by_id(incident_id)
    if incident is None:
        return None

    alerts = list_incident_alerts(incident_id) or []
    actions = list_incident_actions(incident_id) or []
    return IncidentSummaryOut(
        incident=incident,
        alerts=alerts,
        actions=actions,
    )


def create_incident(payload: IncidentCreateIn) -> IncidentOut:
    sql = """
    INSERT INTO incidents (status, priority, assignee)
    VALUES (%s, %s, %s)
    RETURNING id, status, priority, assignee, opened_at, updated_at, resolved_at
    """
    with psycopg.connect(get_db_dsn()) as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (payload.status, payload.priority, payload.assignee))
            row = cur.fetchone()
    if row is None:
        raise RuntimeError("failed to create incident")
    return IncidentOut(
        id=row[0],
        status=row[1],
        priority=row[2],
        assignee=row[3],
        opened_at=_to_iso(row[4]) or "",
        updated_at=_to_iso(row[5]) or "",
        resolved_at=_to_iso(row[6]),
        linked_event_count=0,
    )


def update_incident(incident_id: int, update: IncidentUpdateIn) -> IncidentOut | None:
    sql = """
    UPDATE incidents
    SET
        status = COALESCE(%s, status),
        priority = COALESCE(%s, priority),
        assignee = COALESCE(%s, assignee),
        resolved_at = CASE
            WHEN COALESCE(%s, status) = 'resolved' AND resolved_at IS NULL THEN NOW()
            WHEN COALESCE(%s, status) <> 'resolved' THEN NULL
            ELSE resolved_at
        END,
        updated_at = NOW()
    WHERE id = %s
    RETURNING id, status, priority, assignee, opened_at, updated_at, resolved_at
    """
    with psycopg.connect(get_db_dsn()) as conn:
        with conn.cursor() as cur:
            cur.execute(
                sql,
                (
                    update.status,
                    update.priority,
                    update.assignee,
                    update.status,
                    update.status,
                    incident_id,
                ),
            )
            row = cur.fetchone()
            if row is None:
                return None
            cur.execute(
                "SELECT COUNT(*) FROM incident_events WHERE incident_id = %s",
                (incident_id,),
            )
            linked_event_count = cur.fetchone()[0]

    return IncidentOut(
        id=row[0],
        status=row[1],
        priority=row[2],
        assignee=row[3],
        opened_at=_to_iso(row[4]) or "",
        updated_at=_to_iso(row[5]) or "",
        resolved_at=_to_iso(row[6]),
        linked_event_count=linked_event_count,
    )


def create_incident_action(
    incident_id: int, action_payload: IncidentActionIn
) -> IncidentActionOut | None:
    sql = """
    INSERT INTO incident_actions (incident_id, action, actor, note)
    SELECT id, %s, %s, %s
    FROM incidents
    WHERE id = %s
    RETURNING id, incident_id, action, actor, note, created_at
    """
    with psycopg.connect(get_db_dsn()) as conn:
        with conn.cursor() as cur:
            cur.execute(
                sql,
                (
                    action_payload.action,
                    action_payload.actor,
                    action_payload.note,
                    incident_id,
                ),
            )
            row = cur.fetchone()
            if row is None:
                return None
            cur.execute(
                "UPDATE incidents SET updated_at = NOW() WHERE id = %s",
                (incident_id,),
            )

    return IncidentActionOut(
        id=row[0],
        incident_id=row[1],
        action=row[2],
        actor=row[3],
        note=row[4],
        created_at=_to_iso(row[5]) or "",
    )


def list_incident_actions(incident_id: int) -> list[IncidentActionOut] | None:
    with psycopg.connect(get_db_dsn()) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM incidents WHERE id = %s", (incident_id,))
            if cur.fetchone() is None:
                return None
            cur.execute(
                """
                SELECT id, incident_id, action, actor, note, created_at
                FROM incident_actions
                WHERE incident_id = %s
                ORDER BY created_at DESC, id DESC
                """,
                (incident_id,),
            )
            rows = cur.fetchall()
    return [
        IncidentActionOut(
            id=row[0],
            incident_id=row[1],
            action=row[2],
            actor=row[3],
            note=row[4],
            created_at=_to_iso(row[5]) or "",
        )
        for row in rows
    ]


def list_audit_logs(
    actor: str | None = None,
    action: str | None = None,
    incident_id: int | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[IncidentActionOut], int]:
    filters: list[str] = []
    params: list[object] = []

    if actor:
        filters.append("ia.actor = %s")
        params.append(actor)
    if action:
        filters.append("ia.action = %s")
        params.append(action)
    if incident_id is not None:
        filters.append("ia.incident_id = %s")
        params.append(incident_id)

    where_sql = f"WHERE {' AND '.join(filters)}" if filters else ""
    count_sql = f"""
    SELECT COUNT(*)
    FROM incident_actions ia
    {where_sql}
    """
    list_sql = f"""
    SELECT ia.id, ia.incident_id, ia.action, ia.actor, ia.note, ia.created_at
    FROM incident_actions ia
    {where_sql}
    ORDER BY ia.created_at DESC, ia.id DESC
    LIMIT %s
    OFFSET %s
    """
    with psycopg.connect(get_db_dsn()) as conn:
        with conn.cursor() as cur:
            cur.execute(count_sql, params)
            total_row = cur.fetchone()
            total = int(total_row[0]) if total_row is not None else 0

            cur.execute(list_sql, [*params, limit, offset])
            rows = cur.fetchall()

    logs = [
        IncidentActionOut(
            id=row[0],
            incident_id=row[1],
            action=row[2],
            actor=row[3],
            note=row[4],
            created_at=_to_iso(row[5]) or "",
        )
        for row in rows
    ]
    return logs, total


def link_alert_to_incident(incident_id: int, alert_id: int) -> IncidentOut | None:
    with psycopg.connect(get_db_dsn()) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM incidents WHERE id = %s", (incident_id,))
            if cur.fetchone() is None:
                return None
            cur.execute("SELECT 1 FROM alerts WHERE id = %s", (alert_id,))
            if cur.fetchone() is None:
                return None
            cur.execute(
                """
                INSERT INTO incident_events (incident_id, alert_id)
                VALUES (%s, %s)
                ON CONFLICT (incident_id, alert_id) DO NOTHING
                """,
                (incident_id, alert_id),
            )
            cur.execute(
                "UPDATE incidents SET updated_at = NOW() WHERE id = %s",
                (incident_id,),
            )
            cur.execute(
                """
                SELECT id, status, priority, assignee, opened_at, updated_at, resolved_at
                FROM incidents
                WHERE id = %s
                """,
                (incident_id,),
            )
            row = cur.fetchone()
            cur.execute(
                "SELECT COUNT(*) FROM incident_events WHERE incident_id = %s",
                (incident_id,),
            )
            linked_event_count = cur.fetchone()[0]

    if row is None:
        return None
    return IncidentOut(
        id=row[0],
        status=row[1],
        priority=row[2],
        assignee=row[3],
        opened_at=_to_iso(row[4]) or "",
        updated_at=_to_iso(row[5]) or "",
        resolved_at=_to_iso(row[6]),
        linked_event_count=linked_event_count,
    )


def list_incident_alerts(incident_id: int) -> list[AlertOut] | None:
    with psycopg.connect(get_db_dsn()) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM incidents WHERE id = %s", (incident_id,))
            if cur.fetchone() is None:
                return None
            cur.execute(
                """
                SELECT
                    a.id,
                    a.timestamp,
                    a.camera_id,
                    a.track_id,
                    a.zone_id,
                    a.event_type,
                    a.confidence,
                    a.snapshot_path,
                    a.person_name
                FROM incident_events ie
                JOIN alerts a ON a.id = ie.alert_id
                WHERE ie.incident_id = %s
                ORDER BY a.timestamp DESC, a.id DESC
                """,
                (incident_id,),
            )
            rows = cur.fetchall()

    return [
        AlertOut(
            id=row[0],
            timestamp=row[1],
            camera_id=row[2],
            track_id=row[3],
            zone_id=row[4],
            event_type=row[5],
            confidence=row[6],
            snapshot_path=row[7],
            person_name=row[8],
        )
        for row in rows
    ]


def list_cameras() -> list[CameraOut]:
    with psycopg.connect(get_db_dsn()) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT DISTINCT camera_id
                FROM (
                    SELECT camera_id FROM alerts
                    UNION
                    SELECT camera_id FROM zones
                ) AS all_cameras
                ORDER BY camera_id
                """
            )
            rows = cur.fetchall()
    return [CameraOut(camera_id=row[0]) for row in rows]


def list_zones() -> list[ZoneOut]:
    with psycopg.connect(get_db_dsn()) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, camera_id, polygon, enabled, updated_at
                FROM zones
                ORDER BY id
                """
            )
            rows = cur.fetchall()
    return [
        ZoneOut(
            id=row[0],
            camera_id=row[1],
            polygon=row[2],
            enabled=row[3],
            updated_at=_to_iso(row[4]) or "",
        )
        for row in rows
    ]


def upsert_zone(zone_id: str, payload: ZoneIn) -> ZoneOut:
    with psycopg.connect(get_db_dsn()) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO zones (id, camera_id, polygon, enabled, updated_at)
                VALUES (%s, %s, %s, %s, NOW())
                ON CONFLICT (id)
                DO UPDATE SET
                    camera_id = EXCLUDED.camera_id,
                    polygon = EXCLUDED.polygon,
                    enabled = EXCLUDED.enabled,
                    updated_at = NOW()
                RETURNING id, camera_id, polygon, enabled, updated_at
                """,
                (zone_id, payload.camera_id, payload.polygon, payload.enabled),
            )
            row = cur.fetchone()
    if row is None:
        raise RuntimeError("failed to upsert zone")
    return ZoneOut(
        id=row[0],
        camera_id=row[1],
        polygon=row[2],
        enabled=row[3],
        updated_at=_to_iso(row[4]) or "",
    )


def list_rules() -> list[RuleOut]:
    with psycopg.connect(get_db_dsn()) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT zone_id, event_type, threshold_seconds, cooldown_seconds, active_schedule, enabled, updated_at
                FROM rules
                ORDER BY zone_id, event_type
                """
            )
            rows = cur.fetchall()
    return [
        RuleOut(
            zone_id=row[0],
            event_type=row[1],
            threshold_seconds=row[2],
            cooldown_seconds=row[3],
            active_schedule=row[4],
            enabled=row[5],
            updated_at=_to_iso(row[6]) or "",
        )
        for row in rows
    ]


def upsert_rule(zone_id: str, event_type: str, payload: RuleIn) -> RuleOut | None:
    with psycopg.connect(get_db_dsn()) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM zones WHERE id = %s", (zone_id,))
            if cur.fetchone() is None:
                return None
            cur.execute(
                """
                INSERT INTO rules (
                    zone_id,
                    event_type,
                    threshold_seconds,
                    cooldown_seconds,
                    active_schedule,
                    enabled,
                    updated_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, NOW())
                ON CONFLICT (zone_id, event_type)
                DO UPDATE SET
                    threshold_seconds = EXCLUDED.threshold_seconds,
                    cooldown_seconds = EXCLUDED.cooldown_seconds,
                    active_schedule = EXCLUDED.active_schedule,
                    enabled = EXCLUDED.enabled,
                    updated_at = NOW()
                RETURNING zone_id, event_type, threshold_seconds, cooldown_seconds, active_schedule, enabled, updated_at
                """,
                (
                    zone_id,
                    event_type,
                    payload.threshold_seconds,
                    payload.cooldown_seconds,
                    payload.active_schedule,
                    payload.enabled,
                ),
            )
            row = cur.fetchone()
    if row is None:
        return None
    return RuleOut(
        zone_id=row[0],
        event_type=row[1],
        threshold_seconds=row[2],
        cooldown_seconds=row[3],
        active_schedule=row[4],
        enabled=row[5],
        updated_at=_to_iso(row[6]) or "",
    )


def get_alert_incident_map() -> dict[int, "IncidentOut"]:
    sql = """
    SELECT
        ie.alert_id,
        i.id,
        i.status,
        i.priority,
        i.assignee,
        i.opened_at,
        i.updated_at,
        i.resolved_at,
        COUNT(ie2.alert_id) AS linked_event_count
    FROM incident_events ie
    JOIN incidents i ON i.id = ie.incident_id
    LEFT JOIN incident_events ie2 ON ie2.incident_id = i.id
    WHERE i.status IN ('open', 'acknowledged', 'in_progress')
    GROUP BY ie.alert_id, i.id, i.status, i.priority, i.assignee,
             i.opened_at, i.updated_at, i.resolved_at
    """
    with psycopg.connect(get_db_dsn()) as conn:
        with conn.cursor() as cur:
            cur.execute(sql)
            rows = cur.fetchall()
    result: dict[int, IncidentOut] = {}
    for row in rows:
        result[row[0]] = IncidentOut(
            id=row[1],
            status=row[2],
            priority=row[3],
            assignee=row[4],
            opened_at=_to_iso(row[5]) or "",
            updated_at=_to_iso(row[6]) or "",
            resolved_at=_to_iso(row[7]),
            linked_event_count=row[8],
        )
    return result


def clear_incidents() -> int:
    with psycopg.connect(get_db_dsn()) as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM incidents")
            return cur.rowcount


def clear_zones() -> int:
    with psycopg.connect(get_db_dsn()) as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM zones")
            return cur.rowcount


def delete_zone(zone_id: str) -> bool:
    with psycopg.connect(get_db_dsn()) as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM zones WHERE id = %s", (zone_id,))
            return cur.rowcount > 0


def list_sources() -> list[SourceOut]:
    with psycopg.connect(get_db_dsn()) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, name, type, path, status, pid, created_at, updated_at
                FROM sources
                ORDER BY created_at DESC
                """
            )
            rows = cur.fetchall()
    return [
        SourceOut(
            id=row[0],
            name=row[1],
            type=row[2],
            path=row[3],
            status=row[4],
            pid=row[5],
            created_at=_to_iso(row[6]) or "",
            updated_at=_to_iso(row[7]) or "",
        )
        for row in rows
    ]


def get_source_by_id(source_id: str) -> SourceOut | None:
    with psycopg.connect(get_db_dsn()) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, name, type, path, status, pid, created_at, updated_at
                FROM sources
                WHERE id = %s
                """,
                (source_id,),
            )
            row = cur.fetchone()
    if row is None:
        return None
    return SourceOut(
        id=row[0],
        name=row[1],
        type=row[2],
        path=row[3],
        status=row[4],
        pid=row[5],
        created_at=_to_iso(row[6]) or "",
        updated_at=_to_iso(row[7]) or "",
    )


def upsert_source(payload: SourceIn) -> SourceOut:
    with psycopg.connect(get_db_dsn()) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO sources (id, name, type, path, status, pid, updated_at)
                VALUES (%s, %s, %s, %s, 'stopped', NULL, NOW())
                ON CONFLICT (id)
                DO UPDATE SET
                    name = EXCLUDED.name,
                    type = EXCLUDED.type,
                    path = EXCLUDED.path,
                    updated_at = NOW()
                RETURNING id, name, type, path, status, pid, created_at, updated_at
                """,
                (payload.id, payload.name, payload.type, payload.path),
            )
            row = cur.fetchone()
    if row is None:
        raise RuntimeError("failed to upsert source")
    return SourceOut(
        id=row[0],
        name=row[1],
        type=row[2],
        path=row[3],
        status=row[4],
        pid=row[5],
        created_at=_to_iso(row[6]) or "",
        updated_at=_to_iso(row[7]) or "",
    )


def update_source_status(source_id: str, status: str, pid: int | None = None) -> SourceOut | None:
    with psycopg.connect(get_db_dsn()) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE sources
                SET status = %s, pid = %s, updated_at = NOW()
                WHERE id = %s
                RETURNING id, name, type, path, status, pid, created_at, updated_at
                """,
                (status, pid, source_id),
            )
            row = cur.fetchone()
    if row is None:
        return None
    return SourceOut(
        id=row[0],
        name=row[1],
        type=row[2],
        path=row[3],
        status=row[4],
        pid=row[5],
        created_at=_to_iso(row[6]) or "",
        updated_at=_to_iso(row[7]) or "",
    )


def delete_source(source_id: str) -> bool:
    with psycopg.connect(get_db_dsn()) as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM sources WHERE id = %s", (source_id,))
            return cur.rowcount > 0


# --- Persons / Face Recognition ---

def _row_to_person(row: tuple) -> PersonOut:
    return PersonOut(
        id=row[0],
        name=row[1],
        embedding=list(row[2]),
        image_path=row[3],
        created_at=_to_iso(row[4]) or "",
        authorized_zones=list(row[5]) if row[5] else [],
    )


_PERSON_SELECT = """
    SELECT
        p.id,
        p.name,
        p.embedding,
        p.image_path,
        p.created_at,
        COALESCE(
            json_agg(za.zone_id ORDER BY za.zone_id)
            FILTER (WHERE za.zone_id IS NOT NULL),
            '[]'::json
        ) AS authorized_zones
    FROM persons p
    LEFT JOIN zone_access za ON za.person_id = p.id
"""


def enroll_person(name: str, embedding: list[float], image_path: str | None) -> PersonOut:
    import json as _json
    with psycopg.connect(get_db_dsn()) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO persons (name, embedding, image_path)
                VALUES (%s, %s::jsonb, %s)
                RETURNING id, name, embedding, image_path, created_at
                """,
                (name, _json.dumps(embedding), image_path),
            )
            row = cur.fetchone()
    if row is None:
        raise RuntimeError("failed to enroll person")
    return PersonOut(
        id=row[0],
        name=row[1],
        embedding=list(row[2]),
        image_path=row[3],
        created_at=_to_iso(row[4]) or "",
        authorized_zones=[],
    )


def list_persons() -> list[PersonOut]:
    with psycopg.connect(get_db_dsn()) as conn:
        with conn.cursor() as cur:
            cur.execute(f"{_PERSON_SELECT} GROUP BY p.id ORDER BY p.created_at DESC")
            rows = cur.fetchall()
    return [_row_to_person(r) for r in rows]


def get_person_by_id(person_id: int) -> PersonOut | None:
    with psycopg.connect(get_db_dsn()) as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"{_PERSON_SELECT} WHERE p.id = %s GROUP BY p.id",
                (person_id,),
            )
            row = cur.fetchone()
    if row is None:
        return None
    return _row_to_person(row)


def delete_person(person_id: int) -> bool:
    with psycopg.connect(get_db_dsn()) as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM persons WHERE id = %s", (person_id,))
            return cur.rowcount > 0


def grant_zone_access(person_id: int, zone_id: str) -> bool:
    with psycopg.connect(get_db_dsn()) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM persons WHERE id = %s", (person_id,))
            if cur.fetchone() is None:
                return False
            cur.execute(
                """
                INSERT INTO zone_access (person_id, zone_id)
                VALUES (%s, %s)
                ON CONFLICT (person_id, zone_id) DO NOTHING
                """,
                (person_id, zone_id),
            )
            return True


def revoke_zone_access(person_id: int, zone_id: str) -> bool:
    with psycopg.connect(get_db_dsn()) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM zone_access WHERE person_id = %s AND zone_id = %s",
                (person_id, zone_id),
            )
            return cur.rowcount > 0
