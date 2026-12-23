import React from "react";
import { Link, useLocation } from "react-router-dom";
import { ChevronRight, Home } from "lucide-react";
import { findNavMeta } from "./navConfig";

export const Breadcrumbs: React.FC = () => {
  const { pathname, search } = useLocation();
  const meta = findNavMeta(pathname, search);

  return (
    <nav aria-label="Breadcrumb" className="flex items-center gap-1.5 text-xs">
      <Link
        to="/dashboard"
        className="flex items-center gap-1 text-slate-400 transition-colors hover:text-slate-700 dark:hover:text-slate-200"
      >
        <Home className="h-3.5 w-3.5" />
        <span className="hidden md:inline font-medium">SmartWMS</span>
      </Link>
      {meta && (
        <>
          <ChevronRight className="h-3.5 w-3.5 text-slate-300 dark:text-slate-600" />
          <span className="hidden sm:inline text-slate-400 dark:text-slate-500">
            <span className="font-mono text-[11px] font-semibold text-indigo-500 dark:text-indigo-400">
              {meta.groupCode}
            </span>{" "}
            · {meta.groupTitle}
          </span>
          <ChevronRight className="hidden sm:inline h-3.5 w-3.5 text-slate-300 dark:text-slate-600" />
          <span className="font-semibold text-slate-800 dark:text-slate-100">{meta.itemLabel}</span>
        </>
      )}
    </nav>
  );
};
