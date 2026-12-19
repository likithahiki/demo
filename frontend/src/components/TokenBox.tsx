import { useState } from "react";
import { getToken, setToken } from "../services/api";

export function TokenBox({ authEnabled }: { authEnabled: boolean }) {
  const [value, setValue] = useState(getToken());
  const [open, setOpen] = useState(false);
  if (!authEnabled && !getToken()) return null;
  return open ? (
    <span className="row">
      <input type="password" placeholder="operator token" value={value} onChange={(e) => setValue(e.target.value)} />
      <button onClick={() => { setToken(value); setOpen(false); }}>Save</button>
    </span>
  ) : (
    <button onClick={() => setOpen(true)}>{getToken() ? "Operator token ✓" : "Set operator token"}</button>
  );
}
