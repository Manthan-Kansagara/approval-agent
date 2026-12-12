import { Link, Navigate, useLocation } from "react-router-dom";
import type { ReactNode } from "react";

import type { UserRole } from "../api/types";
import { useAuth } from "../hooks/useAuth";
import { cx, focusRing } from "../lib/uiUtils";
import { LockIcon } from "./icons";

export function ProtectedRoute({
  children,
  allowedRoles,
}: {
  children: ReactNode;
  allowedRoles?: UserRole[];
}) {
  const { user, isAuthenticated, isInitializing } = useAuth();
  const location = useLocation();

  if (isInitializing) {
    return (
      <div
        role="status"
        className="flex min-h-[40vh] items-center justify-center text-sm text-slate-500 dark:text-slate-400"
      >
        Restoring session...
      </div>
    );
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" replace state={{ from: location }} />;
  }

  if (allowedRoles && (!user || !allowedRoles.includes(user.role))) {
    return (
      <div className="flex min-h-[60vh] items-center justify-center px-4">
        <div
          role="alert"
          className="max-w-md rounded-2xl border border-slate-200 bg-white p-6 text-center shadow-xs dark:border-slate-800 dark:bg-slate-900"
        >
          <span className="mx-auto mb-3 flex h-11 w-11 items-center justify-center rounded-full bg-amber-50 text-amber-700 dark:bg-amber-950/60 dark:text-amber-300">
            <LockIcon size={20} />
          </span>
          <h1 className="text-lg font-semibold text-slate-900 dark:text-slate-100">
            Access restricted
          </h1>
          <p className="mt-1.5 text-sm text-slate-600 dark:text-slate-400">
            Your current role ({user?.role ?? "unknown"}) does not have permission to view this
            page.
          </p>
          <Link
            to="/runs"
            className={cx(
              "mt-4 inline-flex items-center rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700 dark:bg-indigo-500 dark:hover:bg-indigo-600",
              focusRing,
            )}
          >
            Go to My Runs
          </Link>
        </div>
      </div>
    );
  }

  return <>{children}</>;
}
