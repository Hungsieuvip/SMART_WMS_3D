import React, { useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Eye,
  EyeOff,
  KeyRound,
  Laptop,
  LogOut,
  RefreshCw,
  ShieldCheck,
  Trash2,
} from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import { useToast } from "@/context/ToastContext";
import { ApiClientError, apiRequest, invalidateLocalAuthSession } from "@/services/api/httpClient";
import type { UserSessionItem } from "@/types/api";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { FormField, PageHeader } from "@/components/ui/Primitives";
import { formatDateTimeVN } from "@/utils/formatters";
import { PasswordStrengthMeter, validatePasswordPolicy } from "./PasswordStrengthMeter";

export const AccountSecurityPage: React.FC = () => {
  const { user, logout, refreshUser } = useAuth();
  const { toast } = useToast();
  const navigate = useNavigate();
  const qc = useQueryClient();

  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showCurrent, setShowCurrent] = useState(false);
  const [showNew, setShowNew] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);
  const [pwdError, setPwdError] = useState<string | null>(null);
  const [changingPwd, setChangingPwd] = useState(false);
  const changingPwdRef = useRef(false);

  const sessionsQ = useQuery({
    queryKey: ["auth-sessions"],
    queryFn: async () => (await apiRequest<UserSessionItem[]>("/auth/sessions")).data,
  });

  const revokeOneMut = useMutation({
    mutationFn: async (session: UserSessionItem) => {
      await apiRequest(`/auth/sessions/${session.id}`, { method: "DELETE" });
      return session;
    },
    onSuccess: (session) => {
      if (session.is_current) {
        toast("info", "Đã thu hồi phiên hiện tại", "Vui lòng đăng nhập lại.");
        invalidateLocalAuthSession();
        navigate("/login", { replace: true });
        return;
      }
      toast("success", "Đã thu hồi phiên đăng nhập");
      void qc.invalidateQueries({ queryKey: ["auth-sessions"] });
    },
    onError: (err) => {
      toast("error", "Không thể thu hồi phiên", err instanceof ApiClientError ? err.message : "Lỗi API");
    },
  });

  const revokeOthersMut = useMutation({
    mutationFn: async () => apiRequest("/auth/sessions/revoke-others", { method: "POST", body: JSON.stringify({}) }),
    onSuccess: () => {
      toast("success", "Đã đăng xuất khỏi tất cả thiết bị khác");
      void qc.invalidateQueries({ queryKey: ["auth-sessions"] });
    },
    onError: (err) => {
      toast("error", "Không thể thực hiện", err instanceof ApiClientError ? err.message : "Lỗi API");
    },
  });

  const logoutAllDevices = async () => {
    await logout(true);
    toast("info", "Đã đăng xuất khỏi tất cả thiết bị");
    navigate("/login", { replace: true });
  };

  const handleChangePassword = async (e: React.FormEvent) => {
    e.preventDefault();
    if (changingPwdRef.current) return;
    if (!currentPassword) {
      setPwdError("Vui lòng nhập mật khẩu hiện tại.");
      return;
    }
    const policy = validatePasswordPolicy(newPassword, {
      username: user?.username,
      email: user?.email,
    });
    if (!policy.valid) {
      setPwdError(`Mật khẩu mới chưa đạt yêu cầu: ${policy.errors[0]}.`);
      return;
    }
    if (newPassword !== confirmPassword) {
      setPwdError("Mật khẩu xác nhận không khớp.");
      return;
    }

    setPwdError(null);
    changingPwdRef.current = true;
    setChangingPwd(true);
    try {
      await apiRequest("/auth/change-password", {
        method: "POST",
        body: JSON.stringify({
          current_password: currentPassword,
          new_password: newPassword,
        }),
      });
      await refreshUser();
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
      toast(
        "success",
        "Đổi mật khẩu thành công",
        "Phiên hiện tại được giữ nguyên và các phiên khác đã được thu hồi."
      );
      void qc.invalidateQueries({ queryKey: ["auth-sessions"] });
    } catch (err) {
      const msg = err instanceof ApiClientError ? err.message : "Không thể đổi mật khẩu.";
      setPwdError(msg);
      toast("error", "Đổi mật khẩu thất bại", msg);
    } finally {
      changingPwdRef.current = false;
      setChangingPwd(false);
    }
  };

  const sessions = sessionsQ.data ?? [];
  const otherSessionsCount = sessions.filter((s) => !s.is_current).length;

  const columns: Column<UserSessionItem>[] = [
    {
      key: "device",
      header: "Thiết bị / Trình duyệt",
      render: (s) => (
        <div className="flex items-start gap-2.5">
          <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300">
            <Laptop className="h-4 w-4" />
          </div>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="font-medium text-slate-900 dark:text-slate-100">
                {s.device_label || "Trình duyệt Web"}
              </span>
              {s.is_current && (
                <span className="inline-flex items-center rounded-full bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300">
                  Hiện tại
                </span>
              )}
            </div>
            {s.user_agent && (
              <p className="max-w-xs truncate text-[11px] text-slate-400" title={s.user_agent}>
                {s.user_agent}
              </p>
            )}
          </div>
        </div>
      ),
    },
    {
      key: "ip",
      header: "Địa chỉ IP",
      render: (s) => <span className="font-mono text-xs text-slate-600 dark:text-slate-300">{s.ip_address || "—"}</span>,
    },
    {
      key: "remember",
      header: "Thời hạn phiên",
      render: (s) => (
        <span
          className={`inline-flex items-center rounded-md px-2 py-0.5 text-[11px] font-medium ${
            s.remember_me
              ? "bg-indigo-50 text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300"
              : "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300"
          }`}
        >
          {s.remember_me ? "Remember Me (30 ngày)" : "Phiên trình duyệt"}
        </span>
      ),
    },
    {
      key: "created",
      header: "Khởi tạo",
      render: (s) => <span className="text-xs text-slate-600 dark:text-slate-300">{formatDateTimeVN(s.created_at)}</span>,
    },
    {
      key: "activity",
      header: "Hoạt động gần nhất",
      render: (s) => <span className="text-xs text-slate-600 dark:text-slate-300">{formatDateTimeVN(s.last_activity_at)}</span>,
    },
    {
      key: "actions",
      header: "",
      align: "right",
      render: (s) => (
        <button
          type="button"
          onClick={() => revokeOneMut.mutate(s)}
          disabled={revokeOneMut.isPending}
          className="btn-secondary px-2.5 py-1 text-xs text-red-600 hover:border-red-300 hover:bg-red-50 dark:text-red-400 dark:hover:bg-red-950/40"
        >
          <Trash2 className="h-3.5 w-3.5" />
          <span>{s.is_current ? "Đăng xuất phiên này" : "Thu hồi"}</span>
        </button>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Bảo mật Tài khoản & Phiên đăng nhập"
        subtitle={`Quản lý mật khẩu và các thiết bị đang đăng nhập cho tài khoản ${user?.username ?? ""}`}
        badge={
          <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-medium text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300">
            <ShieldCheck className="h-3.5 w-3.5" /> Cookie HttpOnly + Refresh Rotation
          </span>
        }
      />

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
        {/* Change Password Form */}
        <section className="card-base p-5 sm:p-6 xl:col-span-5">
          <div className="mb-4 flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-indigo-50 text-indigo-600 dark:bg-indigo-950/60 dark:text-indigo-400">
              <KeyRound className="h-4 w-4" />
            </div>
            <div>
              <h2 className="text-base font-semibold text-slate-900 dark:text-slate-50">
                Đổi mật khẩu
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Đổi mật khẩu sẽ tự động thu hồi các phiên trên thiết bị khác.
              </p>
            </div>
          </div>

          <form onSubmit={handleChangePassword} noValidate className="space-y-4">
            {pwdError && (
              <div
                role="alert"
                className="rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs font-medium text-red-700 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-300"
              >
                {pwdError}
              </div>
            )}

            <FormField label="Mật khẩu hiện tại" required>
              <div className="relative">
                <input
                  id="sec-current-password"
                  type={showCurrent ? "text" : "password"}
                  autoComplete="current-password"
                  value={currentPassword}
                  onChange={(e) => {
                    setCurrentPassword(e.target.value);
                    if (pwdError) setPwdError(null);
                  }}
                  className="input-base pr-10"
                  required
                />
                <button
                  type="button"
                  onClick={() => setShowCurrent((v) => !v)}
                  aria-label={showCurrent ? "Ẩn mật khẩu hiện tại" : "Hiện mật khẩu hiện tại"}
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-600 dark:hover:bg-slate-800"
                >
                  {showCurrent ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </div>
            </FormField>

            <FormField label="Mật khẩu mới" required>
              <div className="relative">
                <input
                  id="sec-new-password"
                  type={showNew ? "text" : "password"}
                  autoComplete="new-password"
                  value={newPassword}
                  onChange={(e) => {
                    setNewPassword(e.target.value);
                    if (pwdError) setPwdError(null);
                  }}
                  className="input-base pr-10"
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
            </FormField>

            <PasswordStrengthMeter
              password={newPassword}
              username={user?.username}
              email={user?.email}
            />

            <FormField label="Xác nhận mật khẩu mới" required>
              <div className="relative">
                <input
                  id="sec-confirm-password"
                  type={showConfirm ? "text" : "password"}
                  autoComplete="new-password"
                  value={confirmPassword}
                  onChange={(e) => {
                    setConfirmPassword(e.target.value);
                    if (pwdError) setPwdError(null);
                  }}
                  className="input-base pr-10"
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
            </FormField>

            <button type="submit" disabled={changingPwd} className="btn-primary w-full py-2.5">
              {changingPwd ? "Đang cập nhật..." : "Cập nhật mật khẩu"}
            </button>
          </form>
        </section>

        {/* Active Sessions Management */}
        <section className="card-base flex flex-col p-5 sm:p-6 xl:col-span-7">
          <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <h2 className="text-base font-semibold text-slate-900 dark:text-slate-50">
                Phiên đăng nhập đang hoạt động ({sessions.length})
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Theo dõi thiết bị, địa chỉ IP và thu hồi phiên đáng ngờ ngay lập tức.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => void sessionsQ.refetch()}
                className="btn-secondary px-2.5 py-1.5 text-xs"
              >
                <RefreshCw className="h-3.5 w-3.5" /> Làm mới
              </button>
              <button
                type="button"
                disabled={otherSessionsCount === 0 || revokeOthersMut.isPending}
                onClick={() => revokeOthersMut.mutate()}
                className="btn-secondary px-3 py-1.5 text-xs"
              >
                Đăng xuất khỏi tất cả thiết bị khác
              </button>
              <button
                type="button"
                onClick={() => void logoutAllDevices()}
                className="btn-danger px-3 py-1.5 text-xs"
              >
                <LogOut className="h-3.5 w-3.5" /> Đăng xuất tất cả thiết bị
              </button>
            </div>
          </div>

          <DataTable
            columns={columns}
            data={sessions}
            rowKey={(s) => s.id}
            loading={sessionsQ.isLoading}
            error={sessionsQ.error instanceof Error ? sessionsQ.error.message : null}
            onRetry={() => void sessionsQ.refetch()}
            emptyTitle="Không có phiên đăng nhập nào đang hoạt động"
          />
        </section>
      </div>
    </div>
  );
};
