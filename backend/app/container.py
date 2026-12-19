"""Builds and wires all services; runs the background analytics/control loop."""

from __future__ import annotations

import logging
import threading
import time

from app.config.settings import Settings
from app.database.base import Database
from app.ingestion.service import IngestionService
from app.services.alerts import AlertService
from app.services.analytics_service import AnalyticsService
from app.services.config_manager import ConfigManager
from app.services.control_service import ControlService
from app.services.events import EventRecorder
from app.services.ml_service import MLService
from app.services.runtime import RuntimeStore

log = logging.getLogger("ooc.container")


class Container:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.started_at = time.time()
        self.db = Database(settings.database_url)
        self.events = EventRecorder(self.db)
        self.alerts = AlertService(self.db, self.events)
        self.runtime = RuntimeStore(self.db)
        self.config_manager = ConfigManager(self.db, self.events, settings.config_path)
        provider = lambda: self.config_manager.config  # noqa: E731
        self.ingestion = IngestionService(self.db, provider, self.events, self.alerts, settings.max_clock_skew_s)
        self.analytics = AnalyticsService(self.db, provider, self.alerts, self.events)
        self.control = ControlService(self.db, provider, self.runtime, self.analytics, self.alerts, self.events)
        self.control._config_version_provider = lambda: self.config_manager.version_id
        self.ml = MLService(self.db, self.events, settings.data_path, settings.max_upload_mb,
                            settings.max_extracted_mb, settings.max_archive_members)
        self.config_manager.on_change(self.control.on_config_change)
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        self.loop_errors = 0
        self.last_loop_at: dict[str, float] = {}

    def startup(self) -> None:
        if self.settings.auto_migrate:
            self.db.upgrade()
        self.config_manager.load_initial()
        self.control.start()
        self.ml.start()
        self.events.system("backend", "startup", "Backend started",
                           details={"config": self.config_manager.config.config_name,
                                    "mode": self.config_manager.config.operating_mode})
        if self.settings.background_services:
            self._spawn("analytics", lambda: self.config_manager.config.analytics.interval_s, self.analytics.tick)
            self._spawn("control", lambda: self.config_manager.config.control.loop_interval_s, self.control.tick)

    def _spawn(self, name: str, interval, fn) -> None:
        def run() -> None:
            while not self._stop.is_set():
                try:
                    fn()
                    self.last_loop_at[name] = time.time()
                except Exception:
                    self.loop_errors += 1
                    log.exception(f"{name} loop iteration failed", extra={"component": name})
                self._stop.wait(max(0.2, float(interval())))

        t = threading.Thread(target=run, name=f"loop-{name}", daemon=True)
        t.start()
        self._threads.append(t)

    def shutdown(self) -> None:
        self._stop.set()
        for t in self._threads:
            t.join(timeout=5)
        self.ml.shutdown()
        try:
            self.events.system("backend", "shutdown", "Backend stopped")
        except Exception:
            pass
        self.db.dispose()
