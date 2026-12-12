import { useEffect, useId, useRef, useState, type ComponentType, type ReactNode } from "react";
import { Link, NavLink, useNavigate } from "react-router-dom";

import type { UserResponse, UserRole } from "../api/types";
import { useAuth } from "../hooks/useAuth";
import { cx, focusRing } from "../lib/uiUtils";
import { Avatar } from "./Avatar";
import { ThemeToggle } from "./ThemeToggle";
import {
  ChevronDownIcon,
  ClipboardCheckIcon,
  FileTextIcon,
  ListIcon,
  LogOutIcon,
  MenuIcon,
  SendIcon,
  ShieldCheckIcon,
  XIcon,
} from "./icons";

interface NavItem {
  to: string;
  label: string;
  icon: ComponentType<{ size?: number; className?: string }>;
  roles?: UserRole[];
}

const NAV_ITEMS: NavItem[] = [
  { to: "/submit", label: "Submit Request", icon: SendIcon },
  { to: "/runs", label: "My Runs", icon: ListIcon },
  { to: "/review", label: "Review Queue", icon: ClipboardCheckIcon, roles: ["reviewer", "admin"] },
  { to: "/audit", label: "Audit Log", icon: FileTextIcon, roles: ["admin"] },
];

function Brand() {
  return (
    <Link to="/runs" className={cx("flex items-center gap-2.5 rounded-lg py-0.5", focusRing)}>
      <span className="flex size-7 items-center justify-center rounded-lg bg-indigo-600 text-white shadow-sm">
        <ShieldCheckIcon size={16} strokeWidth={2} />
      </span>
      <span className="text-sm font-semibold tracking-tight text-slate-900 dark:text-slate-100">
        Approval Agent
      </span>
    </Link>
  );
}

function SidebarNav({ onNavigate }: { onNavigate?: () => void }) {
  const headingId = useId();
  const { user } = useAuth();
  const visibleItems = NAV_ITEMS.filter(
    (item) => !item.roles || (user ? item.roles.includes(user.role) : false),
  );
  return (
    <nav aria-label="Main navigation" className="flex flex-col gap-4">
      <div>
        <h2
          id={headingId}
          className="px-2.5 pb-1.5 text-xs font-medium text-slate-500 dark:text-slate-400"
        >
          Workspace
        </h2>
        <ul aria-labelledby={headingId} className="flex flex-col gap-0.5">
          {visibleItems.map(({ to, label, icon: Icon }) => (
            <li key={to}>
              <NavLink
                to={to}
                end
                onClick={onNavigate}
                className={({ isActive }) =>
                  cx(
                    "group flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm transition-colors",
                    isActive
                      ? "bg-gradient-to-r from-sky-100/90 to-indigo-50/75 font-medium text-sky-900 shadow-xs ring-1 ring-sky-200/90 dark:from-indigo-950/80 dark:to-sky-950/50 dark:text-indigo-200 dark:ring-indigo-500/35"
                      : "text-slate-700 hover:bg-sky-50/70 hover:text-slate-900 dark:text-slate-300 dark:hover:bg-slate-800/80 dark:hover:text-white",
                    focusRing,
                  )
                }
              >
                {({ isActive }) => (
                  <>
                    <Icon
                      size={16}
                      className={cx(
                        isActive
                          ? "text-indigo-600 dark:text-indigo-400"
                          : "text-slate-500 group-hover:text-slate-700 dark:text-slate-400 dark:group-hover:text-slate-200",
                      )}
                    />
                    {label}
                  </>
                )}
              </NavLink>
            </li>
          ))}
        </ul>
      </div>
    </nav>
  );
}

const ROLE_STYLES: Record<UserRole, string> = {
  admin:
    "bg-indigo-50 text-indigo-700 ring-indigo-200 dark:bg-indigo-950/70 dark:text-indigo-300 dark:ring-indigo-800/80",
  reviewer:
    "bg-sky-50 text-sky-700 ring-sky-200 dark:bg-sky-950/70 dark:text-sky-300 dark:ring-sky-800/80",
  requester:
    "bg-slate-100 text-slate-700 ring-slate-200 dark:bg-slate-800 dark:text-slate-300 dark:ring-slate-700",
};

function RoleBadge({ role }: { role: UserRole }) {
  const label = role.charAt(0).toUpperCase() + role.slice(1);
  return (
    <span
      className={cx(
        "rounded-md px-1.5 py-0.5 text-[11px] font-medium leading-none ring-1 ring-inset",
        ROLE_STYLES[role],
      )}
    >
      {label}
    </span>
  );
}

