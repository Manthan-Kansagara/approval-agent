import { useState, type FormEvent } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";

import { ApiError } from "../api/client";
import { AuthBrandPanel } from "../components/AuthBrandPanel";
import { ThemeToggle } from "../components/ThemeToggle";
import { useToast } from "../components/ToastProvider";
import { AlertIcon, EyeIcon, EyeOffIcon, LoaderIcon } from "../components/icons";
import { useAuth } from "../hooks/useAuth";
import { getDemoAccountOptions, type DemoAccountOption } from "../lib/demoAuth";
import { cx, focusRing } from "../lib/uiUtils";

const inputClass =
  "block h-12 w-full rounded-xl border border-slate-300 bg-white px-4 text-[15px] text-slate-900 placeholder:text-slate-400 transition-colors hover:border-slate-400 focus:border-indigo-500 focus:outline-none focus:ring-4 focus:ring-indigo-500/15 dark:border-slate-700 dark:bg-slate-950/70 dark:text-slate-100 dark:placeholder:text-slate-500 dark:hover:border-slate-600 dark:focus:border-indigo-400 dark:focus:ring-indigo-400/20";

export function LoginPage() {
  const { isAuthenticated, login } = useAuth();
  const { showToast } = useToast();
  const navigate = useNavigate();
  const location = useLocation();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [activeDemoId, setActiveDemoId] = useState<DemoAccountOption["id"] | null>(null);

  const demoOptions = getDemoAccountOptions();
  const fromPath =
    (location.state as { from?: { pathname?: string } } | null)?.from?.pathname ?? "/runs";

  if (isAuthenticated) {
    return <Navigate to={fromPath} replace />;
  }

  const signInWithCredentials = async (targetEmail: string, targetPassword: string) => {
    setErrorMessage(null);
    setIsSubmitting(true);
    try {
      const signedInUser = await login({ email: targetEmail, password: targetPassword });
      showToast("success", `Welcome back, ${signedInUser.full_name}.`);
      navigate(fromPath, { replace: true });
    } catch (err) {
      if (err instanceof ApiError) {
        setErrorMessage(err.message);
      } else {
        setErrorMessage("Unable to sign in right now. Please try again.");
      }
    } finally {
      setIsSubmitting(false);
      setActiveDemoId(null);
    }
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setErrorMessage(null);

    const trimmedEmail = email.trim().toLowerCase();
    if (!trimmedEmail || !trimmedEmail.includes("@")) {
      setErrorMessage("Please enter a valid email address.");
      return;
    }
    if (!password) {
      setErrorMessage("Please enter your password.");
      return;
    }

    await signInWithCredentials(trimmedEmail, password);
  };

  const handleDemoSignIn = async (option: DemoAccountOption) => {
    setEmail(option.email);
    setPassword(option.password);
    setActiveDemoId(option.id);
    await signInWithCredentials(option.email, option.password);
  };

  return (
    <div className="flex min-h-dvh flex-col bg-slate-50 dark:bg-slate-950 lg:flex-row">
      <AuthBrandPanel />

      <main className="flex flex-1 flex-col items-center justify-center px-4 py-8 sm:px-8 lg:px-12 lg:py-16">
        <div className="mb-4 flex w-full max-w-[480px] justify-end">
          <ThemeToggle />
        </div>
        <div className="w-full max-w-[480px] rounded-2xl border border-slate-200 bg-white p-6 shadow-sm shadow-slate-900/5 dark:border-slate-800 dark:bg-slate-900 dark:shadow-black/40 sm:p-10">
          <div className="mb-8">
            <p className="mb-2 text-xs font-semibold uppercase tracking-[0.18em] text-indigo-600 dark:text-indigo-400 lg:hidden">
              Workflow Approval Agent
            </p>
            <h1 className="text-3xl font-semibold tracking-tight text-slate-950 dark:text-white sm:text-4xl">
              Sign in to Approval Agent
            </h1>
            <p className="mt-2.5 text-[15px] leading-6 text-slate-600 dark:text-slate-400">
              Submit requests, inspect tool evidence, and review human-approved actions.
            </p>
          </div>

          {errorMessage && (
            <div
              role="alert"
              className="mb-6 flex items-start gap-3 rounded-xl border border-red-200 bg-red-50 px-4 py-3.5 text-sm leading-5 text-red-800 dark:border-red-900/70 dark:bg-red-950/60 dark:text-red-300"
            >
              <AlertIcon size={18} className="mt-0.5 shrink-0" />
              <span>{errorMessage}</span>
            </div>
          )}

          <form onSubmit={(e) => void handleSubmit(e)} className="space-y-5" noValidate>
            <div>
              <label
                htmlFor="login-email"
                className="mb-2 block text-sm font-semibold text-slate-800 dark:text-slate-200"
              >
                Email address
              </label>
              <input
                id="login-email"
                name="email"
                type="email"
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@example.com"
                className={inputClass}
                required
              />
            </div>

            <div>
              <div className="mb-2 flex items-center justify-between gap-4">
                <label
                  htmlFor="login-password"
                  className="block text-sm font-semibold text-slate-800 dark:text-slate-200"
                >
                  Password
                </label>
                <button
                  type="button"
                  onClick={() => setShowPassword((current) => !current)}
                  aria-pressed={showPassword}
                  className={cx(
                    "rounded text-xs font-semibold text-indigo-700 transition-colors hover:text-indigo-900 dark:text-indigo-400 dark:hover:text-indigo-300",
                    focusRing,
                  )}
                >
                  {showPassword ? "Hide password" : "Show password"}
                </button>
              </div>
              <div className="relative">
                <input
                  id="login-password"
                  name="password"
                  type={showPassword ? "text" : "password"}
                  autoComplete="current-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Enter your password"
                  className={cx(inputClass, "pr-12")}
                  required
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((current) => !current)}
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  className={cx(
                    "absolute right-2.5 top-1/2 -translate-y-1/2 rounded-lg p-1.5 text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-700 dark:text-slate-500 dark:hover:bg-slate-800 dark:hover:text-slate-200",
                    focusRing,
                  )}
                >
                  {showPassword ? <EyeOffIcon size={18} /> : <EyeIcon size={18} />}
                </button>
              </div>
            </div>

            <button
              type="submit"
              disabled={isSubmitting}
              className={cx(
                "inline-flex h-12 w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 px-5 text-[15px] font-semibold text-white shadow-sm transition-all hover:from-blue-700 hover:to-indigo-700 disabled:cursor-not-allowed disabled:opacity-60",
                focusRing,
              )}
            >
              {isSubmitting && activeDemoId === null ? (
                <>
                  <LoaderIcon size={17} className="animate-spin" />
                  Signing in...
                </>
              ) : (
                "Sign in"
              )}
            </button>
          </form>

          <div className="mt-7 border-t border-slate-200 pt-6 dark:border-slate-800">
            <p className="mb-3 text-xs font-semibold uppercase tracking-[0.14em] text-slate-500 dark:text-slate-400">
              Quick demo accounts (fake seed data)
            </p>
            <div className="space-y-2">
              {demoOptions.map((option) => (
                <button
                  key={option.id}
                  type="button"
                  disabled={isSubmitting}
                  onClick={() => void handleDemoSignIn(option)}
                  className={cx(
                    "flex w-full items-center justify-between gap-3 rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-left transition-colors hover:border-indigo-300 hover:bg-indigo-50/60 disabled:cursor-not-allowed disabled:opacity-60 dark:border-slate-700 dark:bg-slate-800/60 dark:hover:border-indigo-700 dark:hover:bg-indigo-950/50",
                    focusRing,
                  )}
                >
                  <span className="min-w-0">
                    <span className="block text-xs font-semibold text-slate-800 dark:text-slate-200">
                      {option.label}
                    </span>
                    <span className="block truncate text-[11px] text-slate-500 dark:text-slate-400">
                      {option.description}
                    </span>
                  </span>
                  <span className="shrink-0 text-xs font-semibold text-indigo-600 dark:text-indigo-400">
                    {isSubmitting && activeDemoId === option.id ? "Signing in..." : "Use"}
                  </span>
                </button>
              ))}
            </div>
          </div>

          <p className="mt-6 text-center text-sm text-slate-600 dark:text-slate-400">
            New requester?{" "}
            <Link
              to="/register"
              className="font-semibold text-indigo-600 hover:text-indigo-700 dark:text-indigo-400 dark:hover:text-indigo-300"
            >
              Create an account
            </Link>
          </p>
        </div>
      </main>
    </div>
  );
}
