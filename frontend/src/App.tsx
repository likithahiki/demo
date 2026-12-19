import { useState } from "react";
import { NavLink, Route, Routes } from "react-router-dom";
import { EmergencyStopButton } from "./components/EmergencyStop";
import { Icon, type IconName } from "./components/Icon";
import { ErrorBox } from "./components/States";
import { TokenBox } from "./components/TokenBox";
import { deviceTone, loopChip, shortAge, ageSeconds } from "./monitor/status";
import AnalyticsPage from "./pages/Analytics";
import ConfigPage from "./pages/Config";
import ControlPage from "./pages/Control";
import EventsPage from "./pages/Events";
import MonitorPage from "./pages/Monitor";
import OverviewPage from "./pages/Overview";
import SensorsPage from "./pages/Sensors";
import SimulatorPage from "./pages/Simulator";
import TrainingPage from "./pages/Training";
import TrendsPage from "./pages/Trends";
import { ApiError, get, post } from "./services/api";
import { usePoll } from "./services/usePoll";
import { SystemContext } from "./state/SystemContext";
import type { ProfileInfo, SystemStatus } from "./types";

const NAV: [string, string, IconName][] = [
  ["/", "Monitor", "monitor_heart"],
  ["/simulator", "Simulator", "animation"],
  ["/overview", "System health", "dashboard"],
  ["/sensors", "Sensors", "sensors"],
  ["/trends", "Trends", "show_chart"],
  ["/analytics", "Analytics", "analytics"],
  ["/training", "AI training", "model_training"],
  ["/control", "Control", "tune"],
  ["/config", "Configuration", "settings"],
  ["/events", "Event log", "receipt_long"],
];

export function ProfilePills({ s, onDone }: { s: SystemStatus; onDone: () => void }) {
  const [error, setError] = useState<string>();
  const active = s.profile;
  const list: ProfileInfo[] = [...(s.profile_presets ?? [])];
  if (active && !list.some((p) => p.profile_id === active.profile_id)) list.unshift(active);
  if (!list.length) return null;
  const select = async (p: ProfileInfo) => {
    if (p.profile_id === active?.profile_id) return;
    if (!window.confirm(`Switch the active experiment profile to "${p.name}"? Open proposals are cancelled and the change is recorded in the audit log.`)) return;
    setError(undefined);
    try { await post("/api/v1/config/profile", { profile_id: p.profile_id }); }
    catch (e) { setError((e as ApiError).message); }
    onDone();
  };
  return (
    <div className="col" style={{ gap: 2, alignItems: "center" }}>
      <nav aria-label="Experiment profiles" className="pills">
        {list.map((p) => (
          <button key={p.profile_id} type="button" className={`pill ${p.profile_id === active?.profile_id ? "active" : ""}`}
            aria-pressed={p.profile_id === active?.profile_id} disabled={list.length === 1} onClick={() => select(p)}>
            {p.name}
          </button>
        ))}
      </nav>
      {error && <span className="error small">{error}</span>}
    </div>
  );
}

function HeaderStatus({ s }: { s?: SystemStatus }) {
  const device = s ? Object.values(s.devices)[0] : undefined;
  const age = ageSeconds(device?.last_seen_at, s?.server_time);
  const tone = deviceTone(device);
  const loop = loopChip(s?.control);
  return (
    <div className="header-status">
      {device && (
        <span className="chip neutral" role="status" aria-label={`${device.display_name} ${device.status}`} title={device.display_name}>
          <span className={`dot ${tone}`} />
          <span className="mono">{device.simulated ? "VIRTUAL " : ""}MCU {device.status === "never_seen" ? "never seen" : `${shortAge(age)} ago`}</span>
        </span>
      )}
      <span className={`chip ${loop.tone}`} role="status" data-testid="loop-chip"><span className={`dot ${loop.tone}`} />{loop.text}</span>
    </div>
  );
}

export default function App() {
  const system = usePoll(() => get<SystemStatus>("/api/v1/system/status"), 2000);
  const s = system.data;
  const simulated = s?.data_sources.some((x) => x !== "live") || s?.demo_only;
  const deviceId = s ? Object.keys(s.devices)[0] : undefined;
  return (
    <SystemContext.Provider value={system}>
      <div className="app">
        <header className="app-header">
          <div className="inner">
            <div className="brand">
              <div className="brand-mark"><Icon name="biotech" className="lg" /></div>
              <div className="col" style={{ gap: 0 }}>
                <span className="brand-title">FluidLife Organ-on-Chip</span>
                <span className="brand-sub">Closed-loop microfluidic platform{deviceId ? ` · ${deviceId}` : ""}</span>
              </div>
            </div>
            {s && <ProfilePills s={s} onDone={system.refresh} />}
            <div className="row">
              <HeaderStatus s={s} />
              <EmergencyStopButton compact active={!!s?.control.estop} onDone={system.refresh} />
            </div>
          </div>
        </header>
        <nav className="app-nav" aria-label="Pages">
          <div className="inner">
            {NAV.map(([to, label, icon]) => (
              <NavLink key={to} to={to} end={to === "/"}><Icon name={icon} />{label}</NavLink>
            ))}
            <span className="spacer" />
            {s && !s.auth_enabled && <span className="chip warning" title="Set OOC_OPERATOR_TOKENS to require operator tokens">auth disabled</span>}
            <TokenBox authEnabled={!!s?.auth_enabled} />
          </div>
        </nav>
        <main className="main">
          <ErrorBox error={system.error} />
          {simulated && (
            <div className="strip sim" data-testid="sim-banner">
              <Icon name="science" />
              <span><strong>SIMULATED / DEMO DATA.</strong> {s?.simulation_disclaimer ?? "Not a biological measurement."} Targets
                and limits in this profile are placeholders.</span>
            </div>
          )}
          {s?.control.estop && (
            <div className="strip danger" role="alert"><Icon name="emergency_home" />
              <span>EMERGENCY STOP active ({s.control.estop.reason}, by {s.control.estop.by}). All actuation is blocked. Reset it on
                the Control page. A software E-stop does not replace a verified hardware safety mechanism.</span></div>
          )}
          {s?.control.fault && (
            <div className="strip danger" role="alert"><span>FAULT: {s.control.fault.reason}. Automatic actions are blocked until an operator resets the fault on the Control page.</span></div>
          )}
          <Routes>
            <Route path="/" element={<MonitorPage />} />
            <Route path="/simulator" element={<SimulatorPage />} />
            <Route path="/overview" element={<OverviewPage />} />
            <Route path="/sensors" element={<SensorsPage />} />
            <Route path="/trends" element={<TrendsPage />} />
            <Route path="/analytics" element={<AnalyticsPage />} />
            <Route path="/training" element={<TrainingPage />} />
            <Route path="/control" element={<ControlPage />} />
            <Route path="/config" element={<ConfigPage />} />
            <Route path="/events" element={<EventsPage />} />
          </Routes>
        </main>
      </div>
    </SystemContext.Provider>
  );
}
