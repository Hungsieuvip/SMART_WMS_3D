import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { render, screen, waitFor } from "@testing-library/react";
import { NotificationPanel } from "@/components/shell/NotificationPanel";

const toastSpy = vi.fn();

vi.mock("@/context/AuthContext", () => ({
  useAuth: () => ({
    hasPermission: () => true,
    user: { id: "u-1", username: "admin_sys", full_name: "Admin", roles: ["SUPER_ADMIN"], permissions: [] },
  }),
}));

vi.mock("@/context/ToastContext", () => ({
  useToast: () => ({ toast: toastSpy }),
}));

class MockWebSocket {
  static OPEN = 1;
  static instances: MockWebSocket[] = [];
  readyState = MockWebSocket.OPEN;
  url: string;
  onopen: (() => void) | null = null;
  onmessage: ((e: { data: string }) => void) | null = null;
  onclose: (() => void) | null = null;
  onerror: (() => void) | null = null;
  sent: string[] = [];

  constructor(url: string) {
    this.url = url;
    MockWebSocket.instances.push(this);
    queueMicrotask(() => this.onopen?.());
  }

  send(msg: string) {
    this.sent.push(msg);
  }

  close() {
    this.readyState = 3;
  }
}

describe("useAlertsWebSocket & NotificationPanel (Live WS /ws/alerts)", () => {
  const origFetch = globalThis.fetch;
  const origWS = globalThis.WebSocket;

  beforeEach(() => {
    MockWebSocket.instances = [];
    toastSpy.mockReset();
    const store = new Map<string, string>([["wms_access_token", "fake-jwt"]]);
    const mockStorage = {
      getItem: (k: string) => store.get(k) ?? null,
      setItem: (k: string, v: string) => store.set(k, String(v)),
      removeItem: (k: string) => store.delete(k),
      clear: () => store.clear(),
      key: (i: number) => Array.from(store.keys())[i] ?? null,
      get length() {
        return store.size;
      },
    };
    Object.defineProperty(globalThis, "localStorage", { value: mockStorage, configurable: true, writable: true });
    Object.defineProperty(window, "localStorage", { value: mockStorage, configurable: true, writable: true });
    Object.defineProperty(globalThis, "WebSocket", { value: MockWebSocket, configurable: true, writable: true });
  });

  afterEach(() => {
    globalThis.fetch = origFetch;
    Object.defineProperty(globalThis, "WebSocket", { value: origWS, configurable: true, writable: true });
  });

  it("connects to /ws/alerts using short-lived ticket, displays unread count & pops toast on CRITICAL alert", async () => {
    globalThis.fetch = vi.fn().mockImplementation(async (url: string) => {
      const ok = (data: unknown) =>
        new Response(JSON.stringify({ success: true, data, meta: { request_id: "r1", timestamp: "2026-12-08T00:00:00Z" } }), {
          status: 200,
        });
      if (url.includes("/auth/ws-ticket")) {
        return ok({ ticket: "alerts-ticket-xyz", expires_in: 30 });
      }
      if (url.includes("/alerts/unread-count")) {
        return ok({ unread_count: 3, open_count: 4 });
      }
      if (url.includes("/alerts")) {
        return ok([]);
      }
      return ok({});
    }) as typeof fetch;

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const invalidateSpy = vi.spyOn(qc, "invalidateQueries");

    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <NotificationPanel />
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => expect(screen.getByText("3")).toBeTruthy());
    await waitFor(() => expect(MockWebSocket.instances.length).toBe(1));
    expect(MockWebSocket.instances[0].url).toContain("/ws/alerts?ticket=alerts-ticket-xyz");

    // Simulate incoming CRITICAL alert frame from server PG LISTEN/NOTIFY
    MockWebSocket.instances[0].onmessage?.({
      data: JSON.stringify({
        event: "ALERT_CREATED",
        timestamp: "2026-12-08T02:00:00Z",
        payload: {
          severity: "CRITICAL",
          title: "SLA Vi phạm: Thu hồi lô khẩn cấp",
          message: "RCL-001 đã quá hạn 60 phút",
        },
      }),
    });

    await waitFor(() =>
      expect(toastSpy).toHaveBeenCalledWith(
        "error",
        "SLA Vi phạm: Thu hồi lô khẩn cấp",
        "RCL-001 đã quá hạn 60 phút"
      )
    );
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ["alerts"] });
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ["header-open-alerts"] });
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ["alerts-unread-count"] });
    // Workflows flag defaults to false -> workflow/SLA queries are not unnecessarily invalidated
    expect(invalidateSpy).not.toHaveBeenCalledWith({ queryKey: ["approvals-pending"] });
    expect(invalidateSpy).not.toHaveBeenCalledWith({ queryKey: ["sla-dashboard"] });
  });
});

