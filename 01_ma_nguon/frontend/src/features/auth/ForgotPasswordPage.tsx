import React, { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowLeft, Boxes, CheckCircle2, Mail, Send, ShieldCheck } from "lucide-react";
import { ApiClientError, apiRequest } from "@/services/api/httpClient";

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export const ForgotPasswordPage: React.FC = () => {
  const [email, setEmail] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submittedMessage, setSubmittedMessage] = useState<string | null>(null);
  const submittingRef = useRef(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submittingRef.current) return;
    const trimmed = email.trim();
    if (!trimmed || !EMAIL_RE.test(trimmed)) {
      setError("Vui lòng nhập địa chỉ email hợp lệ.");
      return;
    }
    setError(null);
    submittingRef.current = true;
    setSubmitting(true);
    try {
      const res = await apiRequest<{ submitted: boolean; message: string }>("/auth/forgot-password", {
        method: "POST",
        body: JSON.stringify({ email: trimmed }),
      });
      setSubmittedMessage(
        res.data?.message ||
          "Nếu email tồn tại trong hệ thống, hướng dẫn đặt lại mật khẩu đã được gửi."
      );
    } catch (err) {
      if (err instanceof ApiClientError) {
        if (err.status === 429 || err.code === "RATE_LIMIT_EXCEEDED") {
          setError("Bạn đã gửi quá nhiều yêu cầu. Vui lòng đợi ít phút rồi thử lại.");
        } else {
          setError(err.message);
        }
      } else {
        setError("Không thể kết nối máy chủ. Vui lòng thử lại sau.");
      }
    } finally {
      submittingRef.current = false;
      setSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-[var(--bg-canvas)] p-6">
      <div className="w-full max-w-[440px]">
        <div className="mb-8 flex items-center justify-center gap-2.5">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-600 text-white shadow-sm">
            <Boxes className="h-5 w-5" />
          </div>
          <div>
            <p className="text-base font-semibold text-slate-900 dark:text-white">
              SmartWMS <span className="text-indigo-600 dark:text-indigo-400">3D</span>
            </p>
            <p className="text-[11px] text-slate-500">Khôi phục quyền truy cập tài khoản</p>
          </div>
        </div>

        <div className="card-base p-6 sm:p-8">
          {submittedMessage ? (
            <div className="space-y-5 text-center">
              <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-emerald-50 text-emerald-600 dark:bg-emerald-950/60 dark:text-emerald-400">
                <CheckCircle2 className="h-6 w-6" />
              </div>
              <div>
                <h1 className="text-lg font-semibold text-slate-900 dark:text-slate-50">
                  Yêu cầu đã được tiếp nhận
                </h1>
                <p className="mt-2 text-sm leading-relaxed text-slate-600 dark:text-slate-300">
                  {submittedMessage}
                </p>
                <p className="mt-2 text-xs text-slate-500 dark:text-slate-400">
                  Liên kết đặt lại mật khẩu chỉ có hiệu lực một lần trong vòng 20 phút. Hãy kiểm tra cả hộp thư rác (Spam) nếu không thấy email.
                </p>
              </div>
              <div className="flex flex-col gap-2 pt-2">
                <Link to="/login" className="btn-primary w-full justify-center">
                  <ArrowLeft className="h-4 w-4" /> Quay lại đăng nhập
                </Link>
                <button
                  type="button"
                  onClick={() => {
                    setSubmittedMessage(null);
                    setError(null);
                  }}
                  className="btn-ghost w-full justify-center text-xs"
                >
                  Gửi lại bằng địa chỉ email khác
                </button>
              </div>
            </div>
          ) : (
            <>
              <div className="mb-6">
                <h1 className="text-xl font-semibold tracking-tight text-slate-900 dark:text-slate-50">
                  Quên mật khẩu?
                </h1>
                <p className="mt-1.5 text-sm text-slate-500 dark:text-slate-400">
                  Nhập email đã đăng ký tài khoản SmartWMS 3D. Chúng tôi sẽ gửi liên kết đặt lại mật khẩu an toàn.
                </p>
              </div>

              <form onSubmit={handleSubmit} noValidate className="space-y-4">
                {error && (
                  <div
                    role="alert"
                    className="rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs font-medium text-red-700 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-300"
                  >
                    {error}
                  </div>
                )}

                <div className="space-y-1.5">
                  <label
                    htmlFor="forgot-email"
                    className="block text-xs font-medium text-slate-700 dark:text-slate-300"
                  >
                    Email doanh nghiệp
                  </label>
                  <div className="relative">
                    <Mail className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                    <input
                      id="forgot-email"
                      type="email"
                      autoComplete="email"
                      value={email}
                      onChange={(e) => {
                        setEmail(e.target.value);
                        if (error) setError(null);
                      }}
                      placeholder="vd: manager@smartwms.vn"
                      className="input-base pl-9"
                      required
                    />
                  </div>
                </div>

                <button type="submit" disabled={submitting} className="btn-primary w-full py-2.5">
                  <Send className="h-4 w-4" />
                  <span>{submitting ? "Đang gửi yêu cầu..." : "Gửi hướng dẫn đặt lại mật khẩu"}</span>
                </button>
              </form>

              <div className="mt-6 flex items-center justify-between border-t border-[var(--border-hairline)] pt-4 text-xs">
                <Link
                  to="/login"
                  className="inline-flex items-center gap-1.5 font-medium text-indigo-600 hover:text-indigo-700 dark:text-indigo-400"
                >
                  <ArrowLeft className="h-3.5 w-3.5" /> Quay lại đăng nhập
                </Link>
                <span className="inline-flex items-center gap-1 text-slate-400">
                  <ShieldCheck className="h-3.5 w-3.5" /> Bảo mật Single-Use Token
                </span>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
};
