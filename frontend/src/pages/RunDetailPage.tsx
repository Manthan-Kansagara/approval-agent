import { Link, useParams } from "react-router-dom";

import type { RunDetailResponse, RunState } from "../api/types";
import { ErrorState } from "../components/ErrorState";
import {
  AlertIcon,
  CheckIcon,
  ChevronLeftIcon,
  ClipboardCheckIcon,
  FileTextIcon,
  LoaderIcon,
  RefreshIcon,
} from "../components/icons";
import { Layout } from "../components/Layout";
import { RunDecisionPanel } from "../components/RunDecisionPanel";
import { RunStateBadge, ToolStatusBadge } from "../components/StatusBadge";
import { useRunAudit, useRunDetail } from "../hooks/useRuns";
import {
  cx,
  focusRing,
  formatDateTime,
  formatStateLabel,
  IN_PROGRESS_STATES,
} from "../lib/uiUtils";

const PIPELINE_STEPS: Array<{ key: string; label: string }> = [
  { key: "received", label: "Received" },
  { key: "classified", label: "Classified" },
  { key: "gathering", label: "Context Gathered" },
  { key: "proposed", label: "Action Proposed" },
  { key: "awaiting_approval", label: "Human Review" },
  { key: "completed", label: "Completed" },
];

function getStepIndex(state: RunState): number {
  switch (state) {
    case "received":
      return 0;
    case "classified":
      return 1;
    case "gathering":
      return 2;
    case "proposed":
      return 3;
    case "awaiting_approval":
    case "approved":
    case "executing":
    case "rejected":
    case "failed":
    case "needs_manual_review":
      return 4;
    case "completed":
      return 5;
  }
}

function JsonBlock({ data }: { data: unknown }) {
  return (
    <pre className="mt-1.5 overflow-x-auto rounded-lg bg-slate-50 p-3 font-mono text-xs text-slate-800 dark:bg-slate-950 dark:text-slate-200">
      {JSON.stringify(data, null, 2)}
    </pre>
  );
}

function WorkflowProgress({ run }: { run: RunDetailResponse }) {
  const currentIdx = getStepIndex(run.state);
  const isTerminalProblem =
    run.state === "rejected" || run.state === "failed" || run.state === "needs_manual_review";

  return (
    <section
      aria-label="Workflow steps"
      className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900"
    >
      <h2 className="mb-4 text-sm font-semibold text-slate-900 dark:text-slate-100">
        Workflow Progress
      </h2>
      <ol className="grid gap-3 sm:grid-cols-3 lg:grid-cols-6">
        {PIPELINE_STEPS.map((step, index) => {
          const isDone = run.state === "completed" ? true : index < currentIdx;
          const isCurrent = run.state !== "completed" && index === currentIdx;
          const isProblemStep = isCurrent && isTerminalProblem;

          return (
            <li
              key={step.key}
              className={cx(
                "flex items-center gap-2.5 rounded-lg border px-3 py-2 text-xs font-medium",
                isProblemStep
                  ? "border-red-200 bg-red-50 text-red-800 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-300"
                  : isDone
                    ? "border-emerald-200 bg-emerald-50 text-emerald-800 dark:border-emerald-900/60 dark:bg-emerald-950/40 dark:text-emerald-300"
                    : isCurrent
                      ? "border-indigo-300 bg-indigo-50 text-indigo-800 dark:border-indigo-800 dark:bg-indigo-950/50 dark:text-indigo-300"
                      : "border-slate-200 bg-slate-50 text-slate-500 dark:border-slate-800 dark:bg-slate-950 dark:text-slate-400",
              )}
            >
              <span
                className={cx(
                  "flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-[11px]",
                  isProblemStep
                    ? "bg-red-600 text-white"
                    : isDone
                      ? "bg-emerald-600 text-white"
                      : isCurrent
                        ? "bg-indigo-600 text-white"
                        : "bg-slate-200 text-slate-600 dark:bg-slate-800 dark:text-slate-400",
                )}
              >
                {isDone ? <CheckIcon size={12} /> : index + 1}
              </span>
              <span className="truncate">
                {isProblemStep ? formatStateLabel(run.state) : step.label}
              </span>
            </li>
          );
        })}
      </ol>
    </section>
  );
}

