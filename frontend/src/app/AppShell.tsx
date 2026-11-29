import { useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  Building2,
  Cog,
  FileText,
  History,
  Layers,
  LayoutDashboard,
  LogOut,
  Menu,
  Receipt,
  ShieldCheck,
  Users,
  Wrench,
  X,
} from "lucide-react";
import { type ComponentType, useEffect, useState } from "react";
import { Navigate, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";

import { ConfirmDialog } from "../components/ui/Modal";
import { Spinner } from "../components/ui/States";
import { useToast } from "../components/ui/Toast";
import { resetDemo } from "../demo/service";
import { authApi } from "../lib/backend";
import { cn } from "../lib/format";
import { type Permission, ROLE_LABELS, useAuth } from "./auth";

interface NavItem {
  to: string;
  label: string;
  icon: ComponentType<{ className?: string }>;
  permission?: Permission;
  orgOnly?: boolean;
}

const NAV: { section?: string; items: NavItem[] }[] = [
  {
    items: [
      { to: "/", label: "Dashboard", icon: LayoutDashboard, orgOnly: true },
      { to: "/rfqs", label: "RFQs", icon: FileText, orgOnly: true },
      { to: "/quotations", label: "Quotations", icon: Receipt, orgOnly: true },
    ],
  },
  {
    section: "Masters",
    items: [
      { to: "/machines", label: "Machines", icon: Cog, orgOnly: true },
      { to: "/materials", label: "Materials & rates", icon: Layers, orgOnly: true },
      { to: "/processes", label: "Processes & tooling", icon: Wrench, orgOnly: true },
    ],
  },
  {
    section: "Administration",
    items: [
      { to: "/admin/users", label: "Users & roles", icon: Users, permission: "users:manage", orgOnly: true },
      { to: "/admin/organization", label: "Organisation & plan", icon: Building2, permission: "org:manage", orgOnly: true },
      { to: "/admin/audit", label: "Audit log", icon: History, permission: "audit:view" },
      { to: "/platform", label: "Platform admin", icon: ShieldCheck, permission: "platform:admin" },
      { to: "/system", label: "System status", icon: Activity },
    ],
  },
];

function Navigation({ onNavigate }: { onNavigate?: () => void }) {
  const { user, can } = useAuth();
  const isPlatform = user?.role === "platform_admin";
  return (
    <nav aria-label="Main" className="flex-1 space-y-6 overflow-y-auto px-3 py-4">
      {NAV.map((group, index) => {
        const items = group.items.filter((i) => (!i.permission || can(i.permission)) && !(i.orgOnly && isPlatform));
        if (items.length === 0) return null;
        return (
          <div key={group.section ?? index}>
            {group.section && (
              <p className="mb-1 px-3 text-[11px] font-semibold tracking-wider text-navy-300 uppercase">{group.section}</p>
            )}
            <ul className="space-y-0.5">
              {items.map((item) => (
                <li key={item.to}>
                  <NavLink
                    to={item.to}
                    end={item.to === "/"}
                    onClick={onNavigate}
                    className={({ isActive }) =>
                      cn(
                        "relative flex items-center gap-3 rounded-md px-3 py-2 text-sm font-medium transition-colors",
                        isActive
                          ? "bg-navy-700 text-white before:absolute before:inset-y-1.5 before:-left-3 before:w-1 before:rounded-r before:bg-sky-300"
                          : "text-navy-200 hover:bg-navy-800 hover:text-white",
                      )
                    }
                  >
                    <item.icon className="h-4 w-4 shrink-0" />
                    {item.label}
                  </NavLink>
                </li>
              ))}
            </ul>
          </div>
        );
      })}
    </nav>
  );
}

function Brand() {
  return (
    <div className="flex h-14 items-center gap-2 border-b border-navy-800 px-5">
      <span className="grid h-7 w-7 place-items-center rounded bg-white text-sm font-bold text-navy-800">S</span>
      <span className="text-base font-semibold tracking-tight text-white">SpecRuby</span>
    </div>
  );
}

export function AppShell() {
  const { user, logout, status, organization, memberships, reload } = useAuth();
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [confirmReset, setConfirmReset] = useState(false);
  const location = useLocation();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const toast = useToast();

  useEffect(() => setDrawerOpen(false), [location.pathname]);
  useEffect(() => {
    if (!drawerOpen) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setDrawerOpen(false);
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [drawerOpen]);

  if (status === "loading") return <Spinner label="Restoring your session…" />;
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname }} />;

  async function doReset() {
    await resetDemo();
    setConfirmReset(false);
    await queryClient.invalidateQueries();
    toast("Browser demo modules restored. Accounts, customers, RFQs and documents are unchanged.");
  }

  async function switchOrganization(orgId: string) {
    await authApi.switchOrganization(orgId);
    queryClient.clear();
    await reload();
    navigate("/");
  }

  return (
    <div className="min-h-screen bg-slate-50">
      {/* Desktop sidebar */}
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-60 flex-col bg-navy-900 lg:flex print:hidden">
        <Brand />
        <Navigation />
      </aside>

      {/* Mobile / tablet drawer */}
      {drawerOpen && (
        <div className="fixed inset-0 z-40 lg:hidden" role="dialog" aria-modal="true" aria-label="Navigation">
          <div className="absolute inset-0 bg-slate-900/50" onClick={() => setDrawerOpen(false)} aria-hidden />
          <aside className="relative flex h-full w-64 flex-col bg-navy-900 shadow-xl">
            <button
              type="button"
              onClick={() => setDrawerOpen(false)}
              className="absolute top-3.5 right-3 rounded p-1 text-navy-200 hover:bg-navy-800 hover:text-white"
              aria-label="Close navigation"
            >
              <X className="h-5 w-5" />
            </button>
            <Brand />
            <Navigation onNavigate={() => setDrawerOpen(false)} />
          </aside>
        </div>
      )}

      <div className="lg:pl-60 print:pl-0">
        <div className="border-b border-amber-200 bg-amber-50 px-4 py-1.5 text-xs text-amber-900 print:hidden">
          <span className="font-semibold">Partly demo.</span> Accounts, customers, RFQs, documents, drawing analysis, masters, costing, process and quality plans,
          feasibility and VA/VE are live. Quotations are a demo module stored in this browser.{" "}
          <button type="button" onClick={() => setConfirmReset(true)} className="font-medium underline">
            Reset demo modules
          </button>
        </div>
        <header className="sticky top-0 z-20 flex h-14 print:hidden items-center gap-3 border-b border-slate-200 bg-white/95 px-4 backdrop-blur sm:px-6">
          <button
            type="button"
            onClick={() => setDrawerOpen(true)}
            className="-ml-1 rounded p-1.5 text-slate-600 hover:bg-slate-100 lg:hidden"
            aria-label="Open navigation"
          >
            <Menu className="h-5 w-5" />
          </button>
          <span className="font-semibold text-navy-900 lg:hidden">SpecRuby</span>
          {organization && (
            <div className="hidden min-w-0 md:block">
              {memberships.length > 1 ? (
                <select
                  aria-label="Switch organisation"
                  value={organization.id}
                  onChange={(e) => void switchOrganization(e.target.value)}
                  className="rounded-md border-0 bg-slate-50 py-1 pr-8 pl-2 text-sm font-medium text-slate-800 ring-1 ring-slate-200"
                >
                  {memberships.map((m) => (
                    <option key={m.organization_id} value={m.organization_id}>
                      {m.organization_name}
                    </option>
                  ))}
                </select>
              ) : (
                <p className="truncate text-sm font-medium text-slate-700">{organization.name}</p>
              )}
            </div>
          )}
          <div className="ml-auto flex items-center gap-3">
            <div className="hidden text-right sm:block">
              <p className="text-sm leading-tight font-medium text-slate-900">{user.full_name}</p>
              <p className="text-xs leading-tight text-slate-500">{ROLE_LABELS[user.role]}</p>
            </div>
            <span className="grid h-8 w-8 place-items-center rounded-full bg-navy-100 text-xs font-semibold text-navy-800" aria-hidden>
              {user.full_name.split(" ").map((p) => p[0]).slice(0, 2).join("")}
            </span>
            <button
              type="button"
              onClick={() => void logout()}
              className="inline-flex items-center gap-1.5 rounded-md px-2 py-1.5 text-sm text-slate-600 hover:bg-slate-100 hover:text-slate-900"
            >
              <LogOut className="h-4 w-4" />
              <span className="hidden sm:inline">Sign out</span>
            </button>
          </div>
        </header>
        <main className="mx-auto max-w-7xl px-4 py-6 sm:px-6 lg:py-8 print:p-0">
          <Outlet />
        </main>
      </div>

      <ConfirmDialog
        open={confirmReset}
        onClose={() => setConfirmReset(false)}
        onConfirm={() => void doReset()}
        title="Reset demo modules?"
        message="Drawing analysis, plans, feasibility reports, estimates, quotations, machines and materials stored in this browser are restored to the demo data. Live accounts, customers, RFQs and documents are not affected."
        confirmLabel="Reset demo modules"
        danger
      />
    </div>
  );
}

/** Route guard for permission-restricted pages. */
export function RequirePermission({ permission, children }: { permission: Permission; children: React.ReactNode }) {
  const { can } = useAuth();
  if (!can(permission)) return <Navigate to="/forbidden" replace />;
  return <>{children}</>;
}
