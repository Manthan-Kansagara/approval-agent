import { cx } from "../lib/uiUtils";
import { ClipboardCheckIcon, LockIcon, ShieldCheckIcon, SparklesIcon } from "./icons";

const BENEFITS = [
  {
    title: "Constrained read-only evidence",
    description: "The agent only inspects allowlisted lookups before making a proposal.",
    icon: SparklesIcon,
  },
  {
    title: "Mandatory human approval gate",
    description: "Every side-effect action pauses until a reviewer or admin signs off.",
    icon: ClipboardCheckIcon,
  },
  {
    title: "Idempotent & fully audited",
    description: "Database constraints prevent double execution while recording every event.",
    icon: LockIcon,
  },
];

export function AuthBrandPanel({ compact = false }: { compact?: boolean }) {
  return (
    <aside
      className={cx(
        "relative overflow-hidden bg-gradient-to-br from-sky-500 via-blue-600 to-indigo-700 px-6 py-7 text-white dark:from-[#111936] dark:via-[#1e1b4b] dark:to-[#0f172a] sm:px-10 sm:py-9 lg:flex lg:min-h-dvh lg:w-[40%] lg:shrink-0 lg:flex-col lg:justify-between lg:px-14 lg:py-12",
        compact ? "min-h-44 lg:min-h-dvh" : "min-h-48 lg:min-h-dvh",
      )}
    >
      <div
        aria-hidden="true"
        className="pointer-events-none absolute -right-56 -top-40 size-[30rem] rounded-full border border-white/15 bg-white/5"
      />
      <div
        aria-hidden="true"
        className="pointer-events-none absolute -bottom-32 -left-48 size-80 rounded-full border border-white/15 bg-white/5"
      />

      <div className="relative z-10">
        <div className="flex items-center gap-3">
          <div className="flex size-10 items-center justify-center rounded-xl bg-white/15 ring-1 ring-white/25 backdrop-blur-sm">
            <ShieldCheckIcon size={20} strokeWidth={1.75} />
          </div>
          <span className="text-[15px] font-semibold tracking-tight">Workflow Approval Agent</span>
        </div>

        <div className="mt-8 max-w-md lg:mt-20">
          <p className="mb-3 text-xs font-semibold uppercase tracking-[0.18em] text-blue-100/80">
            Human-in-the-loop triage
          </p>
          <p className="max-w-lg text-3xl font-semibold leading-[1.1] tracking-tight sm:text-4xl lg:text-5xl">
            AI proposes. Humans approve.
          </p>
          <p className="mt-4 max-w-sm text-[15px] leading-7 text-blue-50/85">
            Submit service requests, watch read-only investigation steps, and verify every action
            before anything runs.
          </p>
        </div>
      </div>

      <div className="relative z-10 mt-10 hidden space-y-5 lg:block">
        {BENEFITS.map(({ title, description, icon: Icon }) => (
          <div key={title} className="flex items-start gap-3.5">
            <div className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-lg bg-white/15 text-blue-50 ring-1 ring-white/15">
              <Icon size={18} />
            </div>
            <div>
              <p className="text-sm font-semibold text-white">{title}</p>
              <p className="mt-1 text-[13px] leading-5 text-blue-50/75">{description}</p>
            </div>
          </div>
        ))}
      </div>
    </aside>
  );
}
