import { useQuery } from "@tanstack/react-query";
import { type FormEvent, type ReactNode, useState } from "react";
import { Link, Navigate, useLocation, useNavigate, useSearchParams } from "react-router-dom";

import { ROLE_LABELS, useAuth } from "../../app/auth";
import { Button } from "../../components/ui/Button";
import { Field, Input } from "../../components/ui/Form";
import { Alert, Spinner } from "../../components/ui/States";
import type { Role } from "../../demo/types";
import { ApiError } from "../../lib/api";
import { authApi } from "../../lib/backend";
import { cn } from "../../lib/format";

/** Accounts created by `python -m app.cli seed-demo` (never available in production). */
const DEMO_ACCOUNTS: { email: string; role: Role; name: string }[] = [
  { email: "owner@demo.example.com", role: "org_owner", name: "Asha Menon" },
  { email: "admin@demo.example.com", role: "org_admin", name: "Rahul Iyer" },
  { email: "engineer@demo.example.com", role: "engineer", name: "Priya Nair" },
  { email: "estimator@demo.example.com", role: "estimator", name: "Vikram Desai" },
  { email: "viewer@demo.example.com", role: "viewer", name: "Neha Joshi" },
  { email: "platform@demo.example.com", role: "platform_admin", name: "SpecRuby Support" },
];
const SHOW_DEMO_ACCOUNTS = import.meta.env.VITE_SHOW_DEMO_ACCOUNTS !== "false";
const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function message(e: unknown) {
  return e instanceof Error ? e.message : "Something went wrong";
}

/** Field-level messages from a 422 response, keyed by field name. */
function fieldErrors(e: unknown): Record<string, string> {
  if (!(e instanceof ApiError) || e.code !== "VALIDATION_ERROR" || !Array.isArray(e.details)) return {};
  return Object.fromEntries((e.details as { field: string; message: string }[]).map((d) => [d.field, d.message.replace(/^Value error, /, "")]));
}

function AuthLayout({ title, subtitle, children }: { title: string; subtitle: string; children: ReactNode }) {
  return (
    <div className="grid min-h-screen lg:grid-cols-2">
      <div className="hidden flex-col justify-between bg-navy-900 p-10 text-white lg:flex">
        <div className="flex items-center gap-2">
          <span className="grid h-8 w-8 place-items-center rounded bg-white font-bold text-navy-800">S</span>
          <span className="text-lg font-semibold">SpecRuby</span>
        </div>
        <div className="max-w-md">
          <h2 className="text-3xl leading-tight font-semibold">From engineering drawing to customer quotation.</h2>
          <ul className="mt-6 space-y-3 text-sm text-navy-100">
            <li>• Drawing analysis with source references and confidence for every value</li>
            <li>• Deterministic costing from your own machine and material rates</li>
            <li>• Feasibility, process plans, tooling, gauges and quality plans</li>
            <li>• Engineer approval before anything reaches a customer</li>
          </ul>
        </div>
        <p className="text-xs text-navy-300">Your drawings and data are private to your organisation.</p>
      </div>
      <div className="flex items-center justify-center px-4 py-10 sm:px-8">
        <div className="w-full max-w-md">
          <div className="mb-8 flex items-center gap-2 lg:hidden">
            <span className="grid h-8 w-8 place-items-center rounded bg-navy-800 font-bold text-white">S</span>
            <span className="text-lg font-semibold text-navy-900">SpecRuby</span>
          </div>
          <h1 className="text-2xl font-semibold text-navy-900">{title}</h1>
          <p className="mt-1 mb-6 text-sm text-slate-500">{subtitle}</p>
          {children}
        </div>
      </div>
    </div>
  );
}

function FormError({ error }: { error: string | null }) {
  return error ? (
    <div role="alert" className="rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-800">
      {error}
    </div>
  ) : null;
}

