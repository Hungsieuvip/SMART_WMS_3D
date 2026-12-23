import React, { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Check,
  KeyRound,
  Laptop,
  Mail,
  Plus,
  Shield,
  ShieldAlert,
  TableProperties,
  Trash2,
  UserCheck,
  Users,
  Warehouse,
} from "lucide-react";
import { apiRequest, ApiClientError } from "@/services/api/httpClient";
import { FEATURE_FLAGS } from "@/config/featureFlags";
import { useAuth } from "@/context/AuthContext";
import { useToast } from "@/context/ToastContext";
import type { ForcePasswordResetMode, UserSessionItem } from "@/types/api";
import {
  filterPermissionsByFlags,
  getModuleLabel,
  ROLE_SHORT_LABELS,
  type PermissionCatalogItem,
  type RoleCatalogItem,
} from "./rbacMatrixUtils";
import { DataTable, type Column } from "@/components/ui/DataTable";
import {
  ActionMenu,
  FilterToolbar,
  FormField,
  KPIStatCard,
  Modal,
  PageHeader,
  SearchInput,
} from "@/components/ui/Primitives";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { formatDateTimeVN } from "@/utils/formatters";

interface UserRow {
  id: string;
  username: string;
  email: string;
  full_name: string;
  roles: string[];
  is_active: boolean;
  token_version: number;
  must_change_password?: boolean;
  warehouse_ids?: string[];
  has_global_warehouse_scope?: boolean;
}

interface WarehouseOption {
  id: string;
  code: string;
  name: string;
}

