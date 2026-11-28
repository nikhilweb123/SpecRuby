import { QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

import { AppRoutes, createQueryClient } from "../app/App";
import { AuthProvider } from "../app/auth";
import { ToastProvider } from "../components/ui/Toast";
import { resetDemoDb } from "../demo/store";
import { setAccessToken } from "../lib/api";

/** Fresh browser demo store and no in-memory token. */
export function resetDemo() {
  localStorage.clear();
  resetDemoDb();
  setAccessToken(null);
}

export function renderApp(path = "/") {
  const client = createQueryClient();
  client.setDefaultOptions({ queries: { retry: false } });
  return render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <AuthProvider>
          <MemoryRouter initialEntries={[path]}>
            <AppRoutes />
          </MemoryRouter>
        </AuthProvider>
      </ToastProvider>
    </QueryClientProvider>,
  );
}
