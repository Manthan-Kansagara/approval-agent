import { apiRequest } from "./client";
import type {
  ApproveRunInput,
  AuditLogResponse,
  CreateRunInput,
  ListAuditParams,
  PaginatedResponse,
  RejectRunInput,
  RunDetailResponse,
  RunState,
  RunSummaryResponse,
} from "./types";

export interface ListRunsParams {
  state?: RunState | "";
  limit?: number;
  offset?: number;
}

export function createRunRequest(
  token: string,
  payload: CreateRunInput,
  idempotencyKey: string,
): Promise<RunSummaryResponse> {
  return apiRequest<RunSummaryResponse>("/api/v1/runs", {
    method: "POST",
    token,
    body: payload,
    headers: {
      "Idempotency-Key": idempotencyKey,
    },
  });
}

export function listRunsRequest(
  token: string,
  params: ListRunsParams = {},
): Promise<PaginatedResponse<RunSummaryResponse>> {
  const search = new URLSearchParams();
  if (params.state) {
    search.set("state", params.state);
  }
  if (params.limit !== undefined) {
    search.set("limit", String(params.limit));
  }
  if (params.offset !== undefined) {
    search.set("offset", String(params.offset));
  }
  const qs = search.toString();
  return apiRequest<PaginatedResponse<RunSummaryResponse>>(`/api/v1/runs${qs ? `?${qs}` : ""}`, {
    method: "GET",
    token,
  });
}

export function getRunDetailRequest(token: string, runId: string): Promise<RunDetailResponse> {
  return apiRequest<RunDetailResponse>(`/api/v1/runs/${runId}`, {
    method: "GET",
    token,
  });
}

export function approveRunRequest(
  token: string,
  runId: string,
  payload: ApproveRunInput,
): Promise<RunDetailResponse> {
  return apiRequest<RunDetailResponse>(`/api/v1/runs/${runId}/approve`, {
    method: "POST",
    token,
    body: payload,
  });
}

export function rejectRunRequest(
  token: string,
  runId: string,
  payload: RejectRunInput,
): Promise<RunDetailResponse> {
  return apiRequest<RunDetailResponse>(`/api/v1/runs/${runId}/reject`, {
    method: "POST",
    token,
    body: payload,
  });
}

export function retryRunRequest(token: string, runId: string): Promise<RunDetailResponse> {
  return apiRequest<RunDetailResponse>(`/api/v1/runs/${runId}/retry`, {
    method: "POST",
    token,
  });
}

export function getRunAuditRequest(
  token: string,
  runId: string,
  limit = 100,
): Promise<PaginatedResponse<AuditLogResponse>> {
  return apiRequest<PaginatedResponse<AuditLogResponse>>(
    `/api/v1/runs/${runId}/audit?limit=${limit}`,
    {
      method: "GET",
      token,
    },
  );
}

export function listAuditEventsRequest(
  token: string,
  params: ListAuditParams = {},
): Promise<PaginatedResponse<AuditLogResponse>> {
  const search = new URLSearchParams();
  if (params.run_id) {
    search.set("run_id", params.run_id);
  }
  if (params.event) {
    search.set("event", params.event);
  }
  if (params.actor_type) {
    search.set("actor_type", params.actor_type);
  }
  if (params.limit !== undefined) {
    search.set("limit", String(params.limit));
  }
  if (params.offset !== undefined) {
    search.set("offset", String(params.offset));
  }
  const qs = search.toString();
  return apiRequest<PaginatedResponse<AuditLogResponse>>(`/api/v1/audit${qs ? `?${qs}` : ""}`, {
    method: "GET",
    token,
  });
}
