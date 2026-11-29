import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Link, Navigate, Route, Routes } from "react-router-dom";

import { EmptyState } from "../components/ui/States";
import { ToastProvider } from "../components/ui/Toast";
import { AdminPages } from "../features/admin";
import { AssemblyDetailPage, AssemblyListPage } from "../features/assemblies/AssemblyPages";
import { AcceptInvitePage, ForgotPasswordPage, LoginPage, RegisterPage, ResetPasswordPage } from "../features/auth/AuthPages";
import { BenchmarksPage } from "../features/benchmarks/BenchmarkPages";
import { DashboardPage } from "../features/dashboard/DashboardPage";
import { MachinesPage, MaterialsPage, ProcessesToolsPage } from "../features/masters/MasterPages";
import { QuotationDetailPage, QuotationListPage } from "../features/quotations/QuotationPages";
import { TemplatesPage } from "../features/quotations/TemplatesPage";
import { ReportsPage } from "../features/reports/ReportsPage";
import { RfqDetailPage } from "../features/rfqs/RfqDetailPage";
import { RfqListPage } from "../features/rfqs/RfqListPage";
import { SystemStatusPage } from "../features/system/SystemStatusPage";
import { AppShell, RequirePermission } from "./AppShell";
import { AuthProvider, useAuth } from "./auth";

export function createQueryClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } } });
}

const queryClient = createQueryClient();

function Home() {
  const { user } = useAuth();
  return user?.role === "platform_admin" ? <Navigate to="/platform" replace /> : <DashboardPage />;
}

function NotFound() {
  return <EmptyState title="Page not found" description="The page you asked for doesn't exist." action={<Link to="/" className="text-sm font-medium text-navy-700 hover:underline">Go to dashboard</Link>} />;
}

function Forbidden() {
  return <EmptyState title="You don't have access to this page" description="Ask your organisation owner or admin for the right role." action={<Link to="/" className="text-sm font-medium text-navy-700 hover:underline">Go to dashboard</Link>} />;
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/register" element={<RegisterPage />} />
      <Route path="/forgot-password" element={<ForgotPasswordPage />} />
      <Route path="/reset-password" element={<ResetPasswordPage />} />
      <Route path="/accept-invite" element={<AcceptInvitePage />} />
      <Route element={<AppShell />}>
        <Route index element={<Home />} />
        <Route path="rfqs" element={<RfqListPage />} />
        <Route path="rfqs/:id" element={<RfqDetailPage />} />
        <Route path="quotations" element={<QuotationListPage />} />
        <Route path="quotations/:id" element={<QuotationDetailPage />} />
        <Route path="quotation-templates" element={<TemplatesPage />} />
        <Route path="assemblies" element={<AssemblyListPage />} />
        <Route path="assemblies/:id" element={<AssemblyDetailPage />} />
        <Route path="benchmarks" element={<BenchmarksPage />} />
        <Route path="reports" element={<ReportsPage />} />
        <Route path="machines" element={<MachinesPage />} />
        <Route path="materials" element={<MaterialsPage />} />
        <Route path="processes" element={<ProcessesToolsPage />} />
        <Route path="admin/users" element={<RequirePermission permission="users:manage"><AdminPages.Users /></RequirePermission>} />
        <Route path="admin/organization" element={<RequirePermission permission="org:manage"><AdminPages.Organization /></RequirePermission>} />
        <Route path="admin/audit" element={<RequirePermission permission="audit:view"><AdminPages.Audit /></RequirePermission>} />
        <Route path="platform" element={<RequirePermission permission="platform:admin"><AdminPages.Platform /></RequirePermission>} />
        <Route path="system" element={<SystemStatusPage />} />
        <Route path="forbidden" element={<Forbidden />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <AuthProvider>
          <BrowserRouter>
            <AppRoutes />
          </BrowserRouter>
        </AuthProvider>
      </ToastProvider>
    </QueryClientProvider>
  );
}
