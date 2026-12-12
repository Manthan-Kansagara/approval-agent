import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { AppRoutes } from "../App";
import { ToastProvider } from "../components/ToastProvider";
import { AuthProvider } from "../hooks/useAuth";

const DEMO_USER = {
  id: "user-1",
  email: "priya@example.com",
  full_name: "Priya Requester",
  role: "requester" as const,
  is_active: true,
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

const SAMPLE_RUN = {
  id: "run-12345678",
  requester_id: "user-1",
  input_text: "Customer CUS-1001 reports duplicate charge on order ORD-5001 ($45.00).",
  state: "awaiting_approval" as const,
  classification: {
    category: "refund_request",
    urgency: "medium",
    confidence: 0.92,
    rationale: "Customer asks for refund of duplicate charge.",
  },
  proposed_action: {
    action_type: "issue_credit",
    arguments: { customer_id: "CUS-1001", amount: 45, reason: "Duplicate charge" },
    rationale: "Order ORD-5001 shows two identical charges.",
    evidence_used: ["lookup_customer", "check_order_status"],
    requires_admin_approval: false,
  },
  final_action: null,
  idempotency_key: "idem-1",
  failure_reason: null,
  completed_at: null,
  created_at: "2026-01-02T10:00:00Z",
  updated_at: "2026-01-02T10:01:00Z",
  gathered_context: { customer: "CUS-1001" },
  tool_calls: [
    {
      id: "tc-1",
      run_id: "run-12345678",
      tool_name: "lookup_customer",
      input: { customer_id: "CUS-1001" },
      output: { id: "CUS-1001", tier: "gold" },
      status: "success" as const,
      error_message: null,
      duration_ms: 12,
      attempt: 1,
      created_at: "2026-01-02T10:00:05Z",
    },
  ],
  approval: null,
  execution: null,
};

function renderAuthenticatedApp(initialEntries: string[]) {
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

describe("Requester runs workflow", () => {
  it("validates short request, submits with Idempotency-Key, and navigates to run timeline", async () => {
    const user = userEvent.setup();
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/v1/auth/refresh")) {
        return jsonResponse({ access_token: "tok-123", token_type: "bearer" });
      }
      if (url.endsWith("/api/v1/auth/me")) {
        return jsonResponse(DEMO_USER);
      }
      if (url.endsWith("/api/v1/runs") && init?.method === "POST") {
        return jsonResponse(SAMPLE_RUN, 201);
      }
      if (url.endsWith(`/api/v1/runs/${SAMPLE_RUN.id}`)) {
        return jsonResponse(SAMPLE_RUN);
      }
      if (url.includes(`/api/v1/runs/${SAMPLE_RUN.id}/audit`)) {
        return jsonResponse({
          items: [
            {
              id: "aud-1",
              run_id: SAMPLE_RUN.id,
              actor_type: "system",
              actor_id: null,
              event: "run.created",
              details: {},
              created_at: "2026-01-02T10:00:00Z",
            },
          ],
          total: 1,
          limit: 100,
          offset: 0,
        });
      }
      return jsonResponse({ error: { code: "NOT_FOUND", message: "Not found" } }, 404);
    });

    renderAuthenticatedApp(["/submit"]);

    const submitButton = await screen.findByRole("button", { name: /submit request/i });
    await user.type(screen.getByLabelText(/request description/i), "hi");
    await user.click(submitButton);
    expect(await screen.findByRole("alert")).toHaveTextContent(/at least 5 characters/i);

    await user.clear(screen.getByLabelText(/request description/i));
    await user.type(screen.getByLabelText(/request description/i), SAMPLE_RUN.input_text);
    await user.click(submitButton);

    await waitFor(() => {
      expect(screen.getByText(/Run ID: run-12345678/i)).toBeInTheDocument();
    });

    const postCall = fetchSpy.mock.calls.find(
      ([u, i]) =>
        (typeof u === "string" ? u : u.toString()).endsWith("/api/v1/runs") && i?.method === "POST",
    );
    expect(postCall).toBeDefined();
    const headers = postCall?.[1]?.headers as Record<string, string> | undefined;
    expect(headers?.["Idempotency-Key"]).toBeTruthy();
    expect(screen.getByText("lookup_customer")).toBeInTheDocument();
    expect(screen.getByText("issue_credit")).toBeInTheDocument();
    expect(screen.getByText("run.created")).toBeInTheDocument();
  });

  it("displays empty state and error state on My Runs page", async () => {
    let failRuns = false;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/v1/auth/refresh")) {
        return jsonResponse({ access_token: "tok-123", token_type: "bearer" });
      }
      if (url.endsWith("/api/v1/auth/me")) {
        return jsonResponse(DEMO_USER);
      }
      if (url.includes("/api/v1/runs")) {
        if (failRuns) {
          return jsonResponse(
            { error: { code: "SERVER_ERROR", message: "Database unavailable." } },
            503,
          );
        }
        return jsonResponse({ items: [], total: 0, limit: 10, offset: 0 });
      }
      return jsonResponse({}, 404);
    });

    const firstRender = renderAuthenticatedApp(["/runs"]);
    expect(await screen.findByText(/no workflow runs yet/i)).toBeInTheDocument();
    firstRender.unmount();

    failRuns = true;
    renderAuthenticatedApp(["/runs"]);
    expect(await screen.findByText(/could not load workflow runs/i)).toBeInTheDocument();
    expect(screen.getByText("Database unavailable.")).toBeInTheDocument();
  });
});
