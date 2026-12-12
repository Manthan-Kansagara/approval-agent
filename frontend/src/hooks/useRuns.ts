import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  approveRunRequest,
  createRunRequest,
  getRunAuditRequest,
  getRunDetailRequest,
  listAuditEventsRequest,
  listRunsRequest,
  rejectRunRequest,
  retryRunRequest,
  type ListRunsParams,
} from "../api/runs";
import type {
  ApproveRunInput,
  CreateRunInput,
  ListAuditParams,
  RejectRunInput,
} from "../api/types";
import { IN_PROGRESS_STATES } from "../lib/uiUtils";
import { useAuth } from "./useAuth";

export function useRunsList(params: ListRunsParams) {
  const { token } = useAuth();
  return useQuery({
    queryKey: ["runs", "list", params],
    queryFn: () => listRunsRequest(token!, params),
    enabled: Boolean(token),
  });
}

export function useRunDetail(runId: string | undefined) {
  const { token } = useAuth();
  return useQuery({
    queryKey: ["runs", "detail", runId],
    queryFn: () => getRunDetailRequest(token!, runId!),
    enabled: Boolean(token && runId),
    refetchInterval: (query) => {
      const state = query.state.data?.state;
      return state && IN_PROGRESS_STATES.has(state) ? 1500 : false;
    },
  });
}

export function useRunAudit(runId: string | undefined, runState?: string) {
  const { token } = useAuth();
  return useQuery({
    queryKey: ["runs", "audit", runId, runState],
    queryFn: () => getRunAuditRequest(token!, runId!),
    enabled: Boolean(token && runId),
  });
}

export function useAuditEvents(params: ListAuditParams, enabled = true) {
  const { token } = useAuth();
  return useQuery({
    queryKey: ["audit", "list", params],
    queryFn: () => listAuditEventsRequest(token!, params),
    enabled: Boolean(token) && enabled,
  });
}

export function useCreateRun() {
  const { token } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({
      payload,
      idempotencyKey,
    }: {
      payload: CreateRunInput;
      idempotencyKey: string;
    }) => createRunRequest(token!, payload, idempotencyKey),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["runs"] });
    },
  });
}

export function useApproveRun(runId: string) {
  const { token } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (payload: ApproveRunInput) => approveRunRequest(token!, runId, payload),
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: ["runs"] });
      void queryClient.invalidateQueries({ queryKey: ["audit"] });
    },
  });
}

export function useRejectRun(runId: string) {
  const { token } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (payload: RejectRunInput) => rejectRunRequest(token!, runId, payload),
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: ["runs"] });
      void queryClient.invalidateQueries({ queryKey: ["audit"] });
    },
  });
}

export function useRetryRun(runId: string) {
  const { token } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: () => retryRunRequest(token!, runId),
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: ["runs"] });
      void queryClient.invalidateQueries({ queryKey: ["audit"] });
    },
  });
}
