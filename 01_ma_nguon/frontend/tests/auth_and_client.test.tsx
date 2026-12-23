import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import {
  apiDownloadBlob,
  apiRequest,
  broadcastAuthLogin,
  broadcastAuthLogout,
  invalidateLocalAuthSession,
  resetAuthClientState,
  subscribeAuthInvalidated,
} from "@/services/api/httpClient";
import { ErrorBoundary } from "@/components/ui/ErrorBoundary";

describe("HTTP Client HttpOnly Cookie Refresh & Auth Invalidation (M2)", () => {
  const originalFetch = globalThis.fetch;
  let store: Map<string, string>;

  beforeEach(() => {
    store = new Map<string, string>();
    const mockStorage = {
      getItem: (k: string) => store.get(k) ?? null,
      setItem: (k: string, v: string) => {
        store.set(k, String(v));
      },
      removeItem: (k: string) => {
        store.delete(k);
      },
      clear: () => {
        store.clear();
      },
      key: (i: number) => Array.from(store.keys())[i] ?? null,
      get length() {
        return store.size;
      },
    };
    Object.defineProperty(globalThis, "localStorage", { value: mockStorage, configurable: true, writable: true });
    Object.defineProperty(window, "localStorage", { value: mockStorage, configurable: true, writable: true });
    resetAuthClientState();
    vi.restoreAllMocks();
  });

  afterEach(() => {
    globalThis.fetch = originalFetch;
    resetAuthClientState();
  });

  it("sends credentials: include with zero auth tokens in localStorage and refreshes 401 transparently", async () => {
    const fetchMock = vi
      .fn()
      // 1st call: /auth/me -> 401
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ success: false, error: { code: "TOKEN_EXPIRED", message: "Expired" } }), {
          status: 401,
        })
      )
      // 2nd call: /auth/refresh -> 200 (cookies rotated server-side)
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            success: true,
            data: { token_type: "bearer", expires_in: 900 },
            meta: { request_id: "r1", timestamp: "2026-12-05T00:00:00Z" },
          }),
          { status: 200 }
        )
      )
      // 3rd call: retried /auth/me -> 200
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            success: true,
            data: { id: "u1", username: "mgr_kho", roles: ["WAREHOUSE_MANAGER"], permissions: [] },
            meta: { request_id: "r2", timestamp: "2026-12-05T00:00:00Z" },
          }),
          { status: 200 }
        )
      );

    globalThis.fetch = fetchMock as unknown as typeof fetch;

    const res = await apiRequest<{ username: string }>("/auth/me");
    expect(res.data.username).toBe("mgr_kho");
    expect(fetchMock).toHaveBeenCalledTimes(3);

    for (const call of fetchMock.mock.calls) {
      const init = call[1] as RequestInit;
      expect(init.credentials).toBe("include");
      const headers = new Headers(init.headers);
      expect(headers.get("Authorization")).toBeNull();
    }
    expect(store.has("wms_access_token")).toBe(false);
    expect(store.has("wms_refresh_token")).toBe(false);
  });

  it("serializes concurrent 401 responses into a single /auth/refresh request", async () => {
    let refreshCalls = 0;
    const fetchMock = vi.fn().mockImplementation(async (url: string) => {
      if (url.endsWith("/auth/refresh")) {
        refreshCalls += 1;
        await new Promise((r) => setTimeout(r, 15));
        return new Response(
          JSON.stringify({
            success: true,
            data: { token_type: "bearer" },
            meta: { request_id: "rf", timestamp: "2026-12-05T00:00:00Z" },
          }),
          { status: 200 }
        );
      }
      if (refreshCalls === 0) {
        return new Response(JSON.stringify({ success: false, error: { code: "TOKEN_EXPIRED", message: "Expired" } }), {
          status: 401,
        });
      }
      return new Response(
        JSON.stringify({
          success: true,
          data: { ok: true },
          meta: { request_id: "ok", timestamp: "2026-12-05T00:00:00Z" },
        }),
        { status: 200 }
      );
    });
    globalThis.fetch = fetchMock as unknown as typeof fetch;

    const [a, b, c] = await Promise.all([
      apiRequest<{ ok: boolean }>("/warehouses"),
      apiRequest<{ ok: boolean }>("/alerts/unread-count"),
      apiRequest<{ ok: boolean }>("/auth/me"),
    ]);

    expect(a.data.ok).toBe(true);
    expect(b.data.ok).toBe(true);
    expect(c.data.ok).toBe(true);
    expect(refreshCalls).toBe(1);
  });

  it("does not skip refresh/invalidation on a 401 immediately after login (no ghost auth)", async () => {
    broadcastAuthLogin();
    const invalidatedSpy = vi.fn();
    const unsub = subscribeAuthInvalidated(invalidatedSpy);

    const fetchMock = vi
      .fn()
      // 1st call: /warehouses -> 401 TOKEN_REVOKED right after login
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ success: false, error: { code: "TOKEN_REVOKED", message: "Revoked" } }), {
          status: 401,
        })
      )
      // 2nd call: /auth/refresh -> 401 (session revoked)
      .mockResolvedValueOnce(new Response("{}", { status: 401 }));
    globalThis.fetch = fetchMock as unknown as typeof fetch;

    await expect(apiRequest("/warehouses")).rejects.toThrow();
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(invalidatedSpy).toHaveBeenCalledTimes(1);
    expect(store.has("wms_auth_refreshed_at")).toBe(false);
    unsub();
  });

  it("invalidates auth immediately if retried request after refresh still returns 401", async () => {
    const invalidatedSpy = vi.fn();
    const unsub = subscribeAuthInvalidated(invalidatedSpy);

    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response("{}", { status: 401 }))
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            success: true,
            data: { token_type: "bearer" },
            meta: { request_id: "r1", timestamp: "2026-12-05T00:00:00Z" },
          }),
          { status: 200 }
        )
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ success: false, error: { code: "TOKEN_REVOKED", message: "Revoked" } }), {
          status: 401,
        })
      );
    globalThis.fetch = fetchMock as unknown as typeof fetch;

    await expect(apiRequest("/warehouses")).rejects.toThrow("Revoked");
    expect(fetchMock).toHaveBeenCalledTimes(3);
    expect(invalidatedSpy).toHaveBeenCalledTimes(1);
    expect(store.has("wms_auth_refreshed_at")).toBe(false);
    unsub();
  });

  it("does not attempt /auth/refresh when /auth/logout or /auth/logout-all returns 401", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response("{}", { status: 401 }));
    globalThis.fetch = fetchMock as unknown as typeof fetch;

    await expect(apiRequest("/auth/logout", { method: "POST", body: "{}" })).rejects.toThrow();
    await expect(apiRequest("/auth/logout-all", { method: "POST", body: "{}" })).rejects.toThrow();
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("notifies auth invalidation subscribers when refresh fails mid-session", async () => {
    const invalidatedSpy = vi.fn();
    const unsub = subscribeAuthInvalidated(invalidatedSpy);

    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response("{}", { status: 401 }))
      .mockResolvedValueOnce(new Response("{}", { status: 401 }));
    globalThis.fetch = fetchMock as unknown as typeof fetch;

    await expect(apiRequest("/warehouses")).rejects.toThrow();
    expect(invalidatedSpy).toHaveBeenCalledTimes(1);
    unsub();
  });

  it("retries blob downloads after refreshing an expired access cookie", async () => {
    const createObjectUrlSpy = vi.fn().mockReturnValue("blob:mock-url");
    const revokeObjectUrlSpy = vi.fn();
    Object.defineProperty(URL, "createObjectURL", { value: createObjectUrlSpy, writable: true });
    Object.defineProperty(URL, "revokeObjectURL", { value: revokeObjectUrlSpy, writable: true });

    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response("Unauthorized", { status: 401 }))
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            success: true,
            data: { token_type: "bearer" },
            meta: { request_id: "r1", timestamp: "2026-12-05T00:00:00Z" },
          }),
          { status: 200 }
        )
      )
      .mockResolvedValueOnce(new Response("PDF-BYTES", { status: 200 }));
    globalThis.fetch = fetchMock as unknown as typeof fetch;

    await apiDownloadBlob("/reports/inventory-summary?format=pdf", "report.pdf");
    expect(fetchMock).toHaveBeenCalledTimes(3);
    expect((fetchMock.mock.calls[0][1] as RequestInit).credentials).toBe("include");
    expect(createObjectUrlSpy).toHaveBeenCalledTimes(1);
    expect(revokeObjectUrlSpy).toHaveBeenCalledWith("blob:mock-url");
  });

  it("exposes logout broadcast and local invalidation helpers without touching token storage", () => {
    const invalidatedSpy = vi.fn();
    const unsub = subscribeAuthInvalidated(invalidatedSpy);
    expect(() => broadcastAuthLogout()).not.toThrow();
    invalidateLocalAuthSession();
    expect(invalidatedSpy).toHaveBeenCalledTimes(1);
    expect(store.size).toBe(0);
    unsub();
  });
});

describe("ErrorBoundary Component (M0)", () => {
  it("catches render crashes, displays Vietnamese fallback, and resets on retry", () => {
    const consoleSpy = vi.spyOn(console, "error").mockImplementation(() => {});
    let shouldThrow = true;

    const FlakyWidget: React.FC = () => {
      if (shouldThrow) throw new Error("WebGL context lost");
      return <div>Khôi phục thành công</div>;
    };

    render(
      <ErrorBoundary title="Lỗi Bản sao số 3D">
        <FlakyWidget />
      </ErrorBoundary>
    );

    expect(screen.getByRole("alert")).toBeInTheDocument();
    expect(screen.getByText("Lỗi Bản sao số 3D")).toBeInTheDocument();
    expect(screen.getByText("WebGL context lost")).toBeInTheDocument();

    shouldThrow = false;
    fireEvent.click(screen.getByText("Thử lại"));
    expect(screen.getByText("Khôi phục thành công")).toBeInTheDocument();

    consoleSpy.mockRestore();
  });
});
