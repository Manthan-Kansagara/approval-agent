export type UserRole = "requester" | "reviewer" | "admin";

export type RunState =
  | "received"
  | "classified"
  | "gathering"
  | "proposed"
  | "awaiting_approval"
  | "approved"
  | "rejected"
  | "executing"
  | "completed"
  | "failed"
  | "needs_manual_review";

export type ToolCallStatus = "success" | "error" | "denied";
export type ApprovalDecision = "approved" | "rejected" | "edited_approved";
export type ExecutionStatus = "succeeded" | "failed";
export type AuditActorType = "system" | "model" | "user";

export interface UserResponse {
  id: string;
  email: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
}

export interface LoginInput {
  email: string;
  password: string;
}

export interface RegisterInput {
  email: string;
  full_name: string;
  password: string;
}

export interface ApiErrorDetail {
  code?: string;
  message?: string;
  details?: unknown;
}

export interface ApiErrorEnvelope {
  error?: ApiErrorDetail;
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface ClassificationData {
  category: string;
  urgency: string;
  confidence: number;
  rationale: string;
}

export interface ActionData {
  action_type: string;
  arguments: Record<string, unknown>;
  rationale?: string;
  evidence_used?: string[];
  requires_admin_approval?: boolean;
}

export interface ToolCallResponse {
  id: string;
  run_id: string;
  tool_name: string;
  input: Record<string, unknown>;
  output: Record<string, unknown> | null;
  status: ToolCallStatus;
  error_message: string | null;
  duration_ms: number | null;
  attempt: number;
  created_at: string;
}

export interface ApprovalResponse {
  id: string;
  run_id: string;
  reviewer_id: string;
  decision: ApprovalDecision;
  comment: string | null;
  edited_action: Record<string, unknown> | null;
  decided_at: string;
}

export interface ExecutionResponse {
  id: string;
  run_id: string;
  action_type: string;
  payload: Record<string, unknown>;
  execution_key: string;
  status: ExecutionStatus;
  result: Record<string, unknown> | null;
  executed_at: string;
}

export interface RunSummaryResponse {
  id: string;
  requester_id: string;
  input_text: string;
  state: RunState;
  classification: ClassificationData | null;
  proposed_action: ActionData | null;
  final_action: ActionData | null;
  idempotency_key: string;
  failure_reason: string | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface RunDetailResponse extends RunSummaryResponse {
  gathered_context: Record<string, unknown> | null;
  tool_calls: ToolCallResponse[];
  approval: ApprovalResponse | null;
  execution: ExecutionResponse | null;
}

export interface AuditLogResponse {
  id: string;
  run_id: string;
  actor_type: AuditActorType;
  actor_id: string | null;
  event: string;
  details: Record<string, unknown>;
  created_at: string;
}

export interface CreateRunInput {
  input_text: string;
}
export interface EditedActionInput {
  action_type: string;
  arguments: Record<string, unknown>;
}

export interface ApproveRunInput {
  comment?: string | null;
  edited_action?: EditedActionInput | null;
}

export interface RejectRunInput {
  comment?: string | null;
}

export interface ListAuditParams {
  run_id?: string;
  event?: string;
  actor_type?: AuditActorType | "";
  limit?: number;
  offset?: number;
}
