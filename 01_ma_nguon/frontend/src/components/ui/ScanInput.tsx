import React, { useEffect, useRef, useState } from "react";
import { Camera, CheckCircle2, QrCode, ScanLine, X, XCircle } from "lucide-react";
import { apiRequest, ApiClientError } from "@/services/api/httpClient";
import { Modal } from "@/components/ui/Primitives";

export interface ScanResolveResult {
  scanned_code: string;
  entity_type: "PRODUCT" | "BATCH" | "BIN" | "UNKNOWN";
  entity_id: string | null;
  signature_valid: boolean | null;
  entity: Record<string, unknown> | null;
  message: string;
}

export function playScanBeep(kind: "ok" | "err"): void {
  try {
    if (typeof window === "undefined") return;
    const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = kind === "ok" ? "sine" : "sawtooth";
    osc.frequency.value = kind === "ok" ? 880 : 220;
    gain.gain.value = 0.08;
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start();
    osc.stop(ctx.currentTime + (kind === "ok" ? 0.09 : 0.22));
  } catch {
    // AudioContext unavailable or blocked
  }
}

interface ScanInputProps {
  value: string;
  onChange: (value: string, deviceType?: "WEB_WEDGE" | "MOBILE_CAMERA") => void;
  onResolved?: (result: ScanResolveResult, deviceType: "WEB_WEDGE" | "MOBILE_CAMERA") => void;
  warehouseId?: string;
  expectedType?: "PRODUCT" | "BATCH" | "BIN";
  placeholder?: string;
  label?: string;
  autoResolve?: boolean;
  disabled?: boolean;
  className?: string;
}

