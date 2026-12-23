import React, { useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { ArrowRight, Box, Boxes, Eye, EyeOff, Lock, QrCode, ShieldCheck, User } from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import { useToast } from "@/context/ToastContext";
import { ApiClientError } from "@/services/api/httpClient";

const DEMO_ACCOUNTS = [
  { username: "admin_sys", label: "Super Admin", allowRememberMe: true },
  { username: "mgr_kho", label: "Warehouse Manager", allowRememberMe: true },
  { username: "ctrl_tonkho", label: "Inventory Controller", allowRememberMe: false },
  { username: "staff_nhap", label: "Receiving Staff", allowRememberMe: false },
  { username: "staff_xuat", label: "Picking/Dispatch", allowRememberMe: false },
  { username: "qc_vien", label: "QC Inspector", allowRememberMe: false },
  { username: "auditor_xem", label: "Viewer / Auditor", allowRememberMe: false },
];

const OPERATIONAL_DEMO_USERNAMES = new Set(
  DEMO_ACCOUNTS.filter((a) => !a.allowRememberMe).map((a) => a.username),
);

const SHOW_DEMO_HELPERS =
  !import.meta.env.PROD || import.meta.env.VITE_SHOW_DEMO_ACCOUNTS === "true";

const HIGHLIGHTS = [
  {
    icon: <Box className="h-4 w-4 text-teal-400" />,
    title: "3D Digital Twin Thời gian thực",
    desc: "Trực quan hóa toàn bộ Zone, Rack, Bin cùng heatmap lấp đầy & rủi ro HSD đồng bộ qua WebSocket.",
  },
  {
    icon: <QrCode className="h-4 w-4 text-indigo-400" />,
    title: "Truy xuất Nguồn gốc Bất biến",
    desc: "Sổ cái Batch Events append-only, ký QR HMAC-SHA256 và quy trình thu hồi lô 2 bước chuẩn kiểm toán.",
  },
  {
    icon: <ShieldCheck className="h-4 w-4 text-blue-400" />,
    title: "Kiểm soát ACID & FEFO Chặt chẽ",
    desc: "Khóa dòng tồn kho chuẩn tắc chống âm kho đồng thời, phân quyền RBAC 7 vai trò & Maker–Checker.",
  },
];

export const LoginPage: React.FC = () => {
  const { user, loading, login } = useAuth();
  const { toast } = useToast();
  const navigate = useNavigate();
  const location = useLocation();
  const fromState = (location.state as { from?: { pathname?: string; search?: string } } | null)?.from;
  const redirectTarget =
    fromState?.pathname &&
    fromState.pathname.startsWith("/") &&
    !fromState.pathname.startsWith("//") &&
    fromState.pathname !== "/login"
      ? `${fromState.pathname}${fromState.search ?? ""}`
      : "/dashboard";
  const [username, setUsername] = useState(SHOW_DEMO_HELPERS ? "mgr_kho" : "");
  const [password, setPassword] = useState(SHOW_DEMO_HELPERS ? "Password123!" : "");
  const [showPassword, setShowPassword] = useState(false);
  const [rememberMe, setRememberMe] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const submittingRef = useRef(false);
  const isOperationalKnownAccount = OPERATIONAL_DEMO_USERNAMES.has(username.trim().toLowerCase());

  useEffect(() => {
    if (isOperationalKnownAccount && rememberMe) {
      setRememberMe(false);
    }
  }, [isOperationalKnownAccount, rememberMe]);

  useEffect(() => {
    if (loading || !user) return;
    if (user.must_change_password) {
      navigate("/force-change-password", { replace: true });
    } else {
      navigate(redirectTarget, { replace: true });
    }
  }, [loading, user, navigate, redirectTarget]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submittingRef.current) return;
    const trimmed = username.trim();
    if (trimmed.length < 3) {
      setError("Tên đăng nhập hoặc email phải có ít nhất 3 ký tự.");
      return;
    }
    if (password.length < 6) {
      setError("Mật khẩu phải có ít nhất 6 ký tự.");
      return;
    }
    setError(null);
    submittingRef.current = true;
    setSubmitting(true);
    try {
      const loggedInUser = await login(trimmed, password, rememberMe);
      if (loggedInUser.must_change_password) {
        toast("warning", "Yêu cầu đổi mật khẩu", "Vui lòng cập nhật mật khẩu mới trước khi tiếp tục.");
        navigate("/force-change-password", { replace: true });
      } else {
        toast("success", "Đăng nhập thành công", `Xin chào ${loggedInUser.full_name || trimmed}!`);
        navigate(redirectTarget, { replace: true });
      }
    } catch (err) {
      const msg =
        err instanceof ApiClientError
          ? err.message
          : "Không thể kết nối máy chủ. Vui lòng thử lại sau.";
      setError(msg);
      toast("error", "Đăng nhập thất bại", msg);
    } finally {
      submittingRef.current = false;
      setSubmitting(false);
    }
  };

  return (
    <div className="grid min-h-screen grid-cols-1 bg-[var(--bg-canvas)] lg:grid-cols-12">
      {/* Left Enterprise Brand Panel */}
      <section className="relative hidden flex-col justify-between overflow-hidden bg-navy-950 p-12 text-slate-100 lg:col-span-6 lg:flex xl:col-span-7">
        <div
          className="pointer-events-none absolute inset-0 opacity-20"
          style={{
            backgroundImage:
              "radial-gradient(circle at 1px 1px, rgba(148,163,184,0.35) 1px, transparent 0)",
            backgroundSize: "28px 28px",
          }}
        />
        <div className="relative z-10 flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-600 text-white shadow-sm">
            <Boxes className="h-5 w-5" />
          </div>
          <div>
            <p className="text-base font-semibold tracking-tight text-white">
              SmartWMS <span className="text-indigo-400">3D</span>
            </p>
            <p className="text-xs text-slate-400">Enterprise Warehouse & Traceability OS</p>
          </div>
        </div>

        <div className="relative z-10 max-w-lg space-y-8">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.12em] text-teal-400">
              Warehouse Intelligence Platform
            </p>
            <h1 className="mt-3 text-3xl font-semibold leading-tight tracking-tight text-white xl:text-4xl">
              Điều hành kho hàng chính xác đến từng vị trí Bin và từng lô hàng.
            </h1>
            <p className="mt-4 text-sm leading-relaxed text-slate-400">
              Hợp nhất quản trị nhập–xuất FEFO, kiểm định QC, truy xuất nguồn gốc và mô phỏng Bản sao số 3D trên cùng một nền tảng dữ liệu duy nhất.
            </p>
          </div>

          <div className="space-y-4">
            {HIGHLIGHTS.map((h) => (
              <div
                key={h.title}
                className="flex items-start gap-3.5 rounded-xl border border-slate-800/80 bg-slate-900/60 p-4 backdrop-blur-xs"
              >
                <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-slate-800">
                  {h.icon}
                </div>
                <div>
                  <p className="text-sm font-medium text-white">{h.title}</p>
                  <p className="mt-0.5 text-xs leading-relaxed text-slate-400">{h.desc}</p>
                </div>
              </div>
            ))}
          </div>
        </div>

        <p className="relative z-10 text-xs text-slate-500">
          SmartWMS 3D Platform · PostgreSQL ACID Ledger · Zero-Trust RBAC
        </p>
      </section>

      {/* Right Authentication Form */}
      <section className="flex flex-col items-center justify-center p-6 sm:p-10 lg:col-span-6 xl:col-span-5">
        <div className="w-full max-w-[400px]">
          <div className="mb-8 flex items-center gap-2.5 lg:hidden">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-navy-900 text-white dark:bg-indigo-600">
              <Boxes className="h-5 w-5" />
            </div>
            <span className="text-base font-semibold text-slate-900 dark:text-white">
              SmartWMS <span className="text-indigo-600 dark:text-indigo-400">3D</span>
            </span>
          </div>

          <div className="mb-6">
            <h2 className="text-2xl font-semibold tracking-tight text-slate-900 dark:text-slate-50">
              Đăng nhập hệ thống
            </h2>
            <p className="mt-1.5 text-sm text-slate-500 dark:text-slate-400">
              Nhập tên đăng nhập hoặc email doanh nghiệp để truy cập không gian làm việc.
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
                htmlFor="login-username"
                className="block text-xs font-medium text-slate-700 dark:text-slate-300"
              >
                Tên đăng nhập hoặc Email
              </label>
              <div className="relative">
                <User className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                <input
                  id="login-username"
                  type="text"
                  autoComplete="username"
                  value={username}
                  onChange={(e) => {
                    setUsername(e.target.value);
                    if (error) setError(null);
                  }}
                  className="input-base pl-9"
                  placeholder="vd: mgr_kho hoặc manager@smartwms.vn"
                  required
                />
              </div>
            </div>

            <div className="space-y-1.5">
              <div className="flex items-center justify-between">
                <label
                  htmlFor="login-password"
                  className="block text-xs font-medium text-slate-700 dark:text-slate-300"
                >
                  Mật khẩu
                </label>
                <Link
                  to="/forgot-password"
                  className="text-xs font-medium text-indigo-600 transition-colors hover:text-indigo-700 dark:text-indigo-400 dark:hover:text-indigo-300"
                >
                  Quên mật khẩu?
                </Link>
              </div>
              <div className="relative">
                <Lock className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                <input
                  id="login-password"
                  type={showPassword ? "text" : "password"}
                  autoComplete="current-password"
                  value={password}
                  onChange={(e) => {
                    setPassword(e.target.value);
                    if (error) setError(null);
                  }}
                  className="input-base pl-9 pr-10"
                  placeholder="••••••••"
                  required
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((v) => !v)}
                  aria-label={showPassword ? "Ẩn mật khẩu" : "Hiện mật khẩu"}
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded p-1 text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-600 dark:hover:bg-slate-800 dark:hover:text-slate-200"
                >
                  {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </div>
            </div>

            <div className="space-y-1 pt-0.5">
              <label
                htmlFor="login-remember-me"
                className={`flex items-center gap-2 text-xs select-none ${
                  isOperationalKnownAccount
                    ? "cursor-not-allowed text-slate-400 dark:text-slate-500"
                    : "cursor-pointer text-slate-600 dark:text-slate-300"
                }`}
              >
                <input
                  id="login-remember-me"
                  type="checkbox"
                  checked={rememberMe && !isOperationalKnownAccount}
                  disabled={isOperationalKnownAccount}
                  onChange={(e) => setRememberMe(e.target.checked)}
                  className="h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500 disabled:opacity-50 dark:border-slate-700 dark:bg-slate-900"
                />
                <span>Ghi nhớ đăng nhập (chỉ Quản lý / Admin)</span>
              </label>
              {isOperationalKnownAccount && (
                <p className="pl-6 text-[11px] text-amber-600 dark:text-amber-400">
                  Đã tắt Remember Me dài hạn cho vai trò vận hành kho để bảo vệ thiết bị quét dùng chung.
                </p>
              )}
            </div>

            <button type="submit" disabled={submitting} className="btn-primary mt-2 w-full py-2.5">
              <span>{submitting ? "Đang xác thực..." : "Đăng nhập"}</span>
              {!submitting && <ArrowRight className="h-4 w-4" />}
            </button>
          </form>

          {SHOW_DEMO_HELPERS && (
            <div className="mt-8 border-t border-[var(--border-hairline)] pt-5">
              <p className="mb-2.5 text-[11px] font-semibold uppercase tracking-[0.06em] text-slate-400">
                Chọn nhanh 7 vai trò RBAC (Dev Mode · Password123!)
              </p>
              <div className="flex flex-wrap gap-1.5">
                {DEMO_ACCOUNTS.map((acc) => (
                  <button
                    key={acc.username}
                    type="button"
                    onClick={() => {
                      setUsername(acc.username);
                      setPassword("Password123!");
                      if (!acc.allowRememberMe) {
                        setRememberMe(false);
                      }
                      setError(null);
                    }}
                    className="cursor-pointer rounded-md border border-slate-200 bg-white px-2.5 py-1 text-[11px] font-medium text-slate-700 transition-colors hover:border-indigo-400 hover:bg-indigo-50/70 hover:text-indigo-700 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300 dark:hover:border-indigo-500"
                  >
                    {acc.label}
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      </section>
    </div>
  );
};
