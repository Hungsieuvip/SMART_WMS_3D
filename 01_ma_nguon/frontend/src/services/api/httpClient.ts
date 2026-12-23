import type { ApiErrorBody, ApiResponse } from "@/types/api";

const API_BASE = "/api/v1";
const AUTH_CHANNEL_NAME = "wms_auth_sync";
const AUTH_LOCK_NAME = "wms_auth_refresh";
// Non-sensitive numeric epoch timestamp (zero tokens/secrets) used to bridge
// navigator.locks handoff and BroadcastChannel macrotask delivery across tabs.
const REFRESH_TS_KEY = "wms_auth_refreshed_at";

export class ApiClientError extends Error {
  status: number;
  code: string;
  details: Array<{ field?: string; issue?: string }>;

  constructor(
    status: number,
    code: string,
    message: string,
    details: Array<{ field?: string; issue?: string }> = []
  ) {
    super(message);
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

type AuthSyncMessage =
  | { type: "LOGIN" }
  | { type: "AUTH_REFRESHED"; ts: number }
  | { type: "LOGOUT" };

const invalidatedListeners = new Set<() => void>();
const loginSyncListeners = new Set<() => void>();
let authChannel: BroadcastChannel | null = null;
let lastRefreshedAt = 0;
let refreshSeq = 0;
let refreshPromise: Promise<boolean> | null = null;

function readStoredRefreshedAt(): number {
  try {
    if (typeof window === "undefined" || !window.localStorage) return 0;
    const raw = window.localStorage.getItem(REFRESH_TS_KEY);
    if (!raw) return 0;
    const parsed = Number(raw);
    return Number.isFinite(parsed) && parsed > 0 ? parsed : 0;
  } catch {
    return 0;
  }
}

function getEffectiveLastRefreshedAt(): number {
  return Math.max(lastRefreshedAt, readStoredRefreshedAt());
}

function recordRefreshedAt(ts: number): void {
  lastRefreshedAt = Math.max(lastRefreshedAt, ts);
  try {
    if (typeof window !== "undefined" && window.localStorage) {
      window.localStorage.setItem(REFRESH_TS_KEY, String(lastRefreshedAt));
    }
  } catch {
    // ignore storage errors
  }
}

function clearRefreshedAt(): void {
  lastRefreshedAt = 0;
  try {
    if (typeof window !== "undefined" && window.localStorage) {
      window.localStorage.removeItem(REFRESH_TS_KEY);
    }
  } catch {
    // ignore storage errors
  }
}

function getAuthChannel(): BroadcastChannel | null {
  if (typeof window === "undefined" || typeof BroadcastChannel === "undefined") {
    return null;
  }
  if (!authChannel) {
    authChannel = new BroadcastChannel(AUTH_CHANNEL_NAME);
    authChannel.onmessage = (evt: MessageEvent<AuthSyncMessage>) => {
      const msg = evt.data;
      if (msg?.type === "LOGOUT") {
        clearRefreshedAt();
        notifyAuthInvalidated();
      } else if (msg?.type === "AUTH_REFRESHED" && typeof msg.ts === "number") {
        recordRefreshedAt(msg.ts);
      } else if (msg?.type === "LOGIN") {
        notifyAuthLoginSync();
      }
    };
  }
  return authChannel;
}

if (typeof window !== "undefined") {
  getAuthChannel();
}

export function subscribeAuthInvalidated(listener: () => void): () => void {
  invalidatedListeners.add(listener);
  return () => {
    invalidatedListeners.delete(listener);
  };
}

export function subscribeAuthLoginSync(listener: () => void): () => void {
  loginSyncListeners.add(listener);
  return () => {
    loginSyncListeners.delete(listener);
  };
}

function notifyAuthInvalidated(): void {
  for (const listener of invalidatedListeners) {
    try {
      listener();
    } catch {
      // keep notifying other listeners
    }
  }
}

function notifyAuthLoginSync(): void {
  for (const listener of loginSyncListeners) {
    try {
      listener();
    } catch {
      // keep notifying other listeners
    }
  }
}

export function broadcastAuthLogin(): void {
  clearRefreshedAt();
  getAuthChannel()?.postMessage({ type: "LOGIN" } satisfies AuthSyncMessage);
}

export function broadcastAuthLogout(): void {
  clearRefreshedAt();
  getAuthChannel()?.postMessage({ type: "LOGOUT" } satisfies AuthSyncMessage);
}

export function invalidateLocalAuthSession(): void {
  clearRefreshedAt();
  getAuthChannel()?.postMessage({ type: "LOGOUT" } satisfies AuthSyncMessage);
  notifyAuthInvalidated();
}

/** Test-only helper to reset in-memory refresh state between isolated tests. */
export function resetAuthClientState(): void {
  clearRefreshedAt();
  refreshSeq = 0;
  refreshPromise = null;
}

async function runWithRefreshLock<T>(fn: () => Promise<T>): Promise<T> {
  if (typeof navigator !== "undefined" && navigator.locks && typeof navigator.locks.request === "function") {
    return navigator.locks.request(AUTH_LOCK_NAME, fn);
  }
  return fn();
}

async function executeRefresh(attemptStartedAt: number, attemptSeq: number): Promise<boolean> {
  return runWithRefreshLock(async () => {
    // Only skip if another in-tab or cross-tab refresh completed strictly AFTER this request started.
    if (refreshSeq > attemptSeq || getEffectiveLastRefreshedAt() > attemptStartedAt) {
      return true;
    }

    try {
      const res = await fetch(`${API_BASE}/auth/refresh`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({}),
      });
      if (!res.ok) {
        clearRefreshedAt();
        notifyAuthInvalidated();
        return false;
      }
      const now = Date.now();
      refreshSeq += 1;
      recordRefreshedAt(now);
      getAuthChannel()?.postMessage({ type: "AUTH_REFRESHED", ts: now } satisfies AuthSyncMessage);
      return true;
    } catch {
      clearRefreshedAt();
      notifyAuthInvalidated();
      return false;
    }
  });
}

async function tryRefreshToken(attemptStartedAt: number, attemptSeq: number): Promise<boolean> {
  if (refreshSeq > attemptSeq || getEffectiveLastRefreshedAt() > attemptStartedAt) {
    return true;
  }

  if (!refreshPromise) {
    refreshPromise = executeRefresh(attemptStartedAt, attemptSeq).finally(() => {
      refreshPromise = null;
    });
  }
  return refreshPromise;
}

function isNonRefreshableAuthPath(path: string): boolean {
  const clean = path.split("?")[0];
  return (
    clean === "/auth/login" ||
    clean === "/auth/refresh" ||
    clean === "/auth/logout" ||
    clean === "/auth/logout-all" ||
    clean === "/auth/forgot-password" ||
    clean === "/auth/reset-password" ||
    clean === "/auth/reset-password/validate"
  );
}

export async function apiRequest<T>(
  path: string,
  options: RequestInit = {},
  retry = true
): Promise<ApiResponse<T>> {
  const headers = new Headers(options.headers);
  if (!headers.has("Content-Type") && !(options.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }

  const attemptStartedAt = Date.now();
  const attemptSeq = refreshSeq;
  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    credentials: "include",
    headers,
  });

