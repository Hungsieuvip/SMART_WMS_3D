import React from "react";
import { Navigate, useLocation } from "react-router-dom";
import { useAuth } from "@/context/AuthContext";
import { LoadingState } from "@/components/ui/StateViews";

export const ProtectedRoute: React.FC<{
  permission?: string | string[];
  children: React.ReactNode;
}> = ({ permission, children }) => {
  const { user, loading, hasPermission } = useAuth();
  const location = useLocation();

  if (loading) return <LoadingState message="Đang xác thực phiên làm việc..." />;
  if (!user) return <Navigate to="/login" state={{ from: location }} replace />;
  if (user.must_change_password && location.pathname !== "/force-change-password") {
    return <Navigate to="/force-change-password" replace />;
  }
  const requiredPerms = Array.isArray(permission) ? permission : permission ? [permission] : [];
  if (requiredPerms.length > 0 && !requiredPerms.some((p) => hasPermission(p))) {
    return (
      <div className="card-base mx-auto mt-12 max-w-md p-8 text-center">
        <h2 className="text-lg font-bold text-red-600">403 — Không có quyền truy cập</h2>
        <p className="mt-2 text-sm text-slate-600 dark:text-slate-400">
          Vai trò hiện tại ({user.roles.join(", ")}) không có quyền{" "}
          <code>{requiredPerms.join(" hoặc ")}</code>.
        </p>
      </div>
    );
  }
  return <>{children}</>;
};
