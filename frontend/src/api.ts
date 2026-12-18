const API_BASE = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

let accessToken: string | null = null;
let refreshInFlight: Promise<string | null> | null = null;
export const setAccessToken = (token: string | null) => { accessToken = token; };
function expireSession() {
  setAccessToken(null);
  window.dispatchEvent(new Event("auth:expired"));
}
function responseError(detail: unknown, status: number): string {
  const body = detail && typeof detail === "object" ? detail as { detail?: unknown } : {};
  if (typeof body.detail === "string") return body.detail;
  const detailBody = body.detail && typeof body.detail === "object"
    ? body.detail as { message?: unknown; quality?: unknown }
    : {};
  if (typeof detailBody.message === "string") return `${detailBody.message}: ${JSON.stringify(detailBody.quality ?? {})}`;
  return `Request failed (${status})`;
}
async function refreshAccessToken(): Promise<string | null> {
  if (!refreshInFlight) {
    refreshInFlight = fetch(`${API_BASE}/api/auth/refresh`, { method: "POST", credentials: "include" })
      .then(async response => {
        if (!response.ok) return null;
        const data = await response.json() as { access_token: string };
        setAccessToken(data.access_token);
        return data.access_token;
      })
      .finally(() => { refreshInFlight = null; });
  }
  return refreshInFlight;
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`);
  if (init.body && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");
  let response = await fetch(`${API_BASE}${path}`, { ...init, headers, credentials: "include" });
  if (response.status === 401 && path !== "/api/auth/refresh" && path !== "/api/auth/login") {
    const token = await refreshAccessToken();
    if (token) {
      headers.set("Authorization", `Bearer ${token}`);
      response = await fetch(`${API_BASE}${path}`, { ...init, headers, credentials: "include" });
      if (response.status === 401) expireSession();
    } else {
      expireSession();
    }
  }
  if (!response.ok) {
    const detail = await response.json().catch(() => null);
    throw new Error(responseError(detail, response.status));
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export async function downloadFile(path: string, filename: string): Promise<void> {
  const headers = new Headers();
  if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`);
  let response = await fetch(`${API_BASE}${path}`, { headers, credentials: "include" });
  if (response.status === 401) {
    const token = await refreshAccessToken();
    if (token) {
      headers.set("Authorization", `Bearer ${token}`);
      response = await fetch(`${API_BASE}${path}`, { headers, credentials: "include" });
      if (response.status === 401) expireSession();
    } else {
      expireSession();
    }
  }
  if (!response.ok) {
    const detail = await response.json().catch(() => null);
    throw new Error(responseError(detail, response.status).replace("Request failed", "Download failed"));
  }
  const objectUrl = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = objectUrl;
  link.download = filename;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1_000);
}

export const API_BASE_URL = API_BASE;