  // Allow refresh on /auth/me, /auth/ws-ticket, and protected APIs; skip public & logout auth endpoints
  if (res.status === 401 && !isNonRefreshableAuthPath(path)) {
    if (retry) {
      const refreshed = await tryRefreshToken(attemptStartedAt, attemptSeq);
      if (refreshed) {
        return apiRequest<T>(path, options, false);
      }
    } else {
      // Retry still got 401 (e.g. session revoked or user deactivated mid-flight): drop local auth state immediately.
      clearRefreshedAt();
      notifyAuthInvalidated();
    }
  }

  if (!res.ok) {
    let errBody: ApiErrorBody | null = null;
    try {
      errBody = (await res.json()) as ApiErrorBody;
    } catch {
      // non-json error
    }
    throw new ApiClientError(
      res.status,
      errBody?.error?.code ?? "HTTP_ERROR",
      errBody?.error?.message ?? `Lỗi HTTP ${res.status}`,
      errBody?.error?.details ?? []
    );
  }

  return (await res.json()) as ApiResponse<T>;
}

async function fetchAuthorizedBlob(path: string, retry = true): Promise<Response> {
  const attemptStartedAt = Date.now();
  const attemptSeq = refreshSeq;
  const res = await fetch(`${API_BASE}${path}`, {
    credentials: "include",
  });
  if (res.status === 401) {
    if (retry) {
      const refreshed = await tryRefreshToken(attemptStartedAt, attemptSeq);
      if (refreshed) {
        return fetchAuthorizedBlob(path, false);
      }
    } else {
      clearRefreshedAt();
      notifyAuthInvalidated();
    }
  }
  return res;
}

export async function apiDownloadBlob(path: string, filename: string): Promise<void> {
  const res = await fetchAuthorizedBlob(path);
  if (!res.ok) {
    throw new ApiClientError(res.status, "EXPORT_FAILED", `Không thể tải tệp (${res.status}).`);
  }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export async function apiFetchBlobUrl(path: string): Promise<string> {
  const res = await fetchAuthorizedBlob(path);
  if (!res.ok) {
    throw new ApiClientError(res.status, "BLOB_FAILED", `Không thể tải tài nguyên (${res.status}).`);
  }
  const blob = await res.blob();
  return URL.createObjectURL(blob);
}
