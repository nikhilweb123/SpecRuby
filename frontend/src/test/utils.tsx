import { QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

import { AppRoutes, createQueryClient } from "../app/App";
import { AuthProvider } from "../app/auth";
import { ToastProvider } from "../components/ui/Toast";
import { authenticate } from "../demo/service";
import { resetDemoDb } from "../demo/store";

/** Fresh demo database and no session. */
export function resetDemo() {
  localStorage.clear();
  resetDemoDb();
}

/** Sign a demo user in by email (password demo123) without going through the form. */
export async function signInAs(email: string) {
  const user = await authenticate(email, "demo123");
  localStorage.setItem("specruby.demo.session", user.id);
  return user;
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
