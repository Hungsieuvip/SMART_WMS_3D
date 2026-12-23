import React, { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { AlertTriangle, ArrowLeft, Boxes, CheckCircle2, Eye, EyeOff, Lock } from "lucide-react";
import { ApiClientError, apiRequest } from "@/services/api/httpClient";
import { useToast } from "@/context/ToastContext";
import { LoadingState } from "@/components/ui/StateViews";
import { PasswordStrengthMeter, validatePasswordPolicy } from "./PasswordStrengthMeter";

export const ResetPasswordPage: React.FC = () => {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const { toast } = useToast();
  const token = searchParams.get("token")?.trim() ?? "";

  const [validating, setValidating] = useState(true);
  const [tokenValid, setTokenValid] = useState(false);
  const [tokenError, setTokenError] = useState<string | null>(null);

  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showNew, setShowNew] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [success, setSuccess] = useState(false);
  const submittingRef = useRef(false);

  useEffect(() => {
    let active = true;
    const validate = async () => {
      if (!token) {
        if (active) {
          setTokenValid(false);
          setTokenError("Liên kết đặt lại mật khẩu không hợp lệ hoặc thiếu mã xác thực.");
          setValidating(false);
        }
        return;
      }
      setValidating(true);
      try {
        await apiRequest<{ valid: boolean }>(
          `/auth/reset-password/validate?token=${encodeURIComponent(token)}`
        );
        if (active) {
          setTokenValid(true);
          setTokenError(null);
        }
      } catch (err) {
        if (active) {
          setTokenValid(false);
          if (err instanceof ApiClientError) {
            if (err.code === "RESET_TOKEN_EXPIRED") {
              setTokenError("Liên kết đặt lại mật khẩu đã hết hạn. Vui lòng yêu cầu liên kết mới.");
            } else if (err.status === 429 || err.code === "RATE_LIMIT_EXCEEDED") {
              setTokenError("Quá nhiều lượt kiểm tra liên kết. Vui lòng đợi ít phút và thử lại.");
            } else {
              setTokenError(
                err.message || "Liên kết đặt lại mật khẩu không hợp lệ hoặc đã được sử dụng."
              );
            }
          } else {
            setTokenError("Không thể xác thực liên kết đặt lại mật khẩu.");
          }
        }
      } finally {
        if (active) setValidating(false);
      }
    };
    void validate();
    return () => {
      active = false;
    };
  }, [token]);

  useEffect(() => {
    if (!success) return;
    const timer = window.setTimeout(() => {
      navigate("/login", { replace: true });
    }, 1000);
    return () => window.clearTimeout(timer);
  }, [success, navigate]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submittingRef.current) return;
    const policy = validatePasswordPolicy(newPassword);
    if (!policy.valid) {
      setSubmitError(`Mật khẩu chưa đạt yêu cầu: ${policy.errors[0]}.`);
      return;
    }
    if (newPassword !== confirmPassword) {
      setSubmitError("Mật khẩu xác nhận không khớp.");
      return;
    }
    setSubmitError(null);
    submittingRef.current = true;
    setSubmitting(true);
    try {
      await apiRequest("/auth/reset-password", {
        method: "POST",
        body: JSON.stringify({ token, new_password: newPassword }),
      });
      setSuccess(true);
      toast(
        "success",
        "Đặt lại mật khẩu thành công",
        "Toàn bộ phiên đăng nhập cũ đã được thu hồi. Vui lòng đăng nhập lại."
      );
    } catch (err) {
      if (err instanceof ApiClientError) {
        if (err.code === "RESET_TOKEN_INVALID" || err.code === "RESET_TOKEN_EXPIRED") {
          setTokenValid(false);
          setTokenError(err.message);
        } else {
          setSubmitError(err.message);
        }
      } else {
        setSubmitError("Không thể đặt lại mật khẩu. Vui lòng thử lại.");
      }
    } finally {
      submittingRef.current = false;
      setSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-[var(--bg-canvas)] p-6">
      <div className="w-full max-w-[460px]">
        <div className="mb-8 flex items-center justify-center gap-2.5">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-600 text-white shadow-sm">
            <Boxes className="h-5 w-5" />
          </div>
          <div>
            <p className="text-base font-semibold text-slate-900 dark:text-white">
              SmartWMS <span className="text-indigo-600 dark:text-indigo-400">3D</span>
            </p>
            <p className="text-[11px] text-slate-500">Thiết lập mật khẩu mới</p>
          </div>
        </div>

        <div className="card-base p-6 sm:p-8">
          {validating ? (
            <LoadingState message="Đang kiểm tra tính hợp lệ của liên kết..." />
          ) : success ? (
            <div className="space-y-4 text-center">
              <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-emerald-50 text-emerald-600 dark:bg-emerald-950/60 dark:text-emerald-400">
                <CheckCircle2 className="h-6 w-6" />
              </div>
              <h1 className="text-lg font-semibold text-slate-900 dark:text-slate-50">
                Đặt lại mật khẩu thành công
              </h1>
              <p className="text-sm text-slate-600 dark:text-slate-300">
                Mật khẩu của bạn đã được cập nhật và các phiên đăng nhập cũ đã bị thu hồi. Đang chuyển về trang đăng nhập...
              </p>
              <Link to="/login" className="btn-primary inline-flex w-full justify-center">
                Đăng nhập ngay
              </Link>
            </div>
          ) : !tokenValid ? (
            <div className="space-y-5 text-center">
              <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-red-50 text-red-600 dark:bg-red-950/60 dark:text-red-400">
                <AlertTriangle className="h-6 w-6" />
              </div>
              <div>
                <h1 className="text-lg font-semibold text-slate-900 dark:text-slate-50">
                  Liên kết không khả dụng
                </h1>
                <p role="alert" className="mt-2 text-sm text-red-600 dark:text-red-400">
                  {tokenError}
                </p>
              </div>
              <div className="flex flex-col gap-2 pt-2">
                <Link to="/forgot-password" className="btn-primary w-full justify-center">
                  Yêu cầu liên kết đặt lại mới
                </Link>
                <Link to="/login" className="btn-ghost w-full justify-center text-xs">
                  <ArrowLeft className="h-3.5 w-3.5" /> Quay lại đăng nhập
                </Link>
              </div>
            </div>
          ) : (
            <>
              <div className="mb-5">
                <h1 className="text-xl font-semibold tracking-tight text-slate-900 dark:text-slate-50">
                  Đặt lại mật khẩu mới
                </h1>
                <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
                  Tạo mật khẩu mới đạt chuẩn bảo mật doanh nghiệp. Không dùng lại 5 mật khẩu gần nhất.
                </p>
              </div>

              <form onSubmit={handleSubmit} noValidate className="space-y-4">
                {submitError && (
                  <div
                    role="alert"
                    className="rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs font-medium text-red-700 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-300"
                  >
                    {submitError}
                  </div>
                )}

                <div className="space-y-1.5">
                  <label
                    htmlFor="reset-new-password"
                    className="block text-xs font-medium text-slate-700 dark:text-slate-300"
                  >
                    Mật khẩu mới
                  </label>
                  <div className="relative">
                    <Lock className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                    <input
                      id="reset-new-password"
                      type={showNew ? "text" : "password"}
                      autoComplete="new-password"
                      value={newPassword}
                      onChange={(e) => {
                        setNewPassword(e.target.value);
                        if (submitError) setSubmitError(null);
                      }}
                      className="input-base pl-9 pr-10"
                      placeholder="Nhập mật khẩu mới"
                      required
                    />
                    <button
                      type="button"
                      onClick={() => setShowNew((v) => !v)}
                      aria-label={showNew ? "Ẩn mật khẩu mới" : "Hiện mật khẩu mới"}
                      className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-600 dark:hover:bg-slate-800"
                    >
                      {showNew ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                    </button>
                  </div>
                </div>

                <PasswordStrengthMeter password={newPassword} />

                <div className="space-y-1.5">
                  <label
                    htmlFor="reset-confirm-password"
                    className="block text-xs font-medium text-slate-700 dark:text-slate-300"
                  >
                    Xác nhận mật khẩu mới
                  </label>
                  <div className="relative">
                    <Lock className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                    <input
                      id="reset-confirm-password"
                      type={showConfirm ? "text" : "password"}
                      autoComplete="new-password"
                      value={confirmPassword}
                      onChange={(e) => {
                        setConfirmPassword(e.target.value);
                        if (submitError) setSubmitError(null);
                      }}
                      className="input-base pl-9 pr-10"
                      placeholder="Nhập lại mật khẩu mới"
                      required
                    />
                    <button
                      type="button"
                      onClick={() => setShowConfirm((v) => !v)}
                      aria-label={showConfirm ? "Ẩn xác nhận mật khẩu" : "Hiện xác nhận mật khẩu"}
                      className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-600 dark:hover:bg-slate-800"
                    >
                      {showConfirm ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                    </button>
                  </div>
                </div>

                <button type="submit" disabled={submitting} className="btn-primary w-full py-2.5">
                  {submitting ? "Đang cập nhật mật khẩu..." : "Xác nhận đặt lại mật khẩu"}
                </button>
              </form>
            </>
          )}
        </div>
      </div>
    </div>
  );
};