export function LoginPage() {
  const { user, login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const from = (location.state as { from?: string } | null)?.from ?? "/";

  if (user) return <Navigate to={user.role === "platform_admin" ? "/platform" : from} replace />;

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    if (!EMAIL_RE.test(email)) return setError("Enter a valid email address");
    if (!password) return setError("Enter your password");
    setPending(true);
    try {
      const u = await login(email.trim(), password);
      navigate(u.role === "platform_admin" ? "/platform" : from, { replace: true });
    } catch (e) {
      setError(message(e));
    } finally {
      setPending(false);
    }
  }

  return (
    <AuthLayout title="Sign in" subtitle="Welcome back. Sign in to your SpecRuby workspace.">
      <form onSubmit={submit} className="space-y-4" noValidate>
        <FormError error={error} />
        <Field label="Email" required>
          <Input type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} />
        </Field>
        <Field label="Password" required>
          <Input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
        </Field>
        <div className="flex items-center justify-between text-sm">
          <Link to="/forgot-password" className="text-navy-700 hover:underline">Forgot password?</Link>
          <Link to="/register" className="text-navy-700 hover:underline">Create a workspace</Link>
        </div>
        <Button type="submit" className="w-full" loading={pending}>Sign in</Button>
      </form>

      {SHOW_DEMO_ACCOUNTS && (
        <div className="mt-8">
          <p className="mb-2 text-xs font-semibold tracking-wide text-slate-500 uppercase">
            Demo accounts · password <code className="rounded bg-slate-100 px-1 normal-case">demo123</code>
          </p>
          <div className="grid gap-2 sm:grid-cols-2">
            {DEMO_ACCOUNTS.map((u) => (
              <button
                key={u.email}
                type="button"
                onClick={() => {
                  setEmail(u.email);
                  setPassword("demo123");
                  setError(null);
                }}
                className={cn(
                  "rounded-md border px-3 py-2 text-left text-xs hover:border-navy-300 hover:bg-navy-50",
                  email === u.email ? "border-navy-400 bg-navy-50" : "border-slate-200 bg-white",
                )}
              >
                <span className="block font-medium text-slate-900">{ROLE_LABELS[u.role]}</span>
                <span className="block truncate text-slate-500">{u.name}</span>
              </button>
            ))}
          </div>
          <p className="mt-2 text-xs text-slate-500">Available after running <code>python -m app.cli seed-demo</code> on the server.</p>
        </div>
      )}
    </AuthLayout>
  );
}

export function RegisterPage() {
  const { user, register } = useAuth();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const [form, setForm] = useState({ company: "", city: "", fullName: "", email: "", password: "", confirm: "", referral: params.get("ref") ?? "" });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [pending, setPending] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);

  if (user) return <Navigate to="/" replace />;
  const set = (key: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) => setForm({ ...form, [key]: e.target.value });

  async function submit(event: FormEvent) {
    event.preventDefault();
    const next: Record<string, string> = {};
    if (form.company.trim().length < 2) next.company = "Enter your company name";
    if (!form.city.trim()) next.city = "Enter the city of your plant";
    if (form.fullName.trim().length < 2) next.full_name = "Enter your full name";
    if (!EMAIL_RE.test(form.email)) next.email = "Enter a valid email address";
    if (form.password.length < 8) next.password = "Use at least 8 characters";
    if (form.confirm !== form.password) next.confirm = "Passwords do not match";
    setErrors(next);
    if (Object.keys(next).length) return;
    setPending(true);
    setSubmitError(null);
    try {
      await register({ company: form.company.trim(), city: form.city.trim(), full_name: form.fullName.trim(), email: form.email.trim(), password: form.password, referral_code: form.referral.trim() || undefined });
      navigate("/", { replace: true });
    } catch (e) {
      const fields = fieldErrors(e);
      if (Object.keys(fields).length) setErrors(fields);
      else setSubmitError(message(e));
    } finally {
      setPending(false);
    }
  }

  return (
    <AuthLayout title="Create your workspace" subtitle="Set up SpecRuby for your manufacturing company. You start on the Starter plan.">
      <form onSubmit={submit} className="space-y-4" noValidate>
        <FormError error={submitError} />
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Company name" required error={errors.company}><Input value={form.company} onChange={set("company")} autoComplete="organization" /></Field>
          <Field label="City" required error={errors.city}><Input value={form.city} onChange={set("city")} autoComplete="address-level2" /></Field>
        </div>
        <Field label="Your full name" required error={errors.full_name}><Input value={form.fullName} onChange={set("fullName")} autoComplete="name" /></Field>
        <Field label="Work email" required error={errors.email}><Input type="email" value={form.email} onChange={set("email")} autoComplete="email" /></Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Password" required error={errors.password} hint="At least 8 characters"><Input type="password" value={form.password} onChange={set("password")} autoComplete="new-password" /></Field>
          <Field label="Confirm password" required error={errors.confirm}><Input type="password" value={form.confirm} onChange={set("confirm")} autoComplete="new-password" /></Field>
        </div>
        <Field label="Referral code" hint="Optional" error={errors.referral_code}><Input value={form.referral} onChange={set("referral")} /></Field>
        <Button type="submit" className="w-full" loading={pending}>Create workspace</Button>
        <p className="text-center text-sm text-slate-500">
          Already have an account? <Link to="/login" className="text-navy-700 hover:underline">Sign in</Link>
        </p>
      </form>
    </AuthLayout>
  );
}

