import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Link, Route, Routes } from "react-router-dom";

import { SystemStatusPage } from "../features/system/SystemStatusPage";

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } },
});

function NotFound() {
  return (
    <section className="mx-auto max-w-2xl text-center">
      <h1 className="text-xl font-semibold text-navy-900">Page not found</h1>
      <Link to="/" className="mt-2 inline-block text-sm text-navy-600 underline">
        Back to system status
      </Link>
    </section>
  );
}

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <div className="min-h-screen">
          <header className="border-b border-navy-800 bg-navy-700 text-white">
            <div className="mx-auto flex h-14 max-w-6xl items-center px-4">
              <Link to="/" className="text-lg font-semibold tracking-tight">
                SpecRuby
              </Link>
              <span className="ml-3 text-xs text-navy-200">Manufacturing RFQ automation</span>
            </div>
          </header>
          <main className="px-4 py-8">
            <Routes>
              <Route path="/" element={<SystemStatusPage />} />
              <Route path="*" element={<NotFound />} />
            </Routes>
          </main>
        </div>
      </BrowserRouter>
    </QueryClientProvider>
  );
}
