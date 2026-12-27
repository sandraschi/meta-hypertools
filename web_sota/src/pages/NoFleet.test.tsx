import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AssessReportsPage } from "./AssessReports";
import { ConfigAuditPage } from "./ConfigAudit";
import { FleetDashboard } from "./FleetDashboard";
import { SessionDocsPage } from "./SessionDocs";
import { ToolchainsPage } from "./Toolchains";

// What the server answers on a PC without the author's repositories.
const answers: Record<string, unknown> = {
  "/api/v1/fleet/runtime": { success: false, message: "Fleet manifest not found", data: null },
  "/api/v1/tools/execute": {
    success: true,
    data: { success: false, message: "Repos root not found" },
  },
  "/api/v1/toolchains/list": { success: true, data: { toolchains: {} } },
  "/api/v1/toolchains/available_servers": { success: true, data: { servers: ["demo-server"] } },
};

describe("pages on a PC without repositories", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        const path = new URL(url, "http://localhost").pathname;
        const body = answers[path];
        return new Response(JSON.stringify(body ?? { detail: "Not Found" }), {
          status: body ? 200 : 404,
        });
      }),
    );
  });

  it("Fleet Status shows the reason", async () => {
    render(<FleetDashboard />);
    expect(await screen.findByText("Fleet manifest not found")).toBeInTheDocument();
  });

  it("Config Audit shows the reason", async () => {
    render(<ConfigAuditPage />);
    expect(await screen.findByText(/Repos root not found/)).toBeInTheDocument();
  });

  it("Toolchains uses routes the server has", async () => {
    render(<ToolchainsPage />);
    expect(await screen.findByText("New Preset")).toBeInTheDocument();
    expect(screen.queryByText(/Not Found|Failed/)).not.toBeInTheDocument();
  });

  it("Assess Reports opens without reports", async () => {
    render(<AssessReportsPage />);
    expect(await screen.findByText("Assess Reports")).toBeInTheDocument();
  });

  it("Session Docs shows the server's reason without a status number", async () => {
    const detail = "No session docs folder found.";
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(JSON.stringify({ detail }), { status: 404 })),
    );
    render(<SessionDocsPage />);
    expect(await screen.findByText(detail)).toBeInTheDocument();
  });
});
