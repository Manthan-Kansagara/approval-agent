import { useState } from "react";
import { Link } from "react-router-dom";

import type { RunState } from "../api/types";
import { EmptyState } from "../components/EmptyState";
import { ErrorState } from "../components/ErrorState";
import {
  ChevronLeftIcon,
  ChevronRightIcon,
  ListIcon,
  LoaderIcon,
  RefreshIcon,
  SendIcon,
} from "../components/icons";
import { Layout } from "../components/Layout";
import { RunStateBadge } from "../components/StatusBadge";
import { useRunsList } from "../hooks/useRuns";
import { cx, focusRing, formatDateTime, formatStateLabel } from "../lib/uiUtils";

const PAGE_LIMIT = 10;

const FILTER_STATES: Array<RunState> = [
  "awaiting_approval",
  "completed",
  "failed",
  "needs_manual_review",
  "rejected",
  "approved",
  "executing",
  "proposed",
  "gathering",
  "classified",
  "received",
];

export function MyRunsPage() {
  const [stateFilter, setStateFilter] = useState<RunState | "">("");
  const [offset, setOffset] = useState(0);

  const runsQuery = useRunsList({
    state: stateFilter,
    limit: PAGE_LIMIT,
    offset,
  });

  const data = runsQuery.data;
  const items = data?.items ?? [];
  const total = data?.total ?? 0;
  const hasPrev = offset > 0;
  const hasNext = offset + items.length < total;

  function handleStateChange(nextState: RunState | "") {
    setStateFilter(nextState);
    setOffset(0);
  }

  return (
    <Layout
      title="My Runs"
      actions={
        <Link
          to="/submit"
          className={cx(
            "inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-sm font-semibold text-white shadow-xs hover:bg-indigo-700 dark:bg-indigo-500 dark:hover:bg-indigo-600",
            focusRing,
          )}
        >
          <SendIcon size={14} />
          <span>New Request</span>
        </Link>
      }
    >
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white px-4 py-3 dark:border-slate-800 dark:bg-slate-900">
          <div className="flex items-center gap-2.5">
            <label
              htmlFor="run-state-filter"
              className="text-xs font-medium text-slate-600 dark:text-slate-300"
            >
              Filter by state
            </label>
            <select
              id="run-state-filter"
              value={stateFilter}
              onChange={(e) => handleStateChange(e.target.value as RunState | "")}
              className={cx(
                "rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100",
                focusRing,
              )}
            >
              <option value="">All states</option>
              {FILTER_STATES.map((state) => (
                <option key={state} value={state}>
                  {formatStateLabel(state)}
                </option>
              ))}
            </select>
          </div>

          <button
            type="button"
            onClick={() => void runsQuery.refetch()}
            disabled={runsQuery.isFetching}
            className={cx(
              "inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700",
              focusRing,
            )}
          >
            <RefreshIcon size={14} className={runsQuery.isFetching ? "animate-spin" : undefined} />
            <span>Refresh</span>
          </button>
        </div>

        {runsQuery.isLoading ? (
          <div
            role="status"
            aria-label="Loading workflow runs"
            className="flex items-center justify-center gap-2 rounded-xl border border-slate-200 bg-white py-12 text-sm text-slate-500 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-400"
          >
            <LoaderIcon size={18} className="animate-spin text-indigo-600 dark:text-indigo-400" />
            <span>Loading runs...</span>
          </div>
        ) : runsQuery.isError ? (
          <ErrorState
            title="Could not load workflow runs"
            description={
              runsQuery.error instanceof Error
                ? runsQuery.error.message
                : "An unexpected error occurred while fetching runs."
            }
            onRetry={() => void runsQuery.refetch()}
          />
        ) : items.length === 0 ? (
          <EmptyState
            icon={<ListIcon size={22} />}
            title={stateFilter ? "No runs match this filter" : "No workflow runs yet"}
            description={
              stateFilter
                ? "Try clearing the state filter to see all of your submitted requests."
                : "Submit your first customer support or billing request to see the agent workflow timeline."
            }
            action={
              stateFilter ? (
                <button
                  type="button"
                  onClick={() => handleStateChange("")}
                  className={cx(
                    "rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700",
                    focusRing,
                  )}
                >
                  Show all states
                </button>
              ) : (
                <Link
                  to="/submit"
                  className={cx(
                    "inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700 dark:bg-indigo-500 dark:hover:bg-indigo-600",
                    focusRing,
                  )}
                >
                  <SendIcon size={15} />
                  <span>Submit Request</span>
                </Link>
              )
            }
          />
        ) : (
          <div className="space-y-3">
            <ul className="space-y-3">
              {items.map((run) => (
                <li
                  key={run.id}
                  className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs transition-colors hover:border-slate-300 dark:border-slate-800 dark:bg-slate-900 dark:hover:border-slate-700"
                >
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0 flex-1 space-y-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <RunStateBadge state={run.state} />
                        {run.classification ? (
                          <span className="inline-flex items-center rounded-md bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-700 dark:bg-slate-800 dark:text-slate-300">
                            {run.classification.category} · {run.classification.urgency}
                          </span>
                        ) : null}
                        {run.proposed_action ? (
                          <span className="inline-flex items-center rounded-md bg-indigo-50 px-2 py-0.5 text-xs font-medium text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300">
                            {run.proposed_action.action_type}
                          </span>
                        ) : null}
                      </div>

                      <p className="line-clamp-2 text-sm font-medium text-slate-900 dark:text-slate-100">
                        {run.input_text}
                      </p>

                      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-500 dark:text-slate-400">
                        <span>Created {formatDateTime(run.created_at)}</span>
                        <span className="font-mono text-[11px]">{run.id.slice(0, 8)}</span>
                      </div>
                    </div>

                    <Link
                      to={`/runs/${run.id}`}
                      className={cx(
                        "inline-flex shrink-0 items-center gap-1 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700",
                        focusRing,
                      )}
                    >
                      <span>View Timeline</span>
                      <ChevronRightIcon size={14} />
                    </Link>
                  </div>
                </li>
              ))}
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
