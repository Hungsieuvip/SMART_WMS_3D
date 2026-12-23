import React, { useState } from "react";
import { Outlet, useLocation } from "react-router-dom";
import { AppSidebar } from "./AppSidebar";
import { AppHeader } from "./AppHeader";

export const MainLayout: React.FC = () => {
  const { pathname } = useLocation();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [collapsed, setCollapsed] = useState<boolean>(() => {
    try {
      return localStorage.getItem("wms_sidebar_collapsed") === "true";
    } catch {
      return false;
    }
  });

  const handleToggleCollapse = () => {
    setCollapsed((prev) => {
      const next = !prev;
      try {
        localStorage.setItem("wms_sidebar_collapsed", String(next));
      } catch {
        // ignore storage errors
      }
      return next;
    });
  };

  const isFullBleed = pathname.startsWith("/digital-twin");

  return (
    <div className="flex h-screen overflow-hidden bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      <AppSidebar
        collapsed={collapsed}
        onToggleCollapse={handleToggleCollapse}
        mobileOpen={mobileOpen}
        onCloseMobile={() => setMobileOpen(false)}
      />

      <div className="flex flex-1 flex-col overflow-hidden min-w-0">
        <AppHeader onOpenMobileMenu={() => setMobileOpen(true)} />
        <main className={`flex-1 overflow-y-auto ${isFullBleed ? "p-3 lg:p-4" : "p-4 sm:p-6 lg:p-8"}`}>
          <div className={isFullBleed ? "h-full w-full" : "mx-auto w-full max-w-[1440px]"}>
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  );
};