export const UsersRolesPage: React.FC = () => {
  const { hasPermission } = useAuth();
  const { toast } = useToast();
  const qc = useQueryClient();
  const [activeTab, setActiveTab] = useState<"users" | "matrix">("users");
  const [search, setSearch] = useState("");
  const [roleFilter, setRoleFilter] = useState("");
  const [permSearch, setPermSearch] = useState("");
  const [moduleFilter, setModuleFilter] = useState("");

  // Create User Modal
  const [open, setOpen] = useState(false);
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("Password123!");
  const [roleCode, setRoleCode] = useState("RECEIVING_STAFF");

  // Force Password Reset Modal
  const [resetTarget, setResetTarget] = useState<UserRow | null>(null);
  const [resetMode, setResetMode] = useState<ForcePasswordResetMode>("require_change");
  const [resetRevokeSessions, setResetRevokeSessions] = useState(true);

  // User Sessions Modal
  const [sessionsTarget, setSessionsTarget] = useState<UserRow | null>(null);

  // Warehouse Scope Modal
  const [scopeTarget, setScopeTarget] = useState<UserRow | null>(null);
  const [globalScope, setGlobalScope] = useState(true);
  const [selectedWarehouseIds, setSelectedWarehouseIds] = useState<string[]>([]);

  const usersQ = useQuery({ queryKey: ["users"], queryFn: async () => apiRequest<UserRow[]>("/users?page_size=50") });
  const rolesQ = useQuery({
    queryKey: ["roles"],
    queryFn: async () => (await apiRequest<RoleCatalogItem[]>("/roles")).data,
  });
  const permsQ = useQuery({
    queryKey: ["permissions-catalog"],
    queryFn: async () => (await apiRequest<PermissionCatalogItem[]>("/permissions")).data,
    enabled: activeTab === "matrix" && hasPermission("user:read"),
  });
  const warehousesQ = useQuery({
    queryKey: ["warehouses"],
    queryFn: async () => (await apiRequest<WarehouseOption[]>("/warehouses")).data,
    enabled: hasPermission("warehouse:read") || hasPermission("user:update"),
  });

  const targetSessionsQ = useQuery({
    queryKey: ["user-sessions", sessionsTarget?.id],
    queryFn: async () =>
      (await apiRequest<UserSessionItem[]>(`/users/${sessionsTarget!.id}/sessions`)).data,
    enabled: Boolean(sessionsTarget?.id),
  });

  const createMut = useMutation({
    mutationFn: async () =>
      apiRequest("/users", {
        method: "POST",
        body: JSON.stringify({ username, email, full_name: fullName, password, role_codes: [roleCode] }),
      }),
    onSuccess: () => {
      toast("success", "Đã tạo tài khoản người dùng");
      setOpen(false);
      setUsername("");
      setEmail("");
      setFullName("");
      void qc.invalidateQueries({ queryKey: ["users"] });
    },
    onError: (err) => toast("error", "Lỗi tạo tài khoản", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const revokeMut = useMutation({
    mutationFn: async (id: string) => apiRequest(`/users/${id}/revoke-tokens`, { method: "POST" }),
    onSuccess: () => {
      toast("warning", "Đã thu hồi toàn bộ phiên đăng nhập", "token_version đã được tăng thêm 1");
      void qc.invalidateQueries({ queryKey: ["users"] });
      void qc.invalidateQueries({ queryKey: ["user-sessions", sessionsTarget?.id] });
    },
    onError: (err) => toast("error", "Lỗi", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const revokeUserSessionMut = useMutation({
    mutationFn: async ({ userId, sessionId }: { userId: string; sessionId: string }) =>
      apiRequest(`/users/${userId}/sessions/${sessionId}`, { method: "DELETE" }),
    onSuccess: () => {
      toast("success", "Đã thu hồi phiên đăng nhập của người dùng");
      void qc.invalidateQueries({ queryKey: ["user-sessions", sessionsTarget?.id] });
    },
    onError: (err) => toast("error", "Lỗi thu hồi phiên", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const forceResetMut = useMutation({
    mutationFn: async () =>
      apiRequest(`/users/${resetTarget!.id}/force-password-reset`, {
        method: "POST",
        body: JSON.stringify({
          mode: resetMode,
          revoke_sessions: resetRevokeSessions,
        }),
      }),
    onSuccess: () => {
      toast(
        "success",
        "Đã áp dụng yêu cầu đặt lại mật khẩu",
        `Tài khoản ${resetTarget?.username} đã được cập nhật chính sách bảo mật.`
      );
      setResetTarget(null);
      void qc.invalidateQueries({ queryKey: ["users"] });
    },
    onError: (err) => toast("error", "Không thể thực hiện", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const assignWarehousesMut = useMutation({
    mutationFn: async () =>
      apiRequest(`/users/${scopeTarget!.id}/warehouses`, {
        method: "PUT",
        body: JSON.stringify({
          warehouse_ids: globalScope ? [] : selectedWarehouseIds,
        }),
      }),
    onSuccess: () => {
      toast("success", "Đã cập nhật phạm vi kho truy cập");
      setScopeTarget(null);
      void qc.invalidateQueries({ queryKey: ["users"] });
    },
    onError: (err) => toast("error", "Lỗi cập nhật phạm vi kho", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const openScopeModal = (u: UserRow) => {
    const ids = u.warehouse_ids ?? [];
    const isGlobal = u.has_global_warehouse_scope ?? ids.length === 0;
    setScopeTarget(u);
    setGlobalScope(isGlobal);
    setSelectedWarehouseIds(ids);
  };

  const openForceResetModal = (u: UserRow) => {
    setResetTarget(u);
    setResetMode("require_change");
    setResetRevokeSessions(true);
  };

  const rows = usersQ.data?.data ?? [];
  const warehouses = warehousesQ.data ?? [];
  const warehouseById = useMemo(
    () => new Map(warehouses.map((w) => [w.id, w])),
    [warehouses]
  );

  const filteredRows = useMemo(() => {
    const q = search.trim().toLowerCase();
    return rows.filter((u) => {
      if (roleFilter && !u.roles.includes(roleFilter)) return false;
      if (!q) return true;
      return (
        u.username.toLowerCase().includes(q) ||
        u.full_name.toLowerCase().includes(q) ||
        u.email.toLowerCase().includes(q)
      );
    });
  }, [rows, search, roleFilter]);

  const activeCount = useMemo(() => rows.filter((u) => u.is_active).length, [rows]);

  const allPerms = permsQ.data ?? [];
  const visiblePerms = useMemo(() => filterPermissionsByFlags(allPerms, FEATURE_FLAGS), [allPerms]);
  const hiddenPermCount = Math.max(0, allPerms.length - visiblePerms.length);
  const rolePermSets = useMemo(() => {
    const map = new Map<string, Set<string>>();
    for (const r of rolesQ.data ?? []) {
      map.set(r.code, new Set(r.permissions ?? []));
    }
    return map;
  }, [rolesQ.data]);

  const groupedMatrix = useMemo(() => {
    const q = permSearch.trim().toLowerCase();
    const groups = new Map<string, PermissionCatalogItem[]>();
    for (const p of visiblePerms) {
      const modLabel = getModuleLabel(p.module_id, p.code, FEATURE_FLAGS);
      if (moduleFilter && modLabel !== moduleFilter) continue;
      if (
        q &&
        !p.code.toLowerCase().includes(q) &&
        !(p.description ?? "").toLowerCase().includes(q) &&
        !modLabel.toLowerCase().includes(q)
      ) {
        continue;
      }
      const list = groups.get(modLabel) ?? [];
      list.push(p);
      groups.set(modLabel, list);
    }
    return Array.from(groups.entries());
  }, [visiblePerms, permSearch, moduleFilter]);

  const matrixModules = useMemo(() => {
    const set = new Set<string>();
    for (const p of visiblePerms) {
      set.add(getModuleLabel(p.module_id, p.code, FEATURE_FLAGS));
    }
    return Array.from(set);
  }, [visiblePerms]);

  const columns: Column<UserRow>[] = [
    {
      key: "user",
      header: "Tài khoản",
      render: (r) => (
        <div className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-indigo-50 text-xs font-semibold text-indigo-700 dark:bg-indigo-950/70 dark:text-indigo-300">
            {r.full_name
              .split(" ")
              .slice(-2)
              .map((w) => w[0])
              .join("")
              .toUpperCase()}
          </div>
          <div>
            <div className="flex items-center gap-1.5">
              <p className="font-mono text-xs font-semibold text-slate-900 dark:text-white">{r.username}</p>
              {r.must_change_password && (
                <span className="rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800 dark:bg-amber-950/70 dark:text-amber-300">
                  Đổi MK
                </span>
              )}
            </div>
            <p className="text-[11px] text-slate-500">{r.email}</p>
          </div>
        </div>
      ),
    },
    { key: "name", header: "Họ tên", render: (r) => <span className="font-medium text-slate-900 dark:text-white">{r.full_name}</span> },
    {
      key: "roles",
      header: "Vai trò RBAC",
      render: (r) => <div className="flex flex-wrap gap-1">{r.roles.map((rl) => <StatusBadge key={rl} value={rl} />)}</div>,
    },
    {
      key: "scope",
      header: "Phạm vi kho",
      render: (r) => {
        const ids = r.warehouse_ids ?? [];
        const isGlobal = r.has_global_warehouse_scope ?? ids.length === 0;
        if (isGlobal || r.roles.includes("SUPER_ADMIN")) {
          return (
            <span className="inline-flex items-center rounded bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600 dark:bg-slate-800 dark:text-slate-300">
              Toàn hệ thống
            </span>
          );
        }
        return (
          <div className="flex flex-wrap gap-1">
            {ids.map((wid) => (
              <span
                key={wid}
                className="inline-flex items-center rounded bg-indigo-50 px-1.5 py-0.5 font-mono text-[10px] font-medium text-indigo-700 dark:bg-indigo-950/70 dark:text-indigo-300"
              >
                {warehouseById.get(wid)?.code ?? wid.slice(0, 8)}
              </span>
            ))}
          </div>
        );
      },
    },
    {
      key: "tv",
      header: "Token Ver",
      align: "right",
      render: (r) => <span className="font-mono text-xs text-slate-600 dark:text-slate-400">v{r.token_version}</span>,
    },
    { key: "status", header: "Trạng thái", render: (r) => <StatusBadge value={r.is_active} /> },
    {
      key: "act",
      header: "",
      align: "right",
      render: (r) => {
        const items = [];
        if (hasPermission("user:read")) {
          items.push({
            label: "Phiên đăng nhập",
            icon: <Laptop className="h-3.5 w-3.5" />,
            onClick: () => setSessionsTarget(r),
          });
        }
        if (hasPermission("user:update")) {
          items.push(
            {
              label: "Yêu cầu đặt lại mật khẩu",
              icon: <Mail className="h-3.5 w-3.5" />,
              onClick: () => openForceResetModal(r),
            },
            {
              label: "Phạm vi kho",
              icon: <Warehouse className="h-3.5 w-3.5" />,
              onClick: () => openScopeModal(r),
            },
            {
              label: "Thu hồi phiên",
              icon: <KeyRound className="h-3.5 w-3.5" />,
              danger: true,
              onClick: () => revokeMut.mutate(r.id),
            }
          );
        }
        return <ActionMenu label="Quản lý" items={items} />;
      },
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Người dùng & Phân quyền RBAC"
        subtitle="7 vai trò chuẩn, ma trận quyền theo phân hệ đang bật, quản lý phiên và phạm vi kho (MOD-17)"
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <div
              role="tablist"
              aria-label="Chuyển đổi giữa Tài khoản và Ma trận phân quyền"
              className="inline-flex rounded-lg border border-slate-200 bg-slate-100/80 p-0.5 text-xs dark:border-slate-800 dark:bg-slate-900"
            >
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === "users"}
                onClick={() => setActiveTab("users")}
                className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 font-medium transition-colors ${
                  activeTab === "users"
                    ? "bg-white text-indigo-700 shadow-subtle dark:bg-slate-800 dark:text-indigo-300"
                    : "text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-200"
                }`}
              >
                <Users className="h-3.5 w-3.5" /> Tài khoản Nhân sự
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === "matrix"}
                onClick={() => setActiveTab("matrix")}
                className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 font-medium transition-colors ${
                  activeTab === "matrix"
                    ? "bg-white text-indigo-700 shadow-subtle dark:bg-slate-800 dark:text-indigo-300"
                    : "text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-200"
                }`}
              >
                <TableProperties className="h-3.5 w-3.5" /> Ma trận Phân quyền RBAC
              </button>
            </div>

            {activeTab === "users" && hasPermission("user:create") && (
              <button onClick={() => setOpen(true)} className="btn-primary">
                <Plus className="h-4 w-4" /> Tạo tài khoản
              </button>
            )}
          </div>
        }
      />

      {activeTab === "matrix" ? (
        <div className="space-y-5">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            <KPIStatCard
              label="Quyền đang hiển thị"
              value={visiblePerms.length}
              subtext={
                hiddenPermCount > 0
                  ? `Đã ẩn ${hiddenPermCount} quyền thuộc phân hệ đang tắt cờ (vẫn bảo toàn trong DB)`
                  : "Đang bật toàn bộ 86 quyền trong hệ thống"
              }
              icon={<Shield className="h-4 w-4" />}
              accent="indigo"
            />
            <KPIStatCard
              label="Vai trò RBAC chuẩn"
              value={rolesQ.data?.length ?? 7}
              subtext="SA · WM · IC · RS · PDS · QC · VA"
              icon={<UserCheck className="h-4 w-4" />}
              accent="emerald"
            />
            <KPIStatCard
              label="Phân hệ nghiệp vụ bật"
              value={matrixModules.length}
              subtext="Tự động đồng bộ theo Feature Flags"
              icon={<TableProperties className="h-4 w-4" />}
              accent="teal"
            />
          </div>

          <FilterToolbar>
            <SearchInput
              value={permSearch}
              onChange={setPermSearch}
              placeholder="Tìm mã quyền (vd: inbound:receive) hoặc mô tả..."
              className="w-full sm:w-72"
            />
            <select
              aria-label="Lọc theo phân hệ RBAC"
              value={moduleFilter}
              onChange={(e) => setModuleFilter(e.target.value)}
              className="input-base w-full sm:w-64"
            >
              <option value="">Tất cả phân hệ đang bật</option>
              {matrixModules.map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </select>
            {(permSearch || moduleFilter) && (
              <button
                type="button"
                onClick={() => {
                  setPermSearch("");
                  setModuleFilter("");
                }}
                className="btn-ghost text-xs"
              >
                Xóa bộ lọc
              </button>
            )}
          </FilterToolbar>

          <div className="card-base overflow-hidden">
            <div className="overflow-x-auto">
              <table className="min-w-full text-left text-xs">
                <thead className="border-b border-slate-200 bg-slate-50/90 text-[11px] font-semibold uppercase tracking-wider text-slate-600 dark:border-slate-800 dark:bg-slate-900/70 dark:text-slate-300">
                  <tr>
                    <th className="py-3 pl-5 pr-3">Mã quyền & Mô tả</th>
                    <th className="px-2 py-3 text-center">Loại</th>
                    {ROLE_SHORT_LABELS.map((rl) => (
                      <th key={rl.code} title={`${rl.code} — ${rl.title}`} className="px-2.5 py-3 text-center">
                        {rl.short}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800/80">
                  {groupedMatrix.map(([modTitle, items]) => (
                    <React.Fragment key={modTitle}>
                      <tr className="bg-slate-50/60 dark:bg-slate-800/40">
                        <td colSpan={2 + ROLE_SHORT_LABELS.length} className="px-5 py-2 text-[11px] font-semibold text-indigo-700 dark:text-indigo-300">
                          {modTitle} ({items.length} quyền)
                        </td>
                      </tr>
                      {items.map((perm) => (
                        <tr key={perm.code} className="hover:bg-slate-50/70 dark:hover:bg-slate-800/30">
                          <td className="py-2.5 pl-5 pr-3">
                            <p className="font-mono text-xs font-semibold text-slate-900 dark:text-white">{perm.code}</p>
                            <p className="text-[11px] text-slate-500">{perm.description}</p>
                          </td>
                          <td className="px-2 py-2.5 text-center">
                            <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-slate-600 dark:bg-slate-800 dark:text-slate-300">
                              {perm.action}
                            </span>
                          </td>
                          {ROLE_SHORT_LABELS.map((rl) => {
                            const granted = rolePermSets.get(rl.code)?.has(perm.code) ?? false;
                            return (
                              <td key={rl.code} className="px-2.5 py-2.5 text-center">
                                {granted ? (
                                  <span
                                    aria-label={`${rl.code} có quyền ${perm.code}`}
                                    className="inline-flex h-5 w-5 items-center justify-center rounded-full bg-emerald-50 text-emerald-600 dark:bg-emerald-950/60 dark:text-emerald-400"
                                  >
                                    <Check className="h-3.5 w-3.5" />
                                  </span>
                                ) : (
                                  <span className="text-slate-300 dark:text-slate-700">—</span>
                                )}
                              </td>
                            );
                          })}
                        </tr>
                      ))}
                    </React.Fragment>
                  ))}
                  {groupedMatrix.length === 0 && (
                    <tr>
                      <td colSpan={2 + ROLE_SHORT_LABELS.length} className="py-8 text-center text-slate-400">
                        {permsQ.isLoading ? "Đang tải ma trận phân quyền..." : "Không có quyền nào khớp bộ lọc."}
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      ) : (
        <>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <KPIStatCard label="Tổng tài khoản" value={rows.length} hint="Nhân sự trên hệ thống" icon={<Users className="h-4 w-4" />} accent="indigo" />
        <KPIStatCard label="Đang hoạt động" value={activeCount} hint="Tài khoản được phép đăng nhập" icon={<UserCheck className="h-4 w-4" />} accent="emerald" />
        <KPIStatCard label="Vai trò RBAC chuẩn" value={rolesQ.data?.length ?? 7} hint="Phân quyền chi tiết theo module" icon={<Shield className="h-4 w-4" />} accent="teal" />
      </div>

      <FilterToolbar>
        <SearchInput value={search} onChange={setSearch} placeholder="Tìm theo username, họ tên hoặc email..." className="w-full sm:w-72" />
        <select value={roleFilter} onChange={(e) => setRoleFilter(e.target.value)} className="input-base w-full sm:w-52">
          <option value="">Tất cả vai trò RBAC</option>
          {rolesQ.data?.map((r) => (
            <option key={r.code} value={r.code}>{r.code} — {r.name}</option>
          ))}
        </select>
        {(search || roleFilter) && (
          <button type="button" onClick={() => { setSearch(""); setRoleFilter(""); }} className="btn-ghost text-xs">
            Xóa bộ lọc
          </button>
        )}
      </FilterToolbar>

      <DataTable
        columns={columns}
        data={filteredRows}
        rowKey={(r) => r.id}
        loading={usersQ.isLoading}
        error={usersQ.error instanceof Error ? usersQ.error.message : null}
        onRetry={() => void usersQ.refetch()}
      />
        </>
      )}

      {/* Create User Modal */}
      <Modal open={open} title="Tạo tài khoản mới" subtitle="Cấp quyền truy cập theo vai trò RBAC chuẩn" onClose={() => setOpen(false)}>
        <form onSubmit={(e) => { e.preventDefault(); createMut.mutate(); }} className="space-y-4">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <FormField label="Username" required>
              <input value={username} onChange={(e) => setUsername(e.target.value)} className="input-base font-mono" required />
            </FormField>
            <FormField label="Email" required>
              <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} className="input-base" required />
            </FormField>
          </div>
          <FormField label="Họ và tên" required>
            <input value={fullName} onChange={(e) => setFullName(e.target.value)} className="input-base" required />
          </FormField>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <FormField label="Mật khẩu" required helper="Tối thiểu 8 ký tự">
              <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} className="input-base" minLength={8} required />
            </FormField>
            <FormField label="Vai trò RBAC" required>
              <select value={roleCode} onChange={(e) => setRoleCode(e.target.value)} className="input-base">
                {rolesQ.data?.map((r) => <option key={r.code} value={r.code}>{r.code} — {r.name}</option>)}
              </select>
            </FormField>
          </div>
          <div className="flex justify-end gap-2 border-t border-slate-100 pt-4 dark:border-slate-800">
            <button type="button" onClick={() => setOpen(false)} className="btn-secondary">Hủy</button>
            <button type="submit" disabled={createMut.isPending} className="btn-primary">Tạo tài khoản</button>
          </div>
        </form>
      </Modal>

      {/* Force Password Reset Modal */}
      <Modal
        open={Boolean(resetTarget)}
        title="Yêu cầu đặt lại mật khẩu"
        subtitle={resetTarget ? `${resetTarget.full_name} (${resetTarget.username})` : undefined}
        onClose={() => setResetTarget(null)}
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            forceResetMut.mutate();
          }}
          className="space-y-4"
        >
          <div className="flex items-start gap-2.5 rounded-lg border border-amber-200 bg-amber-50/70 p-3 text-xs text-amber-900 dark:border-amber-900/60 dark:bg-amber-950/40 dark:text-amber-200">
            <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
            <p>
              Quản trị viên không thể xem hay đặt mật khẩu dạng văn bản rõ của người dùng. Hệ thống sẽ ép đổi mật khẩu khi đăng nhập hoặc gửi liên kết đặt lại bảo mật qua email.
            </p>
          </div>

          <FormField label="Hình thức xử lý" required>
            <div className="space-y-2">
              <label className="flex cursor-pointer items-start gap-2.5 rounded-lg border border-slate-200 p-3 text-xs hover:bg-slate-50 dark:border-slate-700 dark:hover:bg-slate-800/50">
                <input
                  type="radio"
                  name="reset-mode"
                  value="require_change"
                  checked={resetMode === "require_change"}
                  onChange={() => setResetMode("require_change")}
                  className="mt-0.5"
                />
                <div>
                  <p className="font-semibold text-slate-900 dark:text-slate-100">
                    Bắt buộc đổi mật khẩu ở lần đăng nhập tiếp theo
                  </p>
                  <p className="text-slate-500">Đặt cờ must_change_password = true cho tài khoản.</p>
                </div>
              </label>

              <label className="flex cursor-pointer items-start gap-2.5 rounded-lg border border-slate-200 p-3 text-xs hover:bg-slate-50 dark:border-slate-700 dark:hover:bg-slate-800/50">
                <input
                  type="radio"
                  name="reset-mode"
                  value="send_reset_link"
                  checked={resetMode === "send_reset_link"}
                  onChange={() => setResetMode("send_reset_link")}
                  className="mt-0.5"
                  disabled={!resetTarget?.is_active}
                />
                <div>
                  <p className="font-semibold text-slate-900 dark:text-slate-100">
                    Gửi liên kết đặt lại mật khẩu qua Email
                  </p>
                  <p className="text-slate-500">
                    Gửi email chứa token dùng một lần (hiệu lực 20 phút) tới {resetTarget?.email}.
                  </p>
                </div>
              </label>

              <label className="flex cursor-pointer items-start gap-2.5 rounded-lg border border-slate-200 p-3 text-xs hover:bg-slate-50 dark:border-slate-700 dark:hover:bg-slate-800/50">
                <input
                  type="radio"
                  name="reset-mode"
                  value="both"
                  checked={resetMode === "both"}
                  onChange={() => setResetMode("both")}
                  className="mt-0.5"
                  disabled={!resetTarget?.is_active}
                />
                <div>
                  <p className="font-semibold text-slate-900 dark:text-slate-100">
                    Kết hợp cả hai (Ép đổi mật khẩu + Gửi liên kết Email)
                  </p>
                  <p className="text-slate-500">Áp dụng cho sự cố bảo mật khẩn cấp.</p>
                </div>
              </label>
            </div>
          </FormField>

          <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-700 dark:text-slate-300">
            <input
              type="checkbox"
              checked={resetRevokeSessions}
              onChange={(e) => setResetRevokeSessions(e.target.checked)}
              className="h-4 w-4 rounded border-slate-300 text-indigo-600"
            />
            <span>Thu hồi ngay tất cả phiên đăng nhập hiện có của người dùng</span>
          </label>

          <div className="flex justify-end gap-2 border-t border-[var(--border-hairline)] pt-4">
            <button type="button" onClick={() => setResetTarget(null)} className="btn-secondary">
              Hủy
            </button>
            <button type="submit" disabled={forceResetMut.isPending} className="btn-primary">
              {forceResetMut.isPending ? "Đang xử lý..." : "Xác nhận yêu cầu"}
            </button>
          </div>
        </form>
      </Modal>

      {/* User Active Sessions Modal */}
      <Modal
        open={Boolean(sessionsTarget)}
        title="Phiên đăng nhập của người dùng"
        subtitle={sessionsTarget ? `${sessionsTarget.full_name} (${sessionsTarget.username})` : undefined}
        maxWidth="max-w-2xl"
        onClose={() => setSessionsTarget(null)}
      >
        <div className="space-y-4">
          <div className="flex items-center justify-between">
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Danh sách các phiên đang hoạt động trên hệ thống.
            </p>
            {hasPermission("user:update") && sessionsTarget && (
              <button
                type="button"
                disabled={revokeMut.isPending}
                onClick={() => revokeMut.mutate(sessionsTarget.id)}
                className="btn-danger px-2.5 py-1.5 text-xs"
              >
                <KeyRound className="h-3.5 w-3.5" /> Thu hồi tất cả phiên
              </button>
            )}
          </div>

          <DataTable
            columns={[
              {
                key: "device",
                header: "Thiết bị",
                render: (s: UserSessionItem) => (
                  <div>
                    <p className="text-xs font-medium text-slate-900 dark:text-slate-100">
                      {s.device_label || "Trình duyệt Web"}
                    </p>
                    <p className="font-mono text-[11px] text-slate-400">{s.ip_address || "—"}</p>
                  </div>
                ),
              },
              {
                key: "remember",
                header: "Loại phiên",
                render: (s: UserSessionItem) => (
                  <span className="text-xs text-slate-600 dark:text-slate-300">
                    {s.remember_me ? "Remember Me (30d)" : "Phiên trình duyệt"}
                  </span>
                ),
              },
              {
                key: "activity",
                header: "Hoạt động gần nhất",
                render: (s: UserSessionItem) => (
                  <span className="text-xs text-slate-600 dark:text-slate-300">
                    {formatDateTimeVN(s.last_activity_at)}
                  </span>
                ),
              },
              {
                key: "revoke",
                header: "",
                align: "right",
                render: (s: UserSessionItem) =>
                  hasPermission("user:update") && sessionsTarget ? (
                    <button
                      type="button"
                      disabled={revokeUserSessionMut.isPending}
                      onClick={() =>
                        revokeUserSessionMut.mutate({ userId: sessionsTarget.id, sessionId: s.id })
                      }
                      className="btn-secondary px-2 py-1 text-xs text-red-600 dark:text-red-400"
                    >
                      <Trash2 className="h-3 w-3" /> Thu hồi
                    </button>
                  ) : null,
              },
            ]}
            data={targetSessionsQ.data ?? []}
            rowKey={(s) => s.id}
            loading={targetSessionsQ.isLoading}
            error={targetSessionsQ.error instanceof Error ? targetSessionsQ.error.message : null}
            onRetry={() => void targetSessionsQ.refetch()}
            emptyTitle="Người dùng hiện không có phiên đăng nhập nào"
          />
        </div>
      </Modal>

      {/* Warehouse Scope Selector Modal */}
      <Modal
        open={Boolean(scopeTarget)}
        title="Phạm vi kho truy cập (Data Scope)"
        subtitle={scopeTarget ? `${scopeTarget.full_name} (${scopeTarget.username})` : undefined}
        onClose={() => setScopeTarget(null)}
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            assignWarehousesMut.mutate();
          }}
          className="space-y-4"
        >
          <label className="flex cursor-pointer items-center gap-2.5 rounded-lg border border-slate-200 p-3 text-xs dark:border-slate-700">
            <input
              type="checkbox"
              checked={globalScope}
              onChange={(e) => setGlobalScope(e.target.checked)}
              className="h-4 w-4 rounded border-slate-300 text-indigo-600"
            />
            <div>
              <p className="font-semibold text-slate-900 dark:text-slate-100">
                Toàn bộ kho (Global Warehouse Scope)
              </p>
              <p className="text-slate-500">
                Cho phép truy cập dữ liệu tất cả nhà kho (SUPER_ADMIN luôn có phạm vi toàn hệ thống).
              </p>
            </div>
          </label>

          {!globalScope && (
            <div className="space-y-2">
              <p className="text-xs font-medium text-slate-700 dark:text-slate-300">
                Chọn các kho được phép truy cập:
              </p>
              <div className="max-h-56 space-y-1.5 overflow-y-auto rounded-lg border border-slate-200 p-2.5 dark:border-slate-700">
                {warehouses.length === 0 ? (
                  <p className="text-xs text-slate-500">Không tải được danh sách kho.</p>
                ) : (
                  warehouses.map((w) => {
                    const checked = selectedWarehouseIds.includes(w.id);
                    return (
                      <label
                        key={w.id}
                        className="flex cursor-pointer items-center gap-2.5 rounded-md px-2 py-1.5 text-xs hover:bg-slate-50 dark:hover:bg-slate-800/60"
                      >
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={(e) => {
                            if (e.target.checked) {
                              setSelectedWarehouseIds((prev) => [...prev, w.id]);
                            } else {
                              setSelectedWarehouseIds((prev) => prev.filter((id) => id !== w.id));
                            }
                          }}
                          className="h-4 w-4 rounded border-slate-300 text-indigo-600"
                        />
                        <span className="font-mono font-semibold text-indigo-700 dark:text-indigo-400">
                          {w.code}
                        </span>
                        <span className="text-slate-700 dark:text-slate-200">{w.name}</span>
                      </label>
                    );
                  })
                )}
              </div>
            </div>
          )}

          <div className="flex justify-end gap-2 border-t border-[var(--border-hairline)] pt-4">
            <button type="button" onClick={() => setScopeTarget(null)} className="btn-secondary">
              Hủy
            </button>
            <button
              type="submit"
              disabled={assignWarehousesMut.isPending || (!globalScope && selectedWarehouseIds.length === 0)}
              className="btn-primary"
            >
              {assignWarehousesMut.isPending ? "Đang lưu..." : "Lưu phạm vi kho"}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
};
