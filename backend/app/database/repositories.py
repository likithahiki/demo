"""Repositories: the only place that builds queries. Swap the database by changing
OOC_DATABASE_URL; nothing above this layer knows which SQL engine is in use."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import Select, and_, func, or_, select, update
from sqlalchemy.orm import Session

from app.database.models import (
    ActuatorEvent,
    Alert,
    AuditEvent,
    ConfigVersion,
    ControlProposal,
    Dataset,
    Device,
    MLModel,
    Prediction,
    RuntimeState,
    SensorDefinition,
    SystemEvent,
    Telemetry,
    TrainingJob,
    utcnow,
)


class TelemetryRepository:
    def __init__(self, s: Session):
        self.s = s

    def message_exists(self, device_id: str, boot_id: str, sequence_number: int) -> bool:
        stmt = (
            select(Telemetry.id)
            .where(
                Telemetry.device_id == device_id,
                Telemetry.boot_id == boot_id,
                Telemetry.sequence_number == sequence_number,
            )
            .limit(1)
        )
        return self.s.execute(stmt).first() is not None

    def add_many(self, rows: list[Telemetry]) -> None:
        self.s.add_all(rows)

    def window(
        self,
        measurement_key: str,
        start: datetime,
        end: datetime | None = None,
        valid_only: bool = True,
        limit: int = 20000,
    ) -> Sequence[Telemetry]:
        conds = [Telemetry.measurement_key == measurement_key, Telemetry.ts >= start]
        if end is not None:
            conds.append(Telemetry.ts <= end)
        if valid_only:
            conds.append(Telemetry.valid.is_(True))
        stmt = select(Telemetry).where(and_(*conds)).order_by(Telemetry.ts.asc()).limit(limit)
        return self.s.execute(stmt).scalars().all()

    def history(
        self,
        measurement_key: str | None,
        device_id: str | None,
        sensor_id: str | None,
        start: datetime | None,
        end: datetime | None,
        include_invalid: bool,
        limit: int,
    ) -> Sequence[Telemetry]:
        stmt: Select = select(Telemetry)
        if measurement_key:
            stmt = stmt.where(Telemetry.measurement_key == measurement_key)
        if device_id:
            stmt = stmt.where(Telemetry.device_id == device_id)
        if sensor_id:
            stmt = stmt.where(Telemetry.sensor_id == sensor_id)
        if start:
            stmt = stmt.where(Telemetry.ts >= start)
        if end:
            stmt = stmt.where(Telemetry.ts <= end)
        if not include_invalid:
            stmt = stmt.where(Telemetry.valid.is_(True))
        # newest first for the limit, then return ascending
        rows = self.s.execute(stmt.order_by(Telemetry.ts.desc()).limit(limit)).scalars().all()
        return list(reversed(rows))

    def latest_per_sensor(self) -> Sequence[Telemetry]:
        """Latest reading (valid or not) per sensor."""
        sub = (
            select(Telemetry.sensor_id, func.max(Telemetry.id).label("max_id"))
            .group_by(Telemetry.sensor_id)
            .subquery()
        )
        stmt = select(Telemetry).join(sub, Telemetry.id == sub.c.max_id)
        return self.s.execute(stmt).scalars().all()

    def latest_valid_per_sensor(self) -> Sequence[Telemetry]:
        sub = (
            select(Telemetry.sensor_id, func.max(Telemetry.id).label("max_id"))
            .where(Telemetry.valid.is_(True))
            .group_by(Telemetry.sensor_id)
            .subquery()
        )
        stmt = select(Telemetry).join(sub, Telemetry.id == sub.c.max_id)
        return self.s.execute(stmt).scalars().all()

    def count(self) -> int:
        return int(self.s.execute(select(func.count(Telemetry.id))).scalar_one())


class DeviceRepository:
    def __init__(self, s: Session):
        self.s = s

    def get(self, device_id: str) -> Device | None:
        return self.s.get(Device, device_id)

    def all(self) -> Sequence[Device]:
        return self.s.execute(select(Device).order_by(Device.device_id)).scalars().all()

    def upsert_definition(self, device_id: str, name: str, board: str, fw: str, simulated: bool) -> Device:
        d = self.get(device_id)
        if d is None:
            d = Device(device_id=device_id, name=name, board=board, firmware_version=fw, simulated=simulated)
            self.s.add(d)
        else:
            d.name, d.board, d.simulated = name, board, simulated
        return d

    def upsert_sensor(self, **fields) -> None:
        row = self.s.get(SensorDefinition, fields["sensor_id"])
        if row is None:
            self.s.add(SensorDefinition(**fields))
        else:
            for k, v in fields.items():
                setattr(row, k, v)


class AlertRepository:
    def __init__(self, s: Session):
        self.s = s

    def open_for(self, code: str, source: str) -> Alert | None:
        stmt = select(Alert).where(
            Alert.code == code, Alert.source == source, Alert.status.in_(("open", "acknowledged"))
        )
        return self.s.execute(stmt).scalars().first()

    def list(self, status: str | None, limit: int) -> Sequence[Alert]:
        stmt = select(Alert)
        if status == "active":
            stmt = stmt.where(Alert.status.in_(("open", "acknowledged")))
        elif status:
            stmt = stmt.where(Alert.status == status)
        return self.s.execute(stmt.order_by(Alert.opened_at.desc()).limit(limit)).scalars().all()

    def active_counts(self) -> dict[str, int]:
        stmt = (
            select(Alert.severity, func.count(Alert.id))
            .where(Alert.status.in_(("open", "acknowledged")))
            .group_by(Alert.severity)
        )
        return {sev: int(n) for sev, n in self.s.execute(stmt).all()}

    def active_codes(self) -> list[tuple[str, str]]:
        stmt = select(Alert.code, Alert.source).where(Alert.status.in_(("open", "acknowledged")))
        return [(c, s) for c, s in self.s.execute(stmt).all()]


class EventRepository:
    def __init__(self, s: Session):
        self.s = s

    def add_system(self, ev: SystemEvent) -> None:
        self.s.add(ev)

    def add_audit(self, ev: AuditEvent) -> None:
        self.s.add(ev)

    def search(
        self, q: str | None, kind: str | None, limit: int, before: datetime | None
    ) -> list[dict]:
        out: list[dict] = []
        like = f"%{q}%" if q else None
        if kind in (None, "", "system"):
            stmt = select(SystemEvent)
            if like:
                stmt = stmt.where(
                    or_(
                        SystemEvent.message.ilike(like),
                        SystemEvent.event_type.ilike(like),
                        SystemEvent.component.ilike(like),
                    )
                )
            if before:
                stmt = stmt.where(SystemEvent.timestamp < before)
            for e in self.s.execute(stmt.order_by(SystemEvent.timestamp.desc()).limit(limit)).scalars():
                out.append(
                    {
                        "kind": "system",
                        "id": f"sys-{e.id}",
                        "timestamp": e.timestamp,
                        "component": e.component,
                        "event_type": e.event_type,
                        "severity": e.severity,
                        "message": e.message,
                        "actor": None,
                        "details": e.details_json,
                    }
                )
        if kind in (None, "", "audit"):
            stmt = select(AuditEvent)
            if like:
                stmt = stmt.where(
                    or_(
                        AuditEvent.action.ilike(like),
                        AuditEvent.target.ilike(like),
                        AuditEvent.actor.ilike(like),
                    )
                )
            if before:
                stmt = stmt.where(AuditEvent.timestamp < before)
            for e in self.s.execute(stmt.order_by(AuditEvent.timestamp.desc()).limit(limit)).scalars():
                out.append(
                    {
                        "kind": "audit",
                        "id": f"aud-{e.id}",
                        "timestamp": e.timestamp,
                        "component": "operator",
                        "event_type": e.action,
                        "severity": "info",
                        "message": f"{e.actor}: {e.action} {e.target}",
                        "actor": e.actor,
                        "details": e.details_json,
                    }
                )
        out.sort(key=lambda r: r["timestamp"], reverse=True)
        return out[:limit]


class RuntimeRepository:
    def __init__(self, s: Session):
        self.s = s

    def get(self, key: str) -> dict | None:
        row = self.s.get(RuntimeState, key)
        return dict(row.value_json) if row else None

    def put(self, key: str, value: dict) -> None:
        row = self.s.get(RuntimeState, key)
        if row is None:
            self.s.add(RuntimeState(key=key, value_json=value, updated_at=utcnow()))
        else:
            row.value_json = value
            row.updated_at = utcnow()


class ControlRepository:
    def __init__(self, s: Session):
        self.s = s

    def proposal(self, pid: str) -> ControlProposal | None:
        return self.s.get(ControlProposal, pid)

    def command(self, cid: str) -> ActuatorEvent | None:
        return self.s.get(ActuatorEvent, cid)

    def proposals(self, status: str | None, limit: int) -> Sequence[ControlProposal]:
        stmt = select(ControlProposal)
        if status:
            stmt = stmt.where(ControlProposal.status == status)
        return self.s.execute(stmt.order_by(ControlProposal.created_at.desc()).limit(limit)).scalars().all()

    def commands(self, actuator_id: str | None, limit: int) -> Sequence[ActuatorEvent]:
        stmt = select(ActuatorEvent)
        if actuator_id:
            stmt = stmt.where(ActuatorEvent.actuator_id == actuator_id)
        return self.s.execute(stmt.order_by(ActuatorEvent.created_at.desc()).limit(limit)).scalars().all()

    def pending_for_device(self, device_id: str) -> Sequence[ActuatorEvent]:
        stmt = (
            select(ActuatorEvent)
            .where(ActuatorEvent.device_id == device_id, ActuatorEvent.result.in_(("pending", "sent")))
            .order_by(ActuatorEvent.created_at.asc())
        )
        return self.s.execute(stmt).scalars().all()

    def in_flight(self) -> Sequence[ActuatorEvent]:
        stmt = select(ActuatorEvent).where(ActuatorEvent.result.in_(("pending", "sent")))
        return self.s.execute(stmt).scalars().all()

    def cancel_open_proposals(self, note: str, actor: str) -> int:
        res = self.s.execute(
            update(ControlProposal)
            .where(ControlProposal.status.in_(("pending", "awaiting_approval")))
            .values(status="cancelled", decided_by=actor, decided_at=utcnow(), decision_note=note)
        )
        return int(res.rowcount or 0)

    def cancel_in_flight_commands(self, note: str) -> int:
        res = self.s.execute(
            update(ActuatorEvent)
            .where(
                ActuatorEvent.result.in_(("pending", "sent")),
                ActuatorEvent.command_type != "safe_state",
            )
            .values(result="cancelled", fault=note)
        )
        return int(res.rowcount or 0)


class PredictionRepository:
    def __init__(self, s: Session):
        self.s = s

    def add(self, p: Prediction) -> None:
        self.s.add(p)

    def recent(self, output_key: str | None, limit: int) -> Sequence[Prediction]:
        stmt = select(Prediction)
        if output_key:
            stmt = stmt.where(Prediction.output_key == output_key)
        return self.s.execute(stmt.order_by(Prediction.created_at.desc()).limit(limit)).scalars().all()


class ConfigRepository:
    def __init__(self, s: Session):
        self.s = s

    def active(self) -> ConfigVersion | None:
        stmt = select(ConfigVersion).where(ConfigVersion.active.is_(True)).order_by(ConfigVersion.id.desc())
        return self.s.execute(stmt).scalars().first()

    def last_from_source(self, source: str) -> ConfigVersion | None:
        stmt = select(ConfigVersion).where(ConfigVersion.source == source).order_by(ConfigVersion.id.desc())
        return self.s.execute(stmt).scalars().first()

    def by_hash(self, h: str) -> ConfigVersion | None:
        stmt = select(ConfigVersion).where(ConfigVersion.config_hash == h).order_by(ConfigVersion.id.desc())
        return self.s.execute(stmt).scalars().first()

    def activate(self, version: ConfigVersion) -> None:
        self.s.execute(update(ConfigVersion).values(active=False))
        version.active = True

    def list(self, limit: int = 50) -> Sequence[ConfigVersion]:
        return self.s.execute(select(ConfigVersion).order_by(ConfigVersion.id.desc()).limit(limit)).scalars().all()


class MLRepository:
    def __init__(self, s: Session):
        self.s = s

    def datasets(self) -> Sequence[Dataset]:
        return self.s.execute(select(Dataset).order_by(Dataset.created_at.desc())).scalars().all()

    def dataset(self, did: str) -> Dataset | None:
        return self.s.get(Dataset, did)

    def jobs(self, limit: int = 100) -> Sequence[TrainingJob]:
        return self.s.execute(select(TrainingJob).order_by(TrainingJob.created_at.desc()).limit(limit)).scalars().all()

    def job(self, jid: str) -> TrainingJob | None:
        return self.s.get(TrainingJob, jid)

    def models(self) -> Sequence[MLModel]:
        return self.s.execute(select(MLModel).order_by(MLModel.created_at.desc())).scalars().all()

    def model(self, mid: str) -> MLModel | None:
        return self.s.get(MLModel, mid)

    def next_model_version(self, name: str) -> int:
        current = self.s.execute(select(func.max(MLModel.version)).where(MLModel.name == name)).scalar()
        return int(current or 0) + 1

    def mark_interrupted_jobs(self) -> int:
        res = self.s.execute(
            update(TrainingJob)
            .where(TrainingJob.status.in_(("queued", "running")))
            .values(status="failed", error="interrupted by backend restart", finished_at=utcnow())
        )
        return int(res.rowcount or 0)
