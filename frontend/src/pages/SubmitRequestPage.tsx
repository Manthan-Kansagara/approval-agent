import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";

import { ApiError } from "../api/client";
import { AlertIcon, LoaderIcon, SendIcon, SparklesIcon } from "../components/icons";
import { Layout } from "../components/Layout";
import { useToast } from "../components/ToastProvider";
import { useCreateRun } from "../hooks/useRuns";
import { cx, focusRing } from "../lib/uiUtils";

const MIN_INPUT_LENGTH = 5;
const MAX_INPUT_LENGTH = 4000;

const SAMPLE_PROMPTS = [
  {
    label: "Duplicate charge credit",
    text: "Customer CUST-101 reports being charged twice for order ORD-5001 ($45.00) and is asking for a refund credit.",
  },
  {
    label: "Delayed shipment inquiry",
    text: "Customer CUST-102 asks why order ORD-5002 has not shipped yet and wants an update drafted.",
  },
  {
    label: "High-value refund request",
    text: "Customer CUST-103 requests a $150.00 courtesy credit for damaged delivery on order ORD-5003.",
  },
];

function createIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `run-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

export function SubmitRequestPage() {
  const navigate = useNavigate();
  const { showToast } = useToast();
  const createRunMutation = useCreateRun();

  const [inputText, setInputText] = useState("");
  const [idempotencyKey, setIdempotencyKey] = useState<string>(() => createIdempotencyKey());
  const [validationError, setValidationError] = useState<string | null>(null);
  const [serverError, setServerError] = useState<string | null>(null);

  const trimmedLength = inputText.trim().length;

  function handleTextChange(nextValue: string) {
    setInputText(nextValue);
    setIdempotencyKey(createIdempotencyKey());
    if (validationError) setValidationError(null);
    if (serverError) setServerError(null);
  }

  function handleSelectSample(text: string) {
    handleTextChange(text);
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setServerError(null);

    const cleaned = inputText.trim();
    if (cleaned.length < MIN_INPUT_LENGTH) {
      setValidationError(`Please describe the request in at least ${MIN_INPUT_LENGTH} characters.`);
      return;
    }
    if (cleaned.length > MAX_INPUT_LENGTH) {
      setValidationError(`Request cannot exceed ${MAX_INPUT_LENGTH} characters.`);
      return;
    }

    setValidationError(null);
    try {
      const created = await createRunMutation.mutateAsync({
        payload: { input_text: cleaned },
        idempotencyKey,
      });
      showToast("success", "Workflow run submitted.");
      navigate(`/runs/${created.id}`);
    } catch (err) {
      if (err instanceof ApiError) {
        setServerError(err.message);
      } else {
        setServerError("Unable to submit request. Please try again.");
      }
    }
  }

  return (
    <Layout
      title="Submit Request"
      actions={
        <Link
          to="/runs"
          className={cx(
            "inline-flex items-center rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700",
            focusRing,
          )}
        >
          View My Runs
        </Link>
      }
    >
      <div className="mx-auto max-w-3xl space-y-6">
        <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs dark:border-slate-800 dark:bg-slate-900">
          <div className="mb-4 flex items-start gap-3">
            <span className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-indigo-50 text-indigo-600 dark:bg-indigo-950/70 dark:text-indigo-400">
              <SparklesIcon size={18} />
            </span>
            <div>
              <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
                New Human-Approved Workflow Run
              </h2>
              <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
                Describe a customer support request or billing issue. The agent will classify it,
                gather read-only context, and propose an action for human approval before anything
                executes.
              </p>
            </div>
          </div>

          <div className="mb-5">
            <p className="mb-2 text-xs font-medium uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Try a sample scenario
            </p>
            <div className="flex flex-wrap gap-2">
              {SAMPLE_PROMPTS.map((sample) => (
                <button
                  key={sample.label}
                  type="button"
                  onClick={() => handleSelectSample(sample.text)}
                  className={cx(
                    "rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-700 transition-colors hover:border-indigo-300 hover:bg-indigo-50 hover:text-indigo-700 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-300 dark:hover:border-indigo-700 dark:hover:bg-indigo-950/60 dark:hover:text-indigo-300",
                    focusRing,
                  )}
                >
                  {sample.label}
                </button>
              ))}
            </div>
          </div>

          <form onSubmit={handleSubmit} noValidate className="space-y-4">
            {serverError ? (
              <div
                role="alert"
                className="flex items-start gap-2.5 rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-sm text-red-700 dark:border-red-900/60 dark:bg-red-950/50 dark:text-red-300"
              >
                <AlertIcon size={16} className="mt-0.5 shrink-0" />
                <span>{serverError}</span>
              </div>
            ) : null}

            <div>
              <div className="mb-1.5 flex items-center justify-between">
                <label
                  htmlFor="request-input"
                  className="block text-sm font-medium text-slate-700 dark:text-slate-200"
                >
                  Request description
                </label>
                <span
                  className={cx(
                    "text-xs tabular-nums",
                    trimmedLength > MAX_INPUT_LENGTH
                      ? "text-red-600 dark:text-red-400"
                      : "text-slate-400 dark:text-slate-500",
                  )}
                >
                  {trimmedLength} / {MAX_INPUT_LENGTH}
                </span>
              </div>
              <textarea
                id="request-input"
                rows={5}
                value={inputText}
                onChange={(e) => handleTextChange(e.target.value)}
                placeholder="Example: Customer CUST-101 says order ORD-5001 was double-billed $45.00 and requests a credit..."
                aria-invalid={Boolean(validationError)}
                aria-describedby={validationError ? "request-input-error" : "request-input-help"}
                className={cx(
                  "block w-full rounded-lg border bg-white px-3 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 dark:bg-slate-950 dark:text-slate-100 dark:placeholder:text-slate-500",
                  validationError
                    ? "border-red-400 dark:border-red-700"
                    : "border-slate-300 dark:border-slate-700",
                  focusRing,
                )}
              />
              {validationError ? (
                <p
                  id="request-input-error"
                  role="alert"
                  className="mt-1.5 text-xs text-red-600 dark:text-red-400"
                >
                  {validationError}
                </p>
              ) : (
                <p
                  id="request-input-help"
                  className="mt-1.5 text-xs text-slate-500 dark:text-slate-400"
                >
                  Include any mock customer ID (e.g. CUST-101) or order ID (e.g. ORD-5001) so the
                  agent can look up relevant context.
                </p>
              )}
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-4 dark:border-slate-800">
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Request reference:{" "}
                <code className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] text-slate-700 dark:bg-slate-800 dark:text-slate-300">
                  {idempotencyKey}
                </code>
              </p>

              <button
                type="submit"
                disabled={createRunMutation.isPending}
                className={cx(
                  "inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white shadow-xs transition-colors hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-60 dark:bg-indigo-500 dark:hover:bg-indigo-600",
                  focusRing,
                )}
              >
                {createRunMutation.isPending ? (
                  <>
                    <LoaderIcon size={16} className="animate-spin" />
                    <span>Running agent...</span>
                  </>
                ) : (
                  <>
                    <SendIcon size={16} />
                    <span>Submit Request</span>
                  </>
                )}
              </button>
            </div>
          </form>
        </div>
      </div>
    </Layout>
  );
}