export function RunDetailPage() {
  const { runId } = useParams<{ runId: string }>();
  const runQuery = useRunDetail(runId);
  const auditQuery = useRunAudit(runId, runQuery.data?.state);

  const run = runQuery.data;
  const isInProgress = run ? IN_PROGRESS_STATES.has(run.state) : false;

  return (
    <Layout
      title="Run Timeline"
      actions={
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => {
              void runQuery.refetch();
              void auditQuery.refetch();
            }}
            className={cx(
              "inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700",
              focusRing,
            )}
          >
            <RefreshIcon size={14} className={runQuery.isFetching ? "animate-spin" : undefined} />
            <span>Refresh</span>
          </button>
          <Link
            to="/runs"
            className={cx(
              "inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700",
              focusRing,
            )}
          >
            <ChevronLeftIcon size={14} />
            <span>Back to Runs</span>
          </Link>
        </div>
      }
    >
      {runQuery.isLoading ? (
        <div
          role="status"
          aria-label="Loading run timeline"
          className="flex items-center justify-center gap-2 rounded-xl border border-slate-200 bg-white py-14 text-sm text-slate-500 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-400"
        >
          <LoaderIcon size={18} className="animate-spin text-indigo-600 dark:text-indigo-400" />
          <span>Loading run timeline...</span>
        </div>
      ) : runQuery.isError || !run ? (
        <ErrorState
          title="Could not load workflow run"
          description={
            runQuery.error instanceof Error
              ? runQuery.error.message
              : "This workflow run could not be found or loaded."
          }
          onRetry={() => void runQuery.refetch()}
        />
      ) : (
        <div className="space-y-6">
          <section className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="space-y-1">
                <div className="flex flex-wrap items-center gap-2.5">
                  <RunStateBadge state={run.state} />
                  {isInProgress ? (
                    <span className="inline-flex items-center gap-1 text-xs font-medium text-indigo-600 dark:text-indigo-400">
                      <LoaderIcon size={12} className="animate-spin" />
                      Live polling...
                    </span>
                  ) : null}
                </div>
                <p className="font-mono text-xs text-slate-500 dark:text-slate-400">
                  Run ID: {run.id}
                </p>
              </div>
              <div className="text-xs text-slate-500 dark:text-slate-400 sm:text-right">
                <p>Created {formatDateTime(run.created_at)}</p>
                {run.completed_at ? <p>Completed {formatDateTime(run.completed_at)}</p> : null}
              </div>
            </div>

            <div className="mt-4 rounded-lg border border-slate-200 bg-slate-50 p-3.5 dark:border-slate-800 dark:bg-slate-950">
              <p className="mb-1 text-xs font-medium uppercase tracking-wider text-slate-500 dark:text-slate-400">
                Original Request
              </p>
              <p className="whitespace-pre-wrap text-sm text-slate-900 dark:text-slate-100">
                {run.input_text}
              </p>
            </div>

            {run.failure_reason ? (
              <div
                role="alert"
                className="mt-4 flex items-start gap-2.5 rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-sm text-red-800 dark:border-red-900/60 dark:bg-red-950/50 dark:text-red-300"
              >
                <AlertIcon size={16} className="mt-0.5 shrink-0" />
                <div>
                  <p className="font-semibold">Failure reason</p>
                  <p className="mt-0.5 text-xs">{run.failure_reason}</p>
                </div>
              </div>
            ) : null}
          </section>

          <WorkflowProgress run={run} />

          <RunDecisionPanel key={`${run.id}:${run.updated_at}`} run={run} />

          <div className="grid gap-6 lg:grid-cols-2">
            <section className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
              <div className="mb-3 flex items-center gap-2">
                <FileTextIcon size={16} className="text-indigo-600 dark:text-indigo-400" />
                <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                  1. Classification
                </h2>
              </div>
              {run.classification ? (
                <dl className="space-y-2.5 text-sm">
                  <div className="flex flex-wrap gap-2">
                    <span className="rounded-md bg-slate-100 px-2.5 py-1 text-xs font-medium text-slate-800 dark:bg-slate-800 dark:text-slate-200">
                      Category: {run.classification.category}
                    </span>
                    <span className="rounded-md bg-slate-100 px-2.5 py-1 text-xs font-medium text-slate-800 dark:bg-slate-800 dark:text-slate-200">
                      Urgency: {run.classification.urgency}
                    </span>
                    <span className="rounded-md bg-slate-100 px-2.5 py-1 text-xs font-medium text-slate-800 dark:bg-slate-800 dark:text-slate-200">
                      Confidence: {Math.round(run.classification.confidence * 100)}%
                    </span>
                  </div>
                  <div>
                    <dt className="text-xs font-medium text-slate-500 dark:text-slate-400">
                      Rationale
                    </dt>
                    <dd className="mt-0.5 text-slate-700 dark:text-slate-300">
                      {run.classification.rationale}
                    </dd>
                  </div>
                </dl>
              ) : (
                <p className="text-sm text-slate-500 dark:text-slate-400">
                  Classification has not completed yet.
                </p>
              )}
            </section>

            <section className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
              <div className="mb-3 flex items-center gap-2">
                <ClipboardCheckIcon size={16} className="text-indigo-600 dark:text-indigo-400" />
                <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                  3. Proposed Action
                </h2>
              </div>
              {run.proposed_action ? (
                <div className="space-y-3 text-sm">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="rounded-md bg-indigo-50 px-2.5 py-1 text-xs font-semibold text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300">
                      {run.proposed_action.action_type}
                    </span>
                    {run.proposed_action.requires_admin_approval ? (
                      <span className="rounded-md bg-amber-50 px-2.5 py-1 text-xs font-medium text-amber-800 dark:bg-amber-950/60 dark:text-amber-300">
                        Admin approval required
                      </span>
                    ) : null}
                  </div>
                  {run.proposed_action.rationale ? (
                    <p className="text-slate-700 dark:text-slate-300">
                      {run.proposed_action.rationale}
                    </p>
                  ) : null}
                  <div>
                    <p className="text-xs font-medium text-slate-500 dark:text-slate-400">
                      Proposed arguments
                    </p>
                    <JsonBlock data={run.proposed_action.arguments} />
                  </div>
                </div>
              ) : (
                <p className="text-sm text-slate-500 dark:text-slate-400">
                  No proposed action yet.
                </p>
              )}
            </section>
          </div>

          <section className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
            <h2 className="mb-3 text-sm font-semibold text-slate-900 dark:text-slate-100">
              2. Read-Only Tool Calls ({run.tool_calls.length})
            </h2>
            {run.tool_calls.length === 0 ? (
              <p className="text-sm text-slate-500 dark:text-slate-400">
                No tool calls recorded for this run.
              </p>
            ) : (
              <div className="space-y-3">
                {run.tool_calls.map((tc) => (
                  <div
                    key={tc.id}
                    className="rounded-lg border border-slate-200 p-3.5 dark:border-slate-800"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-xs font-semibold text-slate-900 dark:text-slate-100">
                          {tc.tool_name}
                        </span>
                        <ToolStatusBadge status={tc.status} />
                      </div>
                      <span className="text-xs text-slate-500 dark:text-slate-400">
                        Attempt {tc.attempt}
                        {tc.duration_ms !== null ? ` · ${tc.duration_ms} ms` : ""}
                      </span>
                    </div>
                    {tc.error_message ? (
                      <p className="mt-2 text-xs text-red-600 dark:text-red-400">
                        {tc.error_message}
                      </p>
                    ) : null}
                    <div className="mt-2 grid gap-3 md:grid-cols-2">
                      <div>
                        <p className="text-[11px] font-medium uppercase tracking-wider text-slate-500">
                          Input
                        </p>
                        <JsonBlock data={tc.input} />
                      </div>
                      {tc.output ? (
                        <div>
                          <p className="text-[11px] font-medium uppercase tracking-wider text-slate-500">
                            Output
                          </p>
                          <JsonBlock data={tc.output} />
                        </div>
                      ) : null}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>

          {run.approval || run.execution ? (
            <div className="grid gap-6 lg:grid-cols-2">
              {run.approval ? (
                <section className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
                  <h2 className="mb-3 text-sm font-semibold text-slate-900 dark:text-slate-100">
                    4. Human Decision
                  </h2>
                  <div className="space-y-2 text-sm">
                    <p className="font-medium text-slate-900 dark:text-slate-100">
                      Decision: {formatStateLabel(run.approval.decision)}
                    </p>
                    <p className="text-xs text-slate-500 dark:text-slate-400">
                      Decided {formatDateTime(run.approval.decided_at)}
                    </p>
                    {run.approval.comment ? (
                      <p className="rounded-lg bg-slate-50 p-3 text-xs text-slate-700 dark:bg-slate-950 dark:text-slate-300">
                        {run.approval.comment}
                      </p>
                    ) : null}
                    {run.approval.edited_action ? (
                      <div>
                        <p className="text-xs font-medium text-slate-500 dark:text-slate-400">
                          Edited action
                        </p>
                        <JsonBlock data={run.approval.edited_action} />
                      </div>
                    ) : null}
                  </div>
                </section>
              ) : null}

              {run.execution ? (
                <section className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
                  <h2 className="mb-3 text-sm font-semibold text-slate-900 dark:text-slate-100">
                    5. Action Execution
                  </h2>
                  <div className="space-y-2 text-sm">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-xs font-semibold text-slate-900 dark:text-slate-100">
                        {run.execution.action_type}
                      </span>
                      <span className="rounded-md bg-emerald-50 px-2 py-0.5 text-xs font-medium text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300">
                        {formatStateLabel(run.execution.status)}
                      </span>
                    </div>
                    <p className="text-xs text-slate-500 dark:text-slate-400">
                      Executed {formatDateTime(run.execution.executed_at)}
                    </p>
                    {run.execution.result ? (
                      <div>
                        <p className="text-xs font-medium text-slate-500 dark:text-slate-400">
                          Mock execution result
                        </p>
                        <JsonBlock data={run.execution.result} />
                      </div>
                    ) : null}
                  </div>
                </section>
              ) : null}
            </div>
          ) : null}

          <section className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
            <h2 className="mb-3 text-sm font-semibold text-slate-900 dark:text-slate-100">
              Audit Trail
            </h2>
            {auditQuery.isLoading ? (
              <p className="text-sm text-slate-500 dark:text-slate-400">Loading audit log...</p>
            ) : auditQuery.isError ? (
              <p className="text-sm text-red-600 dark:text-red-400">
                Unable to load audit log entries.
              </p>
            ) : (auditQuery.data?.items.length ?? 0) === 0 ? (
              <p className="text-sm text-slate-500 dark:text-slate-400">No audit entries yet.</p>
            ) : (
              <ol className="space-y-2.5">
                {auditQuery.data!.items.map((entry) => (
                  <li
                    key={entry.id}
                    className="flex flex-wrap items-start justify-between gap-2 rounded-lg border border-slate-200 px-3.5 py-2.5 text-xs dark:border-slate-800"
                  >
                    <div>
                      <span className="font-mono font-semibold text-slate-900 dark:text-slate-100">
                        {entry.event}
                      </span>
                      <span className="ml-2 rounded bg-slate-100 px-1.5 py-0.5 text-[11px] text-slate-600 dark:bg-slate-800 dark:text-slate-300">
                        {entry.actor_type}
                      </span>
                    </div>
                    <span className="text-slate-500 dark:text-slate-400">
                      {formatDateTime(entry.created_at)}
                    </span>
                  </li>
                ))}
              </ol>
            )}
          </section>
        </div>
      )}
    </Layout>
  );
}
