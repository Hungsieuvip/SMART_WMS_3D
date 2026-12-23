import React, { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ScanInput, type ScanResolveResult } from "@/components/ui/ScanInput";

const ScanHarness: React.FC<{
  expectedType?: "PRODUCT" | "BATCH" | "BIN";
  onResolved?: (r: ScanResolveResult) => void;
}> = ({ expectedType, onResolved }) => {
  const [val, setVal] = useState("");
  return (
    <ScanInput
      label="Quét mã Bin QR"
      value={val}
      expectedType={expectedType}
      onChange={(v) => setVal(v)}
      onResolved={(r) => onResolved?.(r)}
    />
  );
};

describe("ScanInput Component (M1)", () => {
  const originalFetch = globalThis.fetch;

  beforeEach(() => {
    const store = new Map<string, string>();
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
    vi.restoreAllMocks();
  });

  afterEach(() => {
    globalThis.fetch = originalFetch;
  });

  it("resolves valid BIN Location QR on keyboard-wedge Enter and notifies onResolved", async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          success: true,
          data: {
            scanned_code: "QR-BIN-HCM-A01-01-A-1234567890ABCDEF",
            entity_type: "BIN",
            entity_id: "bin-uuid-1",
            signature_valid: true,
            entity: { code: "HCM-A01-01-A" },
            message: "Bin HCM-A01-01-A hợp lệ",
          },
          meta: { request_id: "r1", timestamp: "2026-12-06T00:00:00Z" },
        }),
        { status: 200 }
      )
    );
    globalThis.fetch = fetchMock as unknown as typeof fetch;

    const resolvedSpy = vi.fn();
    render(<ScanHarness expectedType="BIN" onResolved={resolvedSpy} />);

    const input = screen.getByPlaceholderText(/Quét mã Barcode/i);
    fireEvent.change(input, { target: { value: "QR-BIN-HCM-A01-01-A-1234567890ABCDEF" } });
    fireEvent.keyDown(input, { key: "Enter" });

    await waitFor(() => {
      expect(screen.getByRole("status")).toHaveTextContent("Bin HCM-A01-01-A hợp lệ");
    });
    expect(resolvedSpy).toHaveBeenCalledTimes(1);
    expect(resolvedSpy.mock.calls[0][0].entity_type).toBe("BIN");

    // Clear button resets input and status
    fireEvent.click(screen.getByLabelText("Xóa mã quét"));
    expect(input).toHaveValue("");
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });

  it("flags tampered QR signature as invalid status", async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          success: true,
          data: {
            scanned_code: "QR-BIN-HCM-A01-01-A-DEADBEEF",
            entity_type: "BIN",
            entity_id: null,
            signature_valid: false,
            entity: null,
            message: "Chữ ký không khớp",
          },
          meta: { request_id: "r2", timestamp: "2026-12-06T00:00:00Z" },
        }),
        { status: 200 }
      )
    );
    globalThis.fetch = fetchMock as unknown as typeof fetch;

    render(<ScanHarness expectedType="BIN" />);
    const input = screen.getByPlaceholderText(/Quét mã Barcode/i);
    fireEvent.change(input, { target: { value: "QR-BIN-HCM-A01-01-A-DEADBEEF" } });
    fireEvent.keyDown(input, { key: "Enter" });

    await waitFor(() => {
      expect(screen.getByRole("status")).toHaveTextContent("Chữ ký QR không hợp lệ!");
    });
  });
});

