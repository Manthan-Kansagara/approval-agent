import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import type { AuditActorType } from "../api/types";
import { EmptyState } from "../components/EmptyState";
import { ErrorState } from "../components/ErrorState";
import {
  ChevronLeftIcon,
  ChevronRightIcon,
  FileTextIcon,
  LoaderIcon,
  RefreshIcon,
} from "../components/icons";
import { Layout } from "../components/Layout";
import { useAuditEvents } from "../hooks/useRuns";
import { cx, focusRing, formatDateTime } from "../lib/uiUtils";

const PAGE_LIMIT = 20;

export function AuditLogPage() {
  const [runIdInput, setRunIdInput] = useState("");
  const [eventInput, setEventInput] = useState("");
  const [actorFilter, setActorFilter] = useState<AuditActorType | "">("");

  const [appliedFilters, setAppliedFilters] = useState<{
    run_id?: string;
    event?: string;
    actor_type?: AuditActorType | "";
  }>({});
  const [offset, setOffset] = useState(0);

  const auditQuery = useAuditEvents({
    ...appliedFilters,
    limit: PAGE_LIMIT,
    offset,
  });

  const data = auditQuery.data;
  const items = data?.items ?? [];
  const total = data?.total ?? 0;
  const hasPrev = offset > 0;
  const hasNext = offset + items.length < total;

  function handleApply(e: FormEvent) {
    e.preventDefault();
    setAppliedFilters({
      run_id: runIdInput.trim() || undefined,
      event: eventInput.trim() || undefined,
      actor_type: actorFilter,
    });
    setOffset(0);
  }

  function handleReset() {
    setRunIdInput("");
    setEventInput("");
    setActorFilter("");
    setAppliedFilters({});
    setOffset(0);
  }

  return (
    <Layout
      title="Audit Log"
      actions={
        <button
          type="button"
          onClick={() => void auditQuery.refetch()}
          disabled={auditQuery.isFetching}
          className={cx(
            "inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700",
            focusRing,
          )}
        >
          <RefreshIcon size={14} className={auditQuery.isFetching ? "animate-spin" : undefined} />
          <span>Refresh</span>
        </button>
      }
    >
      <div className="space-y-4">
        <form
          onSubmit={handleApply}
          className="grid gap-3 rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900 sm:grid-cols-2 lg:grid-cols-4"
        >
          <div>
            <label
              htmlFor="audit-run-id"
              className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300"
            >
              Run ID
            </label>
            <input
              id="audit-run-id"
              type="text"
              value={runIdInput}
              onChange={(e) => setRunIdInput(e.target.value)}
              placeholder="UUID (exact)"
              className={cx(
                "w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100",
                focusRing,
              )}
            />
          </div>

          <div>
            <label
              htmlFor="audit-event"
              className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300"
            >
              Event name
            </label>
            <input
              id="audit-event"
              type="text"
              value={eventInput}
              onChange={(e) => setEventInput(e.target.value)}
              placeholder="e.g. run.approved"
              className={cx(
                "w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100",
                focusRing,
              )}
            />
          </div>

          <div>
            <label
              htmlFor="audit-actor"
              className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300"
            >
              Actor type
            </label>
            <select
              id="audit-actor"
              value={actorFilter}
              onChange={(e) => setActorFilter(e.target.value as AuditActorType | "")}
              className={cx(
                "w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100",
                focusRing,
              )}
            >
              <option value="">All actors</option>
              <option value="system">System</option>
              <option value="model">Model</option>
              <option value="user">User</option>
            </select>
          </div>

          <div className="flex items-end gap-2">
            <button
              type="submit"
              className={cx(
                "rounded-lg bg-indigo-600 px-3.5 py-1.5 text-sm font-semibold text-white hover:bg-indigo-700 dark:bg-indigo-500 dark:hover:bg-indigo-600",
                focusRing,
              )}
            >
              Apply
            </button>
            <button
              type="button"
              onClick={handleReset}
              className={cx(
                "rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700",
                focusRing,
              )}
            >
              Clear
            </button>
          </div>
        </form>

        {auditQuery.isLoading ? (
          <div
            role="status"
            aria-label="Loading audit log"
            className="flex items-center justify-center gap-2 rounded-xl border border-slate-200 bg-white py-12 text-sm text-slate-500 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-400"
          >
            <LoaderIcon size={18} className="animate-spin text-indigo-600 dark:text-indigo-400" />
            <span>Loading audit events...</span>
          </div>
        ) : auditQuery.isError ? (
          <ErrorState
            title="Could not load audit log"
            description={
              auditQuery.error instanceof Error
                ? auditQuery.error.message
                : "An unexpected error occurred while loading audit events."
            }
            onRetry={() => void auditQuery.refetch()}
          />
        ) : items.length === 0 ? (
          <EmptyState
            icon={<FileTextIcon size={22} />}
            title="No audit events found"
            description="Try adjusting or clearing your audit filters."
          />
        ) : (
          <div className="space-y-3">
            <div className="overflow-hidden rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
              <ul className="divide-y divide-slate-200 dark:divide-slate-800">
                {items.map((entry) => (
                  <li key={entry.id} className="space-y-2 p-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-xs font-semibold text-slate-900 dark:text-slate-100">
                          {entry.event}
                        </span>
                        <span className="rounded bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-700 dark:bg-slate-800 dark:text-slate-300">
                          {entry.actor_type}
                        </span>
                        <Link
                          to={`/runs/${entry.run_id}`}
                          className={cx(
                            "rounded font-mono text-[11px] text-indigo-600 hover:underline dark:text-indigo-400",
                            focusRing,
                          )}
                        >
                          Run {entry.run_id.slice(0, 8)}
                        </Link>
                      </div>
                      <span className="text-xs text-slate-500 dark:text-slate-400">
                        {formatDateTime(entry.created_at)}
                      </span>
                    </div>
                    {Object.keys(entry.details).length > 0 ? (
                      <pre className="overflow-x-auto rounded-lg bg-slate-50 p-2.5 font-mono text-[11px] text-slate-700 dark:bg-slate-950 dark:text-slate-300">
                        {JSON.stringify(entry.details, null, 2)}
                      </pre>
                    ) : null}
                  </li>
                ))}
              </ul>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-xs text-slate-600 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-400">
              <span>
                Showing {offset + 1}–{offset + items.length} of {total} events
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
