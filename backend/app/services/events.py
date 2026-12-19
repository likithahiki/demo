"""System-event and audit recording (database + structured log)."""

from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from app.database.base import Database
from app.database.models import AuditEvent, SystemEvent, utcnow
from app.database.repositories import EventRepository

log = logging.getLogger("ooc.events")

_LEVELS = {"debug": logging.DEBUG, "info": logging.INFO, "warning": logging.WARNING,
           "error": logging.ERROR, "critical": logging.CRITICAL}


class EventRecorder:
    def __init__(self, db: Database):
        self.db = db

    def system(
        self,
        component: str,
        event_type: str,
        message: str,
        severity: str = "info",
        details: dict | None = None,
        session: Session | None = None,
    ) -> None:
        log.log(_LEVELS.get(severity, logging.INFO), message,
                extra={"component": component, "event_type": event_type})
        ev = SystemEvent(component=component, event_type=event_type, severity=severity,
                         message=message, details_json=details, timestamp=utcnow())
        if session is not None:
            EventRepository(session).add_system(ev)
        else:
            with self.db.session() as s:
                EventRepository(s).add_system(ev)

    def audit(
        self,
        actor: str,
        action: str,
        target: str,
        details: dict | None = None,
        session: Session | None = None,
    ) -> None:
        log.info(f"audit {action} {target}", extra={"actor": actor, "event_type": action})
        ev = AuditEvent(actor=actor, action=action, target=target, details_json=details, timestamp=utcnow())
        if session is not None:
            EventRepository(session).add_audit(ev)
        else:
            with self.db.session() as s:
                EventRepository(s).add_audit(ev)
