/** Thin API client. The operator token (if auth is enabled) is kept in localStorage. */

export class ApiError extends Error {
  status: number;
  violations: string[];
  constructor(status: number, message: string, violations: string[] = []) {
    super(message);
    this.status = status;
    this.violations = violations;
  }
}

const TOKEN_KEY = "ooc_operator_token";
export const getToken = () => localStorage.getItem(TOKEN_KEY) ?? "";
export const setToken = (t: string) => (t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY));

function headers(json: boolean): HeadersInit {
  const h: Record<string, string> = {};
  if (json) h["Content-Type"] = "application/json";
  const t = getToken();
  if (t) h["Authorization"] = `Bearer ${t}`;
  return h;
}

async function handle<T>(r: Response): Promise<T> {
  if (r.ok) return (await r.json()) as T;
  let message = `${r.status} ${r.statusText}`;
  let violations: string[] = [];
  try {
    const body = await r.json();
    const d = body.detail ?? body;
    if (typeof d === "string") message = d;
    else if (d?.message) {
      message = d.message;
      violations = d.violations ?? [];
    } else if (Array.isArray(d)) message = d.map((e: { msg?: string }) => e.msg).join("; ");
    else if (body.errors) message = body.errors.map((e: { loc: string; msg: string }) => `${e.loc}: ${e.msg}`).join("; ");
  } catch {
    /* not JSON */
  }
  throw new ApiError(r.status, message, violations);
}

export async function get<T>(path: string, params?: Record<string, string | number | boolean | undefined | null>) {
  const q = new URLSearchParams();
  Object.entries(params ?? {}).forEach(([k, v]) => v !== undefined && v !== null && v !== "" && q.set(k, String(v)));
  const url = q.toString() ? `${path}?${q}` : path;
  return handle<T>(await fetch(url, { headers: headers(false) }));
}

export async function post<T>(path: string, body?: unknown) {
  return handle<T>(
    await fetch(path, { method: "POST", headers: headers(true), body: body === undefined ? undefined : JSON.stringify(body) }),
  );
}

export async function del<T>(path: string) {
  return handle<T>(await fetch(path, { method: "DELETE", headers: headers(false) }));
}

/** Multipart upload with progress (XHR, because fetch has no upload progress). */
export function upload<T>(path: string, form: FormData, onProgress?: (fraction: number) => void): Promise<T> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", path);
    const t = getToken();
    if (t) xhr.setRequestHeader("Authorization", `Bearer ${t}`);
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress?.(e.loaded / e.total);
    xhr.onload = () => {
      let body: any = null;
      try {
        body = JSON.parse(xhr.responseText);
      } catch {
        /* ignore */
      }
      if (xhr.status >= 200 && xhr.status < 300) resolve(body as T);
      else reject(new ApiError(xhr.status, body?.detail ?? xhr.statusText));
    };
    xhr.onerror = () => reject(new ApiError(0, "network error during upload"));
    xhr.send(form);
  });
}
