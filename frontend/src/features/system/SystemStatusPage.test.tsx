import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { SystemStatusPage } from "./SystemStatusPage";

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <SystemStatusPage />
    </QueryClientProvider>,
  );
}

function mockFetch(status: number, body: unknown) {
  vi.spyOn(globalThis, "fetch").mockResolvedValue(
    new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }),
  );
}

describe("SystemStatusPage", () => {
  it("shows all services operational", async () => {
    mockFetch(200, {
      status: "ready",
      checks: { database: { ok: true, detail: "migration 0001" }, redis: { ok: true, detail: "ping ok" } },
    });
    renderPage();
    expect(await screen.findByText("All services operational")).toBeInTheDocument();
    expect(screen.getByText("migration 0001")).toBeInTheDocument();
    expect(fetch).toHaveBeenCalledWith("/api/v1/health/ready", expect.anything());
  });

  it("shows failing services from a 503 response", async () => {
    mockFetch(503, {
      status: "not_ready",
      checks: { database: { ok: false, detail: "OperationalError" }, redis: { ok: true, detail: "ping ok" } },
    });
    renderPage();
    expect(await screen.findByText("Some services are unavailable")).toBeInTheDocument();
    expect(screen.getByLabelText("failing")).toBeInTheDocument();
  });

  it("shows an error when the server is unreachable", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("Failed to fetch"));
    renderPage();
    expect(await screen.findByRole("alert")).toHaveTextContent("Cannot reach the SpecRuby server");
  });
});