function UserMenu({ user, onSignOut }: { user: UserResponse; onSignOut: () => void }) {
  const [open, setOpen] = useState(false);
  const menuId = useId();
  const rootRef = useRef<HTMLDivElement>(null);
  const buttonRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    const onPointer = (e: PointerEvent) => {
      if (!rootRef.current?.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
        buttonRef.current?.focus();
      }
    };
    document.addEventListener("pointerdown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", onPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  return (
    <div ref={rootRef} className="relative">
      <button
        ref={buttonRef}
        type="button"
        aria-expanded={open}
        aria-controls={menuId}
        onClick={() => setOpen((v) => !v)}
        className={cx(
          "flex items-center gap-2.5 rounded-lg py-1 pl-1 pr-2 text-left transition-colors hover:bg-slate-100 dark:hover:bg-slate-800",
          focusRing,
        )}
      >
        <Avatar name={user.full_name} size="md" decorative />
        <span className="hidden min-w-0 sm:block">
          <span className="flex items-center gap-2">
            <span className="truncate text-sm font-medium text-slate-900 dark:text-slate-100">
              {user.full_name}
            </span>
            <RoleBadge role={user.role} />
          </span>
        </span>
        <ChevronDownIcon size={14} className="text-slate-400 dark:text-slate-500" />
      </button>

      {open && (
        <div
          id={menuId}
          role="menu"
          className="absolute right-0 z-30 mt-2 w-60 origin-top-right rounded-xl border border-slate-200 bg-white p-1.5 shadow-lg shadow-slate-900/10 dark:border-slate-800 dark:bg-slate-900 dark:shadow-black/50"
        >
          <div className="border-b border-slate-100 px-2.5 py-2 dark:border-slate-800">
            <div className="flex items-center justify-between gap-2">
              <p className="truncate text-sm font-medium text-slate-900 dark:text-slate-100">
                {user.full_name}
              </p>
              <RoleBadge role={user.role} />
            </div>
            <p className="truncate text-xs text-slate-500 dark:text-slate-400">{user.email}</p>
          </div>
          <div className="pt-1">
            <button
              type="button"
              role="menuitem"
              onClick={() => {
                setOpen(false);
                onSignOut();
              }}
              className={cx(
                "flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-sm text-slate-700 transition-colors hover:bg-slate-100 hover:text-slate-900 dark:text-slate-300 dark:hover:bg-slate-800 dark:hover:text-white",
                focusRing,
              )}
            >
              <LogOutIcon size={15} className="text-slate-400 dark:text-slate-500" />
              Sign out
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

export function Layout({
  title,
  actions,
  children,
}: {
  title: string;
  actions?: ReactNode;
  children: ReactNode;
}) {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [drawerOpen, setDrawerOpen] = useState(false);

  const handleSignOut = () => {
    logout();
    navigate("/login", { replace: true });
  };

  return (
    <div className="min-h-dvh bg-slate-50 text-slate-900 dark:bg-slate-950 dark:text-slate-100">
      <div className="flex min-h-dvh">
        <aside className="hidden w-60 shrink-0 flex-col border-r border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900 md:flex">
          <div className="flex h-14 items-center border-b border-slate-200 px-4 dark:border-slate-800">
            <Brand />
          </div>
          <div className="flex-1 overflow-y-auto px-3 py-4">
            <SidebarNav />
          </div>
          <div className="border-t border-slate-200 px-4 py-3 dark:border-slate-800">
            <p className="text-[11px] text-slate-400 dark:text-slate-500">
              Human-approved workflow triage
            </p>
          </div>
        </aside>

        {drawerOpen && (
          <div
            className="fixed inset-0 z-40 md:hidden"
            role="dialog"
            aria-modal="true"
            aria-label="Navigation menu"
          >
            <div
              className="fixed inset-0 bg-slate-900/40 backdrop-blur-[1px]"
              onClick={() => setDrawerOpen(false)}
            />
            <div className="relative flex h-full w-64 max-w-[80vw] flex-col border-r border-slate-200 bg-white shadow-xl dark:border-slate-800 dark:bg-slate-900">
              <div className="flex h-14 items-center justify-between border-b border-slate-200 px-4 dark:border-slate-800">
                <Brand />
                <button
                  type="button"
                  onClick={() => setDrawerOpen(false)}
                  aria-label="Close navigation menu"
                  className={cx(
                    "rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-slate-800",
                    focusRing,
                  )}
                >
                  <XIcon size={18} />
                </button>
              </div>
              <div className="flex-1 overflow-y-auto px-3 py-4">
                <SidebarNav onNavigate={() => setDrawerOpen(false)} />
              </div>
            </div>
          </div>
        )}

        <div className="flex min-w-0 flex-1 flex-col">
          <header className="sticky top-0 z-20 flex h-14 shrink-0 items-center justify-between gap-4 border-b border-slate-200 bg-white/95 px-4 backdrop-blur supports-[backdrop-filter]:bg-white/85 dark:border-slate-800 dark:bg-slate-900/95 dark:supports-[backdrop-filter]:bg-slate-900/85 sm:px-6">
            <div className="flex min-w-0 items-center gap-3">
              <button
                type="button"
                onClick={() => setDrawerOpen(true)}
                aria-label="Open navigation menu"
                className={cx(
                  "-ml-1.5 rounded-lg p-1.5 text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800 md:hidden",
                  focusRing,
                )}
              >
                <MenuIcon size={20} />
              </button>
              <h1 className="truncate text-base font-semibold tracking-tight text-slate-900 dark:text-slate-100">
                {title}
              </h1>
            </div>

            <div className="flex items-center gap-3">
              {actions}
              <ThemeToggle />
              {user && <UserMenu user={user} onSignOut={handleSignOut} />}
            </div>
          </header>

          <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 sm:px-6">{children}</main>
        </div>
      </div>
    </div>
  );
}
