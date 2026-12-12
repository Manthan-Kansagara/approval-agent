import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  createRunRequest,
  getRunAuditRequest,
  getRunDetailRequest,
  listRunsRequest,
  type ListRunsParams,
} from "../api/runs";
import type { CreateRunInput } from "../api/types";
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
