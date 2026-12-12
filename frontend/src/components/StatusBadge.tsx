import type { RunState, ToolCallStatus } from "../api/types";
import { cx, formatStateLabel, STATE_BADGE_STYLES, TOOL_STATUS_STYLES } from "../lib/uiUtils";

export function RunStateBadge({ state }: { state: RunState }) {
  return (
    <span
      className={cx(
        "inline-flex items-center rounded-md px-2 py-0.5 text-xs font-medium ring-1 ring-inset",
        STATE_BADGE_STYLES[state],
      )}
    >
      {formatStateLabel(state)}
    </span>
  );
}

export function ToolStatusBadge({ status }: { status: ToolCallStatus }) {
  return (
    <span
      className={cx(
        "inline-flex items-center rounded-md px-2 py-0.5 text-xs font-medium uppercase tracking-wide ring-1 ring-inset",
        TOOL_STATUS_STYLES[status],
      )}
    >
      {status}
    </span>
  );
}
