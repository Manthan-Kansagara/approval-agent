import { apiRequest } from "./client";
import type {
  AuditLogResponse,
  CreateRunInput,
  PaginatedResponse,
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