export const ScanInput: React.FC<ScanInputProps> = ({
  value,
  onChange,
  onResolved,
  warehouseId,
  expectedType,
  placeholder = "Quét mã Barcode / QR (hoặc nhập rồi nhấn Enter)...",
  label,
  autoResolve = true,
  disabled = false,
  className = "",
}) => {
  const [resolving, setResolving] = useState(false);
  const [status, setStatus] = useState<{ ok: boolean; text: string } | null>(null);
  const [cameraOpen, setCameraOpen] = useState(false);
  const [cameraError, setCameraError] = useState<string | null>(null);
  const videoRef = useRef<HTMLVideoElement | null>(null);

  const runResolve = async (code: string, device: "WEB_WEDGE" | "MOBILE_CAMERA") => {
    const trimmed = code.trim();
    if (!trimmed) {
      setStatus(null);
      return;
    }
    if (!autoResolve) {
      onChange(trimmed, device);
      return;
    }
    setResolving(true);
    try {
      const res = await apiRequest<ScanResolveResult>("/scan/resolve", {
        method: "POST",
        body: JSON.stringify({ code: trimmed, warehouse_id: warehouseId || null }),
      });
      const r = res.data;
      const typeOk = !expectedType || r.entity_type === expectedType;
      const sigOk = r.signature_valid !== false;
      const ok = r.entity_type !== "UNKNOWN" && typeOk && sigOk;
      setStatus({
        ok,
        text: ok
          ? r.message
          : !sigOk
            ? "Chữ ký QR không hợp lệ!"
            : expectedType && r.entity_type !== "UNKNOWN"
              ? `Mã là ${r.entity_type}, yêu cầu ${expectedType}`
              : r.message,
      });
      playScanBeep(ok ? "ok" : "err");
      onResolved?.(r, device);
    } catch (err) {
      setStatus({
        ok: false,
        text: err instanceof ApiClientError ? err.message : "Không thể kiểm tra mã quét",
      });
      playScanBeep("err");
    } finally {
      setResolving(false);
    }
  };

  useEffect(() => {
    if (!cameraOpen) return;
    let stream: MediaStream | null = null;
    let rafId = 0;
    let active = true;

    const startCamera = async () => {
      setCameraError(null);
      const BarcodeDetectorCtor = (
        window as unknown as {
          BarcodeDetector?: new (opts?: { formats?: string[] }) => {
            detect: (source: HTMLVideoElement) => Promise<Array<{ rawValue?: string }>>;
          };
        }
      ).BarcodeDetector;
      if (!navigator.mediaDevices?.getUserMedia) {
        setCameraError("Trình duyệt không hỗ trợ camera hoặc trang chưa chạy qua HTTPS/localhost. Vui lòng dùng máy quét USB/Bluetooth hoặc nhập mã.");
        return;
      }
      if (!BarcodeDetectorCtor) {
        setCameraError("Trình duyệt chưa hỗ trợ BarcodeDetector API. Bạn vẫn có thể quét trực tiếp bằng máy quét cầm tay (HID keyboard-wedge).");
        return;
      }
      try {
        stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } });
        if (!active || !videoRef.current) return;
        videoRef.current.srcObject = stream;
        await videoRef.current.play();
        const detector = new BarcodeDetectorCtor({
          formats: ["qr_code", "code_128", "ean_13", "ean_8", "upc_a"],
        });
        const tick = async () => {
          if (!active || !videoRef.current) return;
          try {
            const codes = await detector.detect(videoRef.current);
            const raw = codes[0]?.rawValue?.trim();
            if (raw) {
              onChange(raw, "MOBILE_CAMERA");
              setCameraOpen(false);
              void runResolve(raw, "MOBILE_CAMERA");
              return;
            }
          } catch {
            // continue scanning frames
          }
          rafId = requestAnimationFrame(() => {
            void tick();
          });
        };
        rafId = requestAnimationFrame(() => {
          void tick();
        });
      } catch {
        setCameraError("Không thể truy cập camera. Hãy cấp quyền camera hoặc dùng máy quét cầm tay.");
      }
    };

    void startCamera();
    return () => {
      active = false;
      if (rafId) cancelAnimationFrame(rafId);
      stream?.getTracks().forEach((t) => t.stop());
    };
  }, [cameraOpen]);

  return (
    <div className={`space-y-1.5 ${className}`}>
      {label && <label className="block text-xs font-medium text-slate-700 dark:text-slate-300">{label}</label>}
      <div className="flex items-center gap-1.5">
        <div className="relative flex-1">
          <ScanLine className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-indigo-500" />
          <input
            type="text"
            value={value}
            disabled={disabled}
            onChange={(e) => {
              onChange(e.target.value, "WEB_WEDGE");
              if (!e.target.value.trim()) setStatus(null);
            }}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                void runResolve(value, "WEB_WEDGE");
              }
            }}
            placeholder={placeholder}
            className="input-base min-h-[40px] pl-9 pr-8 font-mono text-xs"
          />
          {value && (
            <button
              type="button"
              onClick={() => {
                onChange("", "WEB_WEDGE");
                setStatus(null);
              }}
              aria-label="Xóa mã quét"
              className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-1 text-slate-400 hover:text-slate-600"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          )}
        </div>
        {autoResolve && (
          <button
            type="button"
            disabled={disabled || resolving || !value.trim()}
            onClick={() => void runResolve(value, "WEB_WEDGE")}
            className="btn-secondary min-h-[40px] px-3 text-xs"
            title="Kiểm tra mã vừa quét"
          >
            <QrCode className="h-3.5 w-3.5" /> {resolving ? "..." : "Kiểm"}
          </button>
        )}
        <button
          type="button"
          disabled={disabled}
          onClick={() => setCameraOpen(true)}
          className="btn-secondary min-h-[40px] px-2.5 text-xs"
          title="Mở camera quét mã QR / Barcode"
          aria-label="Mở camera quét mã"
        >
          <Camera className="h-4 w-4" />
        </button>
      </div>
      {status && (
        <p
          role="status"
          className={`flex items-center gap-1.5 text-[11px] font-medium ${
            status.ok ? "text-emerald-600 dark:text-emerald-400" : "text-red-600 dark:text-red-400"
          }`}
        >
          {status.ok ? <CheckCircle2 className="h-3.5 w-3.5 shrink-0" /> : <XCircle className="h-3.5 w-3.5 shrink-0" />}
          <span className="truncate">{status.text}</span>
        </p>
      )}

      <Modal open={cameraOpen} title="Quét Barcode / QR bằng Camera" onClose={() => setCameraOpen(false)}>
        <div className="space-y-3">
          {cameraError ? (
            <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/40 dark:text-amber-300">
              {cameraError}
            </div>
          ) : (
            <div className="overflow-hidden rounded-xl border border-slate-200 bg-slate-950 dark:border-slate-800">
              <video ref={videoRef} className="h-64 w-full object-cover" muted playsInline />
            </div>
          )}
          <p className="text-[11px] text-slate-500">
            Hướng camera vào tem Location QR (Bin), Batch QR (Lô) hoặc mã vạch EAN/Code128.
          </p>
        </div>
      </Modal>
    </div>
  );
};

