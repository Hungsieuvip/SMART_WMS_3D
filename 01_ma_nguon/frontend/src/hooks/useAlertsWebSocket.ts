import { useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { ApiClientError, apiRequest, subscribeAuthInvalidated } from "@/services/api/httpClient";
import { FEATURE_FLAGS } from "@/config/featureFlags";
import { useToast } from "@/context/ToastContext";
import type { WsStatus } from "./useWarehouseWebSocket";

interface AlertWsFrame {
  event?: string;
  timestamp?: string;
  payload?: {
    type?: string;
    severity?: string;
    title?: string;
    subject?: string;
    message?: string;
    alert_code?: string;
  };
}

export function useAlertsWebSocket(enabled: boolean): {
  status: WsStatus;
  lastAlertAt: string | null;
} {
  const qc = useQueryClient();
  const { toast } = useToast();
  const [status, setStatus] = useState<WsStatus>("disconnected");
  const [lastAlertAt, setLastAlertAt] = useState<string | null>(null);
  const retryRef = useRef(0);
  const toastRef = useRef(toast);
  toastRef.current = toast;

  useEffect(() => {
    if (!enabled) {
      setStatus("disconnected");
      return;
    }

    let ws: WebSocket | null = null;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
    let pingTimer: ReturnType<typeof setInterval> | null = null;
    let disposed = false;

    const clearPing = () => {
      if (pingTimer) {
        clearInterval(pingTimer);
        pingTimer = null;
      }
    };

    const stopAll = () => {
      disposed = true;
      clearPing();
      if (reconnectTimer) {
        clearTimeout(reconnectTimer);
        reconnectTimer = null;
      }
      ws?.close();
      setStatus("disconnected");
    };

    const unsubInvalid = subscribeAuthInvalidated(stopAll);

    const scheduleReconnect = () => {
      if (disposed) return;
      setStatus("disconnected");
      const delay = Math.min(1500 * 2 ** retryRef.current, 20_000);
      retryRef.current += 1;
      reconnectTimer = setTimeout(() => {
        void connect();
      }, delay);
    };

    const connect = async () => {
      if (disposed) return;
      setStatus("connecting");
      let ticket: string;
      try {
        const res = await apiRequest<{ ticket: string; expires_in: number }>("/auth/ws-ticket", {
          method: "POST",
          body: JSON.stringify({ channel: "alerts" }),
        });
        ticket = res.data.ticket;
      } catch (err) {
        if (err instanceof ApiClientError && (err.status === 401 || err.status === 403)) {
          setStatus("disconnected");
          return;
        }
        scheduleReconnect();
        return;
      }
      if (disposed) return;

      const proto = window.location.protocol === "https:" ? "wss" : "ws";
      const url = `${proto}://${window.location.host}/ws/alerts?ticket=${encodeURIComponent(ticket)}`;
      ws = new WebSocket(url);

      ws.onopen = () => {
        retryRef.current = 0;
        setStatus("connected");
        clearPing();
        pingTimer = setInterval(() => {
          if (ws && ws.readyState === WebSocket.OPEN) {
            ws.send("ping");
          }
        }, 25_000);
      };

      ws.onmessage = (evt) => {
        try {
          const msg = JSON.parse(evt.data) as AlertWsFrame;
          if (msg.event === "PONG") return;
          setLastAlertAt(msg.timestamp ?? new Date().toISOString());

          // Keep header bell, NotificationsPage (and optional approvals/SLA when enabled) synchronized
          void qc.invalidateQueries({ queryKey: ["alerts"] });
          void qc.invalidateQueries({ queryKey: ["header-open-alerts"] });
          void qc.invalidateQueries({ queryKey: ["alerts-unread-count"] });
          if (FEATURE_FLAGS.FEATURE_WORKFLOWS) {
            void qc.invalidateQueries({ queryKey: ["approvals-pending"] });
            void qc.invalidateQueries({ queryKey: ["sla-dashboard"] });
          }

          const p = msg.payload;
          if (!p) return;
          const sev = (p.severity ?? "").toUpperCase();
          const heading = p.title || p.subject;
          if (heading && (sev === "CRITICAL" || sev === "HIGH")) {
            toastRef.current(sev === "CRITICAL" ? "error" : "warning", heading, p.message);
          } else if (FEATURE_FLAGS.FEATURE_WORKFLOWS && p.type === "WORKFLOW_NOTIFICATION" && p.subject) {
            toastRef.current("info", p.subject, p.message);
          }
        } catch {
          // ignore malformed frames
        }
      };

      ws.onclose = (evt) => {
        clearPing();
        if (evt.code === 4401 || evt.code === 4403) {
          setStatus("disconnected");
          return;
        }
        scheduleReconnect();
      };

      ws.onerror = () => {
        ws?.close();
      };
    };

    void connect();
    return () => {
      unsubInvalid();
      stopAll();
    };
  }, [enabled, qc]);

  return { status, lastAlertAt };
}
