import { useRef, useState } from "react";

import { ApiError } from "../api/client";
import type { EditedActionInput, RunDetailResponse } from "../api/types";
import { useAuth } from "../hooks/useAuth";
import { useApproveRun, useRejectRun, useRetryRun } from "../hooks/useRuns";
import { cx, focusRing } from "../lib/uiUtils";
import { AlertIcon, CheckIcon, ClipboardCheckIcon, LoaderIcon, RefreshIcon, XIcon } from "./icons";
import { useToast } from "./ToastProvider";

const ALLOWED_ACTION_TYPES = ["send_reply_draft", "create_ticket", "issue_credit"] as const;
const MAX_COMMENT_LENGTH = 1000;

export function RunDecisionPanel({ run }: { run: RunDetailResponse }) {
  const { user, isReviewer, isAdmin } = useAuth();
  const { showToast } = useToast();

  const approveMutation = useApproveRun(run.id);
  const rejectMutation = useRejectRun(run.id);
  const retryMutation = useRetryRun(run.id);

  // Synchronous ref prevents rapid double-clicks from dispatching duplicate POSTs
  // before React re-renders the disabled state.
  const inFlightRef = useRef(false);

  const [comment, setComment] = useState("");
  const [isEditingAction, setIsEditingAction] = useState(false);
  const [editedActionType, setEditedActionType] = useState(
    run.proposed_action?.action_type ?? "send_reply_draft",
  );
  const [editedArgsJson, setEditedArgsJson] = useState(() =>
    JSON.stringify(run.proposed_action?.arguments ?? {}, null, 2),
  );
  const [localError, setLocalError] = useState<string | null>(null);

  const isAwaitingApproval = run.state === "awaiting_approval";
  const isRetryable = run.state === "failed" || run.state === "needs_manual_review";

  if (!isReviewer || (!isAwaitingApproval && !isRetryable)) {
    return null;
  }

  const isSelfRequested = user?.id === run.requester_id;
  const requiresAdmin = Boolean(run.proposed_action?.requires_admin_approval);
  const blockedByAdminThreshold = requiresAdmin && !isAdmin;
  const isPending =
    approveMutation.isPending || rejectMutation.isPending || retryMutation.isPending;

  function parseEditedAction(): EditedActionInput | null {
    let parsed: unknown;
    try {
      parsed = JSON.parse(editedArgsJson);
    } catch {
      setLocalError("Edited arguments must be valid JSON.");
      return null;
    }
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      setLocalError("Edited arguments must be a JSON object.");
      return null;
    }
    if (!editedActionType.trim()) {
      setLocalError("Please choose an action type.");
      return null;
    }
    return {
      action_type: editedActionType.trim(),
      arguments: parsed as Record<string, unknown>,
    };
  }

  async function handleApprove() {
    if (inFlightRef.current || isPending) return;
    setLocalError(null);

    if (comment.trim().length > MAX_COMMENT_LENGTH) {
      setLocalError(`Comment cannot exceed ${MAX_COMMENT_LENGTH} characters.`);
      return;
    }

    let editedAction: EditedActionInput | null = null;
    if (isEditingAction) {
      editedAction = parseEditedAction();
      if (!editedAction) return;
    }

    inFlightRef.current = true;
    try {
      await approveMutation.mutateAsync({
        comment: comment.trim() || null,
        edited_action: editedAction,
      });
      showToast(
        "success",
        editedAction ? "Edited action approved and executed." : "Run approved and executed.",
      );
      setComment("");
      setIsEditingAction(false);
    } catch (err) {
      setLocalError(
        err instanceof ApiError ? err.message : "Could not approve run. Please try again.",
      );
    } finally {
      inFlightRef.current = false;
    }
  }

  async function handleReject() {
    if (inFlightRef.current || isPending) return;
    setLocalError(null);

    if (comment.trim().length > MAX_COMMENT_LENGTH) {
      setLocalError(`Comment cannot exceed ${MAX_COMMENT_LENGTH} characters.`);
      return;
    }

    inFlightRef.current = true;
    try {
      await rejectMutation.mutateAsync({
        comment: comment.trim() || null,
      });
      showToast("info", "Workflow run rejected.");
      setComment("");
    } catch (err) {
      setLocalError(
        err instanceof ApiError ? err.message : "Could not reject run. Please try again.",
      );
    } finally {
      inFlightRef.current = false;
    }
  }

  async function handleRetry() {
    if (inFlightRef.current || isPending) return;
    setLocalError(null);

    inFlightRef.current = true;
    try {
      await retryMutation.mutateAsync();
      showToast("success", "Workflow run retry queued.");
    } catch (err) {
      setLocalError(
        err instanceof ApiError ? err.message : "Could not retry run. Please try again.",
      );
    } finally {
      inFlightRef.current = false;
    }
  }

  return (
    <section
      aria-label="Reviewer controls"
      className="rounded-xl border border-indigo-200 bg-white p-5 shadow-xs dark:border-indigo-900/70 dark:bg-slate-900"
    >
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <ClipboardCheckIcon size={17} className="text-indigo-600 dark:text-indigo-400" />
          <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
            {isAwaitingApproval ? "Human Decision Required" : "Retry Failed Workflow"}
          </h2>
        </div>
        {isAwaitingApproval && run.proposed_action ? (
          <button
            type="button"
            disabled={isSelfRequested || blockedByAdminThreshold || isPending}
            onClick={() => {
              setLocalError(null);
              if (!isEditingAction && run.proposed_action) {
                setEditedActionType(run.proposed_action.action_type);
                setEditedArgsJson(JSON.stringify(run.proposed_action.arguments, null, 2));
              }
              setIsEditingAction((curr) => !curr);
            }}
            className={cx(
              "rounded-lg border border-slate-300 bg-white px-3 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700",
              focusRing,
            )}
          >
            {isEditingAction ? "Cancel edit" : "Edit action before approving"}
          </button>
        ) : null}
      </div>

      {isSelfRequested && isAwaitingApproval ? (
        <div
          role="note"
          className="mb-3 flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/50 dark:text-amber-300"
        >
          <AlertIcon size={15} className="mt-0.5 shrink-0" />
          <span>
            Self-approval blocked: you submitted this request, so another reviewer or admin must
            approve or reject it.
          </span>
        </div>
      ) : null}

      {!isSelfRequested && blockedByAdminThreshold && isAwaitingApproval ? (
        <div
          role="note"
          className="mb-3 flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/50 dark:text-amber-300"
        >
          <AlertIcon size={15} className="mt-0.5 shrink-0" />
          <span>
            Admin approval required: this action exceeds the reviewer credit threshold, so only an
            admin can approve it (reviewers may still reject).
          </span>
        </div>
      ) : null}

      {localError ? (
        <div
          role="alert"
          className="mb-3 flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs text-red-700 dark:border-red-900/60 dark:bg-red-950/50 dark:text-red-300"
        >
          <AlertIcon size={15} className="mt-0.5 shrink-0" />
          <span>{localError}</span>
        </div>
      ) : null}

      {isAwaitingApproval ? (
        <div className="space-y-4">
          {isEditingAction ? (
            <div className="space-y-3 rounded-lg border border-slate-200 bg-slate-50 p-3.5 dark:border-slate-800 dark:bg-slate-950">
              <div>
                <label
                  htmlFor="edit-action-type"
                  className="mb-1 block text-xs font-medium text-slate-700 dark:text-slate-300"
                >
                  Action type
                </label>
                <select
                  id="edit-action-type"
                  value={editedActionType}
                  onChange={(e) => setEditedActionType(e.target.value)}
                  className={cx(
                    "w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm text-slate-900 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100",
                    focusRing,
                  )}
                >
                  {ALLOWED_ACTION_TYPES.map((name) => (
                    <option key={name} value={name}>
                      {name}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label
                  htmlFor="edit-action-args"
                  className="mb-1 block text-xs font-medium text-slate-700 dark:text-slate-300"
                >
                  Action arguments (JSON)
                </label>
                <textarea
                  id="edit-action-args"
                  rows={5}
                  value={editedArgsJson}
                  onChange={(e) => setEditedArgsJson(e.target.value)}
                  className={cx(
                    "w-full rounded-lg border border-slate-300 bg-white p-2.5 font-mono text-xs text-slate-900 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100",
                    focusRing,
                  )}
                />
              </div>
            </div>
          ) : null}

          <div>
            <label
              htmlFor="decision-comment"
              className="mb-1 block text-xs font-medium text-slate-700 dark:text-slate-300"
            >
              Reviewer comment (optional)
            </label>
            <textarea
              id="decision-comment"
              rows={2}
              maxLength={MAX_COMMENT_LENGTH}
              value={comment}
              onChange={(e) => setComment(e.target.value)}
              placeholder="Explain why you approved, edited, or rejected this action..."
              className={cx(
                "w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100",
                focusRing,
              )}
            />
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <button
              type="button"
              disabled={isSelfRequested || blockedByAdminThreshold || isPending}
              onClick={() => void handleApprove()}
              className={cx(
                "inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-4 py-2 text-sm font-semibold text-white shadow-xs hover:bg-emerald-700 disabled:cursor-not-allowed disabled:opacity-50",
                focusRing,
              )}
            >
              {approveMutation.isPending ? (
                <LoaderIcon size={15} className="animate-spin" />
              ) : (
                <CheckIcon size={15} />
              )}
              <span>{isEditingAction ? "Save Edit & Approve" : "Approve & Execute"}</span>
            </button>

            <button
              type="button"
              disabled={isSelfRequested || isPending}
              onClick={() => void handleReject()}
              className={cx(
                "inline-flex items-center gap-1.5 rounded-lg border border-rose-300 bg-rose-50 px-4 py-2 text-sm font-semibold text-rose-700 hover:bg-rose-100 disabled:cursor-not-allowed disabled:opacity-50 dark:border-rose-900/70 dark:bg-rose-950/60 dark:text-rose-300 dark:hover:bg-rose-950",
                focusRing,
              )}
            >
              {rejectMutation.isPending ? (
                <LoaderIcon size={15} className="animate-spin" />
              ) : (
                <XIcon size={15} />
              )}
              <span>Reject</span>
            </button>
          </div>
        </div>
      ) : (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-xs text-slate-600 dark:text-slate-400">
            Retry re-runs pre-approval gathering or failed post-approval execution safely.
          </p>
          <button
            type="button"
            disabled={isPending}
            onClick={() => void handleRetry()}
            className={cx(
              "inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-50 dark:bg-indigo-500 dark:hover:bg-indigo-600",
              focusRing,
            )}
          >
            <RefreshIcon
              size={15}
              className={retryMutation.isPending ? "animate-spin" : undefined}
            />
            <span>{retryMutation.isPending ? "Retrying..." : "Retry Run"}</span>
          </button>
        </div>
      )}
    </section>
  );
}
