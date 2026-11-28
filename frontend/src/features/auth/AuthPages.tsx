import { type FormEvent, type ReactNode, useState } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";

import { ROLE_LABELS, useAuth } from "../../app/auth";
import { Button } from "../../components/ui/Button";
import { Field, Input } from "../../components/ui/Form";
import { Alert } from "../../components/ui/States";
import { DEMO_PASSWORD } from "../../demo/seed";
import { getDb } from "../../demo/store";
import { cn } from "../../lib/format";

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
        <p className="text-xs text-navy-300">Demo build · all data is fictional</p>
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

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export function LoginPage() {
  const { user, login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const from = (location.state as { from?: string } | null)?.from ?? "/";
  const demoUsers = getDb().users.filter((u) => u.status === "active" && u.password === DEMO_PASSWORD);

  if (user) return <Navigate to={user.role === "platform_admin" ? "/platform" : from} replace />;

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    if (!EMAIL_RE.test(email)) return setError("Enter a valid email address");
    if (!password) return setError("Enter your password");
    setPending(true);
    try {
      const u = await login(email, password);
      navigate(u.role === "platform_admin" ? "/platform" : from, { replace: true });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Sign-in failed");
    } finally {
      setPending(false);
    }
  }

  return (
    <AuthLayout title="Sign in" subtitle="Welcome back. Sign in to your SpecRuby workspace.">
      <form onSubmit={submit} className="space-y-4" noValidate>
        {error && (
          <div role="alert" className="rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-800">
            {error}
          </div>
        )}
        <Field label="Email" required>
          <Input type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} />
        </Field>
        <Field label="Password" required>
          <Input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
        </Field>
        <div className="flex items-center justify-between text-sm">
          <Link to="/forgot-password" className="text-navy-700 hover:underline">
            Forgot password?
          </Link>
          <Link to="/register" className="text-navy-700 hover:underline">
            Create a workspace
          </Link>
        </div>
        <Button type="submit" className="w-full" loading={pending}>
          Sign in
        </Button>
      </form>

      {demoUsers.length > 0 && (
        <div className="mt-8">
          <p className="mb-2 text-xs font-semibold tracking-wide text-slate-500 uppercase">
            Demo accounts · password <code className="rounded bg-slate-100 px-1 normal-case">{DEMO_PASSWORD}</code>
          </p>
          <div className="grid gap-2 sm:grid-cols-2">
            {demoUsers.map((u) => (
              <button
                key={u.id}
                type="button"
                onClick={() => {
                  setEmail(u.email);
                  setPassword(DEMO_PASSWORD);
                  setError(null);
                }}
                className={cn(
                  "rounded-md border px-3 py-2 text-left text-xs hover:border-navy-300 hover:bg-navy-50",
                  email === u.email ? "border-navy-400 bg-navy-50" : "border-slate-200 bg-white",
                )}
              >
                <span className="block font-medium text-slate-900">{ROLE_LABELS[u.role]}</span>
                <span className="block truncate text-slate-500">{u.full_name}</span>
              </button>
            ))}
          </div>
        </div>
      )}
    </AuthLayout>
  );
}

export function RegisterPage() {
  const { user, register } = useAuth();
  const navigate = useNavigate();
  const [form, setForm] = useState({ company: "", city: "", fullName: "", email: "", password: "", confirm: "" });
  const [errors, setErrors] = useState<Partial<Record<keyof typeof form, string>>>({});
  const [pending, setPending] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);

  if (user) return <Navigate to="/" replace />;
  const set = (key: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) => setForm({ ...form, [key]: e.target.value });

  async function submit(event: FormEvent) {
    event.preventDefault();
    const next: typeof errors = {};
    if (form.company.trim().length < 2) next.company = "Enter your company name";
    if (!form.city.trim()) next.city = "Enter the city of your plant";
    if (form.fullName.trim().length < 2) next.fullName = "Enter your full name";
    if (!EMAIL_RE.test(form.email)) next.email = "Enter a valid email address";
    if (form.password.length < 8) next.password = "Use at least 8 characters";
    if (form.confirm !== form.password) next.confirm = "Passwords do not match";
    setErrors(next);
    if (Object.keys(next).length) return;
    setPending(true);
    setSubmitError(null);
    try {
      await register(form);
      navigate("/", { replace: true });
    } catch (e) {
      setSubmitError(e instanceof Error ? e.message : "Registration failed");
    } finally {
      setPending(false);
    }
  }

  return (
    <AuthLayout title="Create your workspace" subtitle="Set up SpecRuby for your manufacturing company.">
      <div className="mb-4">
        <Alert tone="warning" title="Demo mode">
          This creates a new, empty workspace in this browser and replaces the demo company. You can restore the demo
          data at any time with “Reset demo data”.
        </Alert>
      </div>
      <form onSubmit={submit} className="space-y-4" noValidate>
        {submitError && <div role="alert" className="rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-800">{submitError}</div>}
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Company name" required error={errors.company}>
            <Input value={form.company} onChange={set("company")} autoComplete="organization" />
          </Field>
          <Field label="City" required error={errors.city}>
            <Input value={form.city} onChange={set("city")} autoComplete="address-level2" />
          </Field>
        </div>
        <Field label="Your full name" required error={errors.fullName}>
          <Input value={form.fullName} onChange={set("fullName")} autoComplete="name" />
        </Field>
        <Field label="Work email" required error={errors.email}>
          <Input type="email" value={form.email} onChange={set("email")} autoComplete="email" />
        </Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Password" required error={errors.password} hint="At least 8 characters">
            <Input type="password" value={form.password} onChange={set("password")} autoComplete="new-password" />
          </Field>
          <Field label="Confirm password" required error={errors.confirm}>
            <Input type="password" value={form.confirm} onChange={set("confirm")} autoComplete="new-password" />
          </Field>
        </div>
        <Button type="submit" className="w-full" loading={pending}>
          Create workspace
        </Button>
        <p className="text-center text-sm text-slate-500">
          Already have an account?{" "}
          <Link to="/login" className="text-navy-700 hover:underline">
            Sign in
          </Link>
        </p>
      </form>
    </AuthLayout>
  );
}

export function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitted, setSubmitted] = useState(false);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!EMAIL_RE.test(email)) return setError("Enter a valid email address");
    setError(null);
    setSubmitted(true);
  }

  return (
    <AuthLayout title="Reset your password" subtitle="We'll send a one-time reset link to your email.">
      {submitted ? (
        <Alert tone="info" title="Demo mode: no email was sent">
          Password-reset emails are sent once real authentication is connected (Phase 4). In the demo, sign in with one
          of the demo accounts listed on the sign-in page.
        </Alert>
      ) : (
        <form onSubmit={submit} className="space-y-4" noValidate>
          <Field label="Email" required error={error ?? undefined}>
            <Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" />
          </Field>
          <Button type="submit" className="w-full">
            Send reset link
          </Button>
        </form>
      )}
      <p className="mt-6 text-center text-sm">
        <Link to="/login" className="text-navy-700 hover:underline">
          Back to sign in
        </Link>
      </p>
    </AuthLayout>
  );
}
