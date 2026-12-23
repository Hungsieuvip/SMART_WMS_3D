import React from "react";
import { Link, useLocation } from "react-router-dom";
import { Boxes, PanelLeftClose, PanelLeftOpen, X } from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import { getVisibleNavGroups, isNavItemActive } from "./navConfig";

interface AppSidebarProps {
  collapsed: boolean;
  onToggleCollapse: () => void;
  mobileOpen: boolean;
  onCloseMobile: () => void;
}

export const AppSidebar: React.FC<AppSidebarProps> = ({
  collapsed,
  onToggleCollapse,
  mobileOpen,
  onCloseMobile,
}) => {
  const { hasPermission } = useAuth();
  const location = useLocation();

  const visibleGroups = getVisibleNavGroups();

  const renderNavList = (isCollapsed: boolean) => (
    <nav className="flex-1 space-y-4 overflow-y-auto px-2.5 py-3.5" aria-label="Điều hướng chính">
      {visibleGroups.map((group) => {
        const visibleItems = group.items.filter((i) => hasPermission(i.perm));
        if (visibleItems.length === 0) return null;
        return (
          <div key={group.code}>
            {!isCollapsed ? (
              <p className="mb-1 flex items-center gap-1.5 px-2.5 text-[10px] font-semibold uppercase tracking-[0.07em] text-slate-400 dark:text-slate-500">
                <span className="font-mono text-[9.5px] font-bold text-indigo-500/90 dark:text-indigo-400/90">
                  {group.code}
                </span>
                <span aria-hidden="true" className="text-slate-300 dark:text-slate-700">·</span>
                <span className="truncate">{group.title}</span>
              </p>
            ) : (
              <div className="mx-auto my-2 h-px w-6 bg-slate-200 dark:bg-slate-800" />
            )}
            <div className="space-y-0.5">
              {visibleItems.map((item) => {
                const isActive = isNavItemActive(item, location.pathname, location.search);
                return (
                  <Link
                    key={`${group.code}-${item.to}`}
                    to={item.to}
                    title={isCollapsed ? `${group.code} · ${item.label}` : undefined}
                    aria-current={isActive ? "page" : undefined}
                    onClick={onCloseMobile}
                    className={`group relative flex items-center rounded-lg text-[13px] font-medium transition-colors duration-150 ${
                      isCollapsed ? "justify-center px-2 py-2" : "gap-2.5 px-2.5 py-1.5"
                    } ${
                      isActive
                        ? "bg-indigo-50/90 text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300"
                        : "text-slate-600 hover:bg-slate-100/80 hover:text-slate-900 dark:text-slate-400 dark:hover:bg-slate-800/60 dark:hover:text-slate-100"
                    }`}
                  >
                    {isActive && !isCollapsed && (
                      <span
                        className="absolute left-0 top-1.5 bottom-1.5 w-[3px] rounded-r-full bg-indigo-600 dark:bg-indigo-400"
                        aria-hidden="true"
                      />
                    )}
                    <span
                      className={`shrink-0 ${
                        isActive
                          ? "text-indigo-600 dark:text-indigo-400"
                          : "text-slate-400 group-hover:text-slate-600 dark:text-slate-500 dark:group-hover:text-slate-300"
                      }`}
                    >
                      {item.icon}
                    </span>
                    {!isCollapsed && <span className="truncate">{item.label}</span>}
                  </Link>
                );
              })}
            </div>
          </div>
        );
      })}
    </nav>
  );

  return (
    <>
      {/* Desktop Sidebar */}
      <aside
        className={`hidden lg:flex lg:flex-col shrink-0 border-r border-[var(--border-hairline)] bg-[var(--bg-sidebar)] transition-[width] duration-200 ${
          collapsed ? "lg:w-[68px]" : "lg:w-64"
        }`}
      >
        <div
          className={`flex h-14 items-center border-b border-[var(--border-hairline)] ${
            collapsed ? "justify-center px-2" : "justify-between px-4"
          }`}
        >
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-navy-900 text-white shadow-subtle dark:bg-indigo-600">
              <Boxes className="h-4 w-4" />
            </div>
            {!collapsed && (
              <div className="min-w-0 leading-tight">
                <p className="truncate text-sm font-semibold tracking-tight text-slate-900 dark:text-slate-50">
                  SmartWMS <span className="text-indigo-600 dark:text-indigo-400">3D</span>
                </p>
                <p className="truncate text-[10px] font-medium text-slate-400">
                  Enterprise Logistics OS
                </p>
              </div>
            )}
          </div>
          {!collapsed && (
            <button
              type="button"
              onClick={onToggleCollapse}
              title="Thu gọn thanh điều hướng"
              aria-label="Thu gọn thanh điều hướng"
              className="rounded-md p-1.5 text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-700 dark:hover:bg-slate-800 dark:hover:text-slate-200"
            >
              <PanelLeftClose className="h-4 w-4" />
            </button>
          )}
        </div>

        {renderNavList(collapsed)}

        {collapsed && (
          <div className="flex justify-center border-t border-[var(--border-hairline)] py-2.5">
            <button
              type="button"
              onClick={onToggleCollapse}
              title="Mở rộng thanh điều hướng"
              aria-label="Mở rộng thanh điều hướng"
              className="rounded-lg p-2 text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-700 dark:hover:bg-slate-800 dark:hover:text-slate-200"
            >
              <PanelLeftOpen className="h-4 w-4" />
            </button>
          </div>
        )}
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="animate-fade-in fixed inset-0 z-50 flex lg:hidden">
          <div className="fixed inset-0 bg-slate-950/55 backdrop-blur-[2px]" onClick={onCloseMobile} />
          <aside className="relative z-10 flex w-72 max-w-[85vw] flex-col border-r border-[var(--border-hairline)] bg-[var(--bg-sidebar)] shadow-2xl">
            <div className="flex h-14 items-center justify-between border-b border-[var(--border-hairline)] px-4">
              <div className="flex items-center gap-2.5">
                <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-navy-900 text-white dark:bg-indigo-600">
                  <Boxes className="h-4 w-4" />
                </div>
                <span className="text-sm font-semibold text-slate-900 dark:text-white">
                  SmartWMS <span className="text-indigo-600 dark:text-indigo-400">3D</span>
                </span>
              </div>
              <button
                type="button"
                onClick={onCloseMobile}
                aria-label="Đóng menu"
                className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700 dark:hover:bg-slate-800"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            {renderNavList(false)}
          </aside>
        </div>
      )}
    </>
  );
};

