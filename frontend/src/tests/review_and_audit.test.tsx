import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { AppRoutes } from "../App";
import type { RunDetailResponse } from "../api/types";
import { ToastProvider } from "../components/ToastProvider";
import { AuthProvider } from "../hooks/useAuth";

const REVIEWER_USER = {
  id: "reviewer-1",
  email: "reviewer@example.com",
  full_name: "Sam Reviewer",
  role: "reviewer" as const,
  is_active: true,
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

const ADMIN_USER = {
  id: "admin-1",
  email: "admin@example.com",
  full_name: "Alex Admin",
  role: "admin" as const,
  is_active: true,
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

const AWAITING_RUN: RunDetailResponse = {
  id: "run-review-1",
  requester_id: "requester-99",
  input_text: "Customer CUS-1001 asks for $45.00 credit for duplicate charge.",
  state: "awaiting_approval" as const,
  classification: {
    category: "refund_request",
    urgency: "medium",
    confidence: 0.9,
    rationale: "Duplicate billing report.",
  },
  proposed_action: {
    action_type: "issue_credit",
    arguments: { customer_id: "CUS-1001", amount: 45, reason: "Duplicate charge" },
    rationale: "Verified double charge.",
    evidence_used: ["lookup_customer"],
    requires_admin_approval: false,
  },
  final_action: null,
  idempotency_key: "idem-rev-1",
  failure_reason: null,
  completed_at: null,
  created_at: "2026-01-02T10:00:00Z",
  updated_at: "2026-01-02T10:01:00Z",
  gathered_context: null,
  tool_calls: [],
  approval: null,
  execution: null,
};

function renderWithAuth(initialEntries: string[]) {
  window.localStorage.setItem("approval_agent_has_session", "1");
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <AuthProvider>
          <MemoryRouter initialEntries={initialEntries}>
            <AppRoutes />
          </MemoryRouter>
        </AuthProvider>
      </ToastProvider>
    </QueryClientProvider>,
  );
}

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("Review queue, approval actions, and admin audit page", () => {
  it("lists awaiting runs in Review Queue and blocks double-click approve", async () => {
    const user = userEvent.setup();
    let approveCalls = 0;
    let resolveApprove: ((resp: Response) => void) | null = null;

    const completedRun = {
      ...AWAITING_RUN,
      state: "completed" as const,
      updated_at: "2026-01-02T10:05:00Z",
      approval: {
        id: "app-1",
        run_id: AWAITING_RUN.id,
        reviewer_id: REVIEWER_USER.id,
        decision: "approved" as const,
        comment: "Looks valid",
        edited_action: null,
        decided_at: "2026-01-02T10:05:00Z",
      },
      execution: {
        id: "exec-1",
        run_id: AWAITING_RUN.id,
        action_type: "issue_credit",
        payload: { customer_id: "CUS-1001", amount: 45 },
        execution_key: "exec-key-1",
        status: "succeeded" as const,
        result: { credit_id: "CRD-1" },
        executed_at: "2026-01-02T10:05:01Z",
      },
    };
    let currentRun: RunDetailResponse = AWAITING_RUN;

    vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/v1/auth/refresh")) {
        return Promise.resolve(jsonResponse({ access_token: "tok-rev", token_type: "bearer" }));
      }
      if (url.endsWith("/api/v1/auth/me")) {
        return Promise.resolve(jsonResponse(REVIEWER_USER));
      }
      if (url.includes("/api/v1/runs?") && (!init?.method || init.method === "GET")) {
        return Promise.resolve(
          jsonResponse({ items: [currentRun], total: 1, limit: 10, offset: 0 }),
        );
      }
      if (url.endsWith(`/api/v1/runs/${AWAITING_RUN.id}/approve`) && init?.method === "POST") {
        approveCalls += 1;
        currentRun = completedRun;
        return new Promise<Response>((resolve) => {
          resolveApprove = resolve;
        });
      }
      if (url.endsWith(`/api/v1/runs/${AWAITING_RUN.id}`)) {
        return Promise.resolve(jsonResponse(currentRun));
      }
      if (url.includes(`/api/v1/runs/${AWAITING_RUN.id}/audit`)) {
        return Promise.resolve(jsonResponse({ items: [], total: 0, limit: 100, offset: 0 }));
      }
      return Promise.resolve(jsonResponse({}, 404));
    });

    renderWithAuth(["/review"]);

    const inspectLink = await screen.findByRole("link", { name: /inspect & decide/i });
    await user.click(inspectLink);

    const approveBtn = await screen.findByRole("button", { name: /approve & execute/i });
    await user.type(screen.getByLabelText(/reviewer comment/i), "Looks valid");

    // Trigger rapid double-click while the first POST is still unresolved
    await user.dblClick(approveBtn);
    expect(approveCalls).toBe(1);

    resolveApprove!(jsonResponse(completedRun));
    await waitFor(() => {
      expect(screen.getByText(/4\. Human Decision/i)).toBeInTheDocument();
    });
    expect(approveCalls).toBe(1);
  });

  it("blocks self-approval and restricts /audit to admin users", async () => {
    const ownRun = {
      ...AWAITING_RUN,
      requester_id: REVIEWER_USER.id,
    };

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/v1/auth/refresh")) {
        return jsonResponse({ access_token: "tok-rev", token_type: "bearer" });
      }
      if (url.endsWith("/api/v1/auth/me")) {
        return jsonResponse(REVIEWER_USER);
      }
      if (url.endsWith(`/api/v1/runs/${ownRun.id}`)) {
        return jsonResponse(ownRun);
      }
      if (url.includes(`/api/v1/runs/${ownRun.id}/audit`)) {
        return jsonResponse({ items: [], total: 0, limit: 100, offset: 0 });
      }
      return jsonResponse({}, 404);
    });

    const first = renderWithAuth([`/runs/${ownRun.id}`]);
    expect(await screen.findByText(/self-approval blocked/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /approve & execute/i })).toBeDisabled();
    expect(screen.getByRole("button", { name: /reject/i })).toBeDisabled();
    first.unmount();

    renderWithAuth(["/audit"]);
    expect(await screen.findByText(/access restricted/i)).toBeInTheDocument();
  });

  it("supports edit-and-approve, retry on failed runs, and admin Audit Log filtering", async () => {
    const user = userEvent.setup();
    const approvedBodies: string[] = [];
    let retried = false;

    const failedRun = {
      ...AWAITING_RUN,
      id: "run-failed-1",
      state: "failed" as const,
      failure_reason: "Temporary timeout",
    };

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/v1/auth/refresh")) {
        return jsonResponse({ access_token: "tok-admin", token_type: "bearer" });
      }
      if (url.endsWith("/api/v1/auth/me")) {
        return jsonResponse(ADMIN_USER);
      }
      if (url.endsWith(`/api/v1/runs/${AWAITING_RUN.id}/approve`) && init?.method === "POST") {
        approvedBodies.push(String(init.body ?? ""));
        return jsonResponse({ ...AWAITING_RUN, state: "completed" });
      }
      if (url.endsWith(`/api/v1/runs/${failedRun.id}/retry`) && init?.method === "POST") {
        retried = true;
        return jsonResponse({ ...failedRun, state: "gathering", failure_reason: null });
      }
      if (url.endsWith(`/api/v1/runs/${AWAITING_RUN.id}`)) {
        return jsonResponse(AWAITING_RUN);
      }
      if (url.endsWith(`/api/v1/runs/${failedRun.id}`)) {
        return jsonResponse(failedRun);
      }
      if (url.includes("/audit") && url.includes("/runs/")) {
        return jsonResponse({ items: [], total: 0, limit: 100, offset: 0 });
      }
      if (url.includes("/api/v1/audit")) {
        return jsonResponse({
          items: [
            {
              id: "aud-admin-1",
              run_id: AWAITING_RUN.id,
              actor_type: "user",
              actor_id: ADMIN_USER.id,
              event: "run.approved",
              details: { decision: "edited_approved" },
              created_at: "2026-01-02T10:10:00Z",
            },
          ],
          total: 1,
          limit: 20,
          offset: 0,
        });
      }
      return jsonResponse({}, 404);
    });

    const editRender = renderWithAuth([`/runs/${AWAITING_RUN.id}`]);
    await user.click(await screen.findByRole("button", { name: /edit action before approving/i }));
    await user.selectOptions(screen.getByLabelText(/action type/i), "create_ticket");
    const argsField = screen.getByLabelText(/action arguments/i);
    await user.clear(argsField);
    await user.click(argsField);
    await user.paste('{"customer_id":"CUS-1001","subject":"Review","priority":"high"}');
    await user.click(screen.getByRole("button", { name: /save edit & approve/i }));

    await waitFor(() => {
      expect(approvedBodies).toHaveLength(1);
    });
    expect(approvedBodies[0]).toContain("create_ticket");
    editRender.unmount();

    const retryRender = renderWithAuth([`/runs/${failedRun.id}`]);
    await user.click(await screen.findByRole("button", { name: /retry run/i }));
    await waitFor(() => {
      expect(retried).toBe(true);
    });
    retryRender.unmount();

    renderWithAuth(["/audit"]);
    expect(await screen.findByText("run.approved")).toBeInTheDocument();
  });
});