export function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!EMAIL_RE.test(email)) return setError("Enter a valid email address");
    setError(null);
    setPending(true);
    try {
      setDone((await authApi.forgotPassword(email.trim())).message);
    } catch (e) {
      setError(message(e));
    } finally {
      setPending(false);
    }
  }

  return (
    <AuthLayout title="Reset your password" subtitle="We'll send a one-time reset link to your email.">
      {done ? (
        <Alert tone="info" title="Check your email">
          {done} The link is valid for 30 minutes. (Email delivery isn't configured yet; in development the link is written to the API server log.)
        </Alert>
      ) : (
        <form onSubmit={submit} className="space-y-4" noValidate>
          <Field label="Email" required error={error ?? undefined}><Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" /></Field>
          <Button type="submit" className="w-full" loading={pending}>Send reset link</Button>
        </form>
      )}
      <p className="mt-6 text-center text-sm"><Link to="/login" className="text-navy-700 hover:underline">Back to sign in</Link></p>
    </AuthLayout>
  );
}

export function ResetPasswordPage() {
  const [params] = useSearchParams();
  const token = params.get("token") ?? "";
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const [done, setDone] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (password.length < 8) return setError("Use at least 8 characters");
    if (password !== confirm) return setError("Passwords do not match");
    setError(null);
    setPending(true);
    try {
      await authApi.resetPassword(token, password);
      setDone(true);
    } catch (e) {
      setError(fieldErrors(e).password ?? message(e));
    } finally {
      setPending(false);
    }
  }

  return (
    <AuthLayout title="Choose a new password" subtitle="Resetting your password signs you out everywhere.">
      {!token ? (
        <Alert tone="warning" title="Reset link missing">Open the link from your reset email, or request a new one.</Alert>
      ) : done ? (
        <Alert tone="success" title="Password changed">You can now sign in with your new password.</Alert>
      ) : (
        <form onSubmit={submit} className="space-y-4" noValidate>
          <FormError error={error} />
          <Field label="New password" required hint="At least 8 characters"><Input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="new-password" /></Field>
          <Field label="Confirm new password" required><Input type="password" value={confirm} onChange={(e) => setConfirm(e.target.value)} autoComplete="new-password" /></Field>
          <Button type="submit" className="w-full" loading={pending}>Set new password</Button>
        </form>
      )}
      <p className="mt-6 text-center text-sm"><Link to="/login" className="text-navy-700 hover:underline">Go to sign in</Link></p>
    </AuthLayout>
  );
}

export function AcceptInvitePage() {
  const [params] = useSearchParams();
  const token = params.get("token") ?? "";
  const { reload } = useAuth();
  const navigate = useNavigate();
  const preview = useQuery({ queryKey: ["invitation", token], queryFn: () => authApi.previewInvitation(token), enabled: Boolean(token), retry: false });
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (password.length < 8) return setError("Use at least 8 characters");
    setError(null);
    setPending(true);
    try {
      await authApi.acceptInvitation(token, password, preview.data?.existing_user ? undefined : fullName.trim() || undefined);
      await reload();
      navigate("/", { replace: true });
    } catch (e) {
      setError(message(e));
    } finally {
      setPending(false);
    }
  }

  return (
    <AuthLayout title="Join your team" subtitle="Accept your invitation to SpecRuby.">
      {!token ? (
        <Alert tone="warning" title="Invitation link missing">Open the link your administrator shared with you.</Alert>
      ) : preview.isPending ? (
        <Spinner />
      ) : preview.error ? (
        <Alert tone="warning" title="Invitation not valid">{message(preview.error)} Ask your administrator for a new invitation.</Alert>
      ) : (
        <form onSubmit={submit} className="space-y-4" noValidate>
          <p className="text-sm text-slate-600">
            <span className="font-medium text-slate-900">{preview.data.organization_name}</span> invited <span className="font-medium">{preview.data.email}</span> as{" "}
            <span className="font-medium">{ROLE_LABELS[preview.data.role]}</span>.
          </p>
          <FormError error={error} />
          {!preview.data.existing_user && (
            <Field label="Your full name"><Input value={fullName || preview.data.full_name} onChange={(e) => setFullName(e.target.value)} autoComplete="name" /></Field>
          )}
          <Field label={preview.data.existing_user ? "Your existing SpecRuby password" : "Choose a password"} required hint={preview.data.existing_user ? undefined : "At least 8 characters"}>
            <Input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete={preview.data.existing_user ? "current-password" : "new-password"} />
          </Field>
          <Button type="submit" className="w-full" loading={pending}>Accept and continue</Button>
        </form>
      )}
    </AuthLayout>
  );
}
