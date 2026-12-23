import { useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { ApiClientError, apiRequest, subscribeAuthInvalidated } from "@/services/api/httpClient";

export type WsStatus = "connected" | "connecting" | "disconnected";

export function useWarehouseWebSocket(
  warehouseId: string | undefined,
  enabled = true
): {
  status: WsStatus;
  lastEvent: string | null;
  lastSequence: number;
} {
  const qc = useQueryClient();
  const [status, setStatus] = useState<WsStatus>("disconnected");
  const [lastEvent, setLastEvent] = useState<string | null>(null);
  const [lastSequence, setLastSequence] = useState<number>(0);
  const retryRef = useRef(0);

  useEffect(() => {
    if (!warehouseId || !enabled) {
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
      const delay = Math.min(1000 * 2 ** retryRef.current, 15000);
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
        // Request a fresh short-lived (30s) channel-scoped ticket; apiRequest auto-refreshes expired JWT cookies
        const res = await apiRequest<{ ticket: string; expires_in: number }>("/auth/ws-ticket", {
          method: "POST",
          body: JSON.stringify({ channel: `warehouse:${warehouseId}` }),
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
      const url = `${proto}://${window.location.host}/ws/warehouse/${warehouseId}?ticket=${encodeURIComponent(ticket)}`;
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
          const msg = JSON.parse(evt.data) as { event?: string; sequence?: number };
          if (msg.event === "PONG") return;
          if (msg.event) setLastEvent(msg.event);
          if (typeof msg.sequence === "number") setLastSequence(msg.sequence);
          // Resync authoritative state directly from PostgreSQL API (BR-16)
          void qc.invalidateQueries({ queryKey: ["digital-twin-scene", warehouseId] });
        } catch {
          // ignore non-json frames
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
  }, [warehouseId, enabled, qc]);

  return { status, lastEvent, lastSequence };
}
