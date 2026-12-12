import { useState } from "react";
import { Link } from "react-router-dom";

import type { RunState } from "../api/types";
import { EmptyState } from "../components/EmptyState";
import { ErrorState } from "../components/ErrorState";
import {
  ChevronLeftIcon,
  ChevronRightIcon,
  ClipboardCheckIcon,
  LoaderIcon,
  RefreshIcon,
} from "../components/icons";
import { Layout } from "../components/Layout";
import { RunStateBadge } from "../components/StatusBadge";
import { useAuth } from "../hooks/useAuth";
import { useRunsList } from "../hooks/useRuns";
import { cx, focusRing, formatDateTime } from "../lib/uiUtils";

const PAGE_LIMIT = 10;

const QUEUE_FILTERS: Array<{ value: RunState | ""; label: string }> = [
  { value: "awaiting_approval", label: "Awaiting Approval" },
  { value: "failed", label: "Failed" },
  { value: "needs_manual_review", label: "Manual Review" },
  { value: "", label: "All Runs" },
];

export function ReviewQueuePage() {
  const { user } = useAuth();
  const [stateFilter, setStateFilter] = useState<RunState | "">("awaiting_approval");
  const [offset, setOffset] = useState(0);

  const queueQuery = useRunsList({
    state: stateFilter,
    limit: PAGE_LIMIT,
    offset,
  });

  const data = queueQuery.data;
  const items = data?.items ?? [];
  const total = data?.total ?? 0;
  const hasPrev = offset > 0;
  const hasNext = offset + items.length < total;

  function handleFilterChange(next: RunState | "") {
    setStateFilter(next);
    setOffset(0);
  }

  return (
    <Layout
      title="Review Queue"
      actions={
        <button
          type="button"
          onClick={() => void queueQuery.refetch()}
          disabled={queueQuery.isFetching}
          className={cx(
            "inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700",
            focusRing,
          )}
        >
          <RefreshIcon size={14} className={queueQuery.isFetching ? "animate-spin" : undefined} />
          <span>Refresh</span>
        </button>
      }
    >
      <div className="space-y-4">
        <div
          role="group"
          aria-label="Queue status filter"
          className="flex flex-wrap items-center gap-2 rounded-xl border border-slate-200 bg-white px-4 py-3 dark:border-slate-800 dark:bg-slate-900"
        >
          {QUEUE_FILTERS.map((tab) => {
            const active = stateFilter === tab.value;
            return (
              <button
                key={tab.label}
                type="button"
                aria-pressed={active}
                onClick={() => handleFilterChange(tab.value)}
                className={cx(
                  "rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors",
                  active
                    ? "bg-indigo-600 text-white dark:bg-indigo-500"
                    : "bg-slate-100 text-slate-700 hover:bg-slate-200 dark:bg-slate-800 dark:text-slate-300 dark:hover:bg-slate-700",
                  focusRing,
                )}
              >
                {tab.label}
              </button>
            );
          })}
        </div>

        {queueQuery.isLoading ? (
          <div
            role="status"
            aria-label="Loading review queue"
            className="flex items-center justify-center gap-2 rounded-xl border border-slate-200 bg-white py-12 text-sm text-slate-500 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-400"
          >
            <LoaderIcon size={18} className="animate-spin text-indigo-600 dark:text-indigo-400" />
            <span>Loading review queue...</span>
          </div>
        ) : queueQuery.isError ? (
          <ErrorState
            title="Could not load review queue"
            description={
              queueQuery.error instanceof Error
                ? queueQuery.error.message
                : "An unexpected error occurred while loading the review queue."
            }
            onRetry={() => void queueQuery.refetch()}
          />
        ) : items.length === 0 ? (
          <EmptyState
            icon={<ClipboardCheckIcon size={22} />}
            title="Review queue is clear"
            description={
              stateFilter === "awaiting_approval"
                ? "There are no workflow runs currently awaiting human approval."
                : "No workflow runs matched this filter."
            }
            action={
              stateFilter !== "" ? (
                <button
                  type="button"
                  onClick={() => handleFilterChange("")}
                  className={cx(
                    "rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700",
                    focusRing,
                  )}
                >
                  View all runs
                </button>
              ) : undefined
            }
          />
        ) : (
          <div className="space-y-3">
            <ul className="space-y-3">
              {items.map((run) => {
                const isOwnRun = user?.id === run.requester_id;
                const requiresAdmin = Boolean(run.proposed_action?.requires_admin_approval);
                return (
                  <li
                    key={run.id}
                    className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs dark:border-slate-800 dark:bg-slate-900"
                  >
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div className="min-w-0 flex-1 space-y-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <RunStateBadge state={run.state} />
                          {run.proposed_action ? (
                            <span className="rounded-md bg-indigo-50 px-2 py-0.5 text-xs font-semibold text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300">
                              {run.proposed_action.action_type}
                            </span>
                          ) : null}
                          {requiresAdmin ? (
                            <span className="rounded-md bg-amber-50 px-2 py-0.5 text-xs font-medium text-amber-800 dark:bg-amber-950/60 dark:text-amber-300">
                              Admin threshold
                            </span>
                          ) : null}
                          {isOwnRun ? (
                            <span className="rounded-md bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-600 dark:bg-slate-800 dark:text-slate-300">
                              Submitted by you (cannot self-approve)
                            </span>
                          ) : null}
                        </div>

                        <p className="line-clamp-2 text-sm font-medium text-slate-900 dark:text-slate-100">
                          {run.input_text}
                        </p>

                        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-500 dark:text-slate-400">
                          <span>Submitted {formatDateTime(run.created_at)}</span>
                          <span className="font-mono text-[11px]">{run.id.slice(0, 8)}</span>
                        </div>
                      </div>

                      <Link
                        to={`/runs/${run.id}`}
                        className={cx(
                          "inline-flex shrink-0 items-center gap-1 rounded-lg bg-indigo-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700 dark:bg-indigo-500 dark:hover:bg-indigo-600",
                          focusRing,
                        )}
                      >
                        <span>Inspect & Decide</span>
                        <ChevronRightIcon size={14} />
                      </Link>
                    </div>
                  </li>
                );
              })}
            </ul>

            <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-xs text-slate-600 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-400">
              <span>
                Showing {offset + 1}–{offset + items.length} of {total} runs
              </span>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  disabled={!hasPrev}
                  onClick={() => setOffset(Math.max(0, offset - PAGE_LIMIT))}
                  className={cx(
                    "inline-flex items-center gap-1 rounded-lg border border-slate-300 px-2.5 py-1 font-medium text-slate-700 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800",
                    focusRing,
                  )}
                >
                  <ChevronLeftIcon size={14} />
                  <span>Previous</span>
                </button>
                <button
                  type="button"
                  disabled={!hasNext}
                  onClick={() => setOffset(offset + PAGE_LIMIT)}
                  className={cx(
                    "inline-flex items-center gap-1 rounded-lg border border-slate-300 px-2.5 py-1 font-medium text-slate-700 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800",
                    focusRing,
                  )}
                >
                  <span>Next</span>
                  <ChevronRightIcon size={14} />
                </button>
              </div>
            </div>
          </div>
        )}
      </div>
    </Layout>
  );
}
