import { Link } from "react-router-dom";
import { cx, focusRing } from "../lib/uiUtils";

export function NotFoundPage() {
  return (
    <div className="flex min-h-dvh flex-col items-center justify-center bg-slate-50 px-4 text-center dark:bg-slate-950">
      <p className="text-xs font-semibold uppercase tracking-widest text-indigo-600 dark:text-indigo-400">
        404
      </p>
      <h1 className="mt-2 text-2xl font-semibold text-slate-900 dark:text-slate-100">
        Page not found
      </h1>
      <p className="mt-2 max-w-sm text-sm text-slate-600 dark:text-slate-400">
        The page you requested does not exist.
      </p>
      <Link
        to="/runs"
        className={cx(
          "mt-6 rounded-xl bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700",
          focusRing,
        )}
      >
        Go to My Runs
      </Link>
    </div>
  );
}
