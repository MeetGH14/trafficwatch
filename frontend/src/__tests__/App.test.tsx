// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "../App";
import type { Report } from "../services/api";

const api = vi.hoisted(() => ({
  fetchSession: vi.fn(), fetchNearbyReports: vi.fn(), fetchAdvisories: vi.fn(), createReport: vi.fn(), uploadReportImage: vi.fn(), verifyReport: vi.fn(), flagReport: vi.fn(), fetchContributions: vi.fn(), verifyAdmin: vi.fn(), fetchAdminStats: vi.fn(), fetchAdminReports: vi.fn(), fetchAdminFlags: vi.fn(), fetchAdminAdvisories: vi.fn(), fetchAdminUsers: vi.fn(), fetchModerationHistory: vi.fn(),
}));
vi.mock("../services/api", () => api);
vi.mock("../components/TrafficMap", () => ({ default: ({ reports, selectingLocation, onPickLocation }: { reports: Report[]; selectingLocation: boolean; onPickLocation: (lat: number, lon: number) => void }) => <div data-testid="map"><span>{reports.length} map reports</span>{selectingLocation && <button onClick={() => onPickLocation(19.12345, 72.98765)}>Choose map point</button>}</div> }));

const report: Report = { id: "11111111-1111-4111-8111-111111111111", category: "congestion", description: "Traffic building beside the station", latitude: 19.0178, longitude: 72.8478, status: "pending", source: "community", confirms: 0, disputes: 0, flags_count: 0, created_at: new Date().toISOString(), expires_at: new Date(Date.now() + 3600000).toISOString(), media: [] };

beforeEach(() => {
  vi.clearAllMocks();
  window.history.pushState({}, "", "/");
  api.fetchSession.mockResolvedValue({ id: "visitor", anonymous: true, expires_at: "later" });
  api.fetchNearbyReports.mockResolvedValue([]);
  api.fetchAdvisories.mockResolvedValue([]);
  api.createReport.mockResolvedValue(report);
  api.uploadReportImage.mockResolvedValue({ id: "image", url: "/image" });
  api.fetchContributions.mockResolvedValue({ reports: [report], verifications: [{ report_id: report.id, vote: "confirm", created_at: new Date().toISOString() }], stats: { reports: 1, verifications: 1 } });
  api.verifyAdmin.mockResolvedValue({ authenticated: true });
  api.fetchAdminStats.mockResolvedValue({ total_reports: 1, pending: 1, verified: 0, disputed: 0, rejected: 0, expired: 0, flagged: 0, categories: { congestion: 1 }, anonymous_contributors: 1, active_advisories: 0 });
  api.fetchAdminReports.mockResolvedValue({ items: [{ ...report, user_id: "visitor" }] });
  api.fetchAdminFlags.mockResolvedValue({ items: [] });
  api.fetchAdminAdvisories.mockResolvedValue({ items: [] });
  api.fetchAdminUsers.mockResolvedValue({ items: [] });
  api.fetchModerationHistory.mockResolvedValue({ items: [] });
});
afterEach(() => cleanup());

describe("TrafficWatch interface", () => {
  it("renders the map and nearby empty state without inventing reports", async () => {
    render(<App/>);
    await screen.findByText("Nothing reported nearby");
    expect(screen.getByTestId("map").textContent).toContain("0 map reports");
    expect(api.fetchNearbyReports).toHaveBeenCalled();
  });

  it("validates and submits a community report from the report dialog", async () => {
    const user = userEvent.setup();
    render(<App/>);
    await screen.findByText("Nearby activity");
    await user.click(screen.getByRole("link", { name: /Report police sighting/i }));
    await screen.findByRole("dialog", { name: "Report a police sighting" });
    const textarea = screen.getByPlaceholderText("Describe what you saw and the general area…");
    await user.type(textarea, "Traffic building beside the station");
    await user.click(screen.getByRole("button", { name: /Submit community report/i }));
    await waitFor(() => expect(api.createReport).toHaveBeenCalled());
    expect(api.createReport.mock.calls[0][0].category).toBe("enforcement_awareness");
    expect(screen.getByText(/Report submitted/).textContent).toContain("Report submitted");
  });

  it("supports selecting the report location on the map", async () => {
    const user = userEvent.setup();
    render(<App/>);
    await screen.findByText("Nearby activity");
    await user.click(screen.getByRole("link", { name: /Report police sighting/i }));
    await user.click(screen.getByRole("button", { name: "⌖ Pick on map" }));
    await user.click(await screen.findByRole("button", { name: "Choose map point" }));
    expect(await screen.findByText("19.12345, 72.98765")).toBeTruthy();
    expect(screen.getByRole("dialog", { name: "Report a police sighting" })).toBeTruthy();
  });

  it("shows an API error if report submission fails", async () => {
    const user = userEvent.setup();
    api.createReport.mockRejectedValueOnce(new Error("Submission rate limit reached"));
    render(<App/>);
    await screen.findByText("Nearby activity");
    await user.click(screen.getByRole("link", { name: /Report police sighting/i }));
    await user.type(screen.getByPlaceholderText("Describe what you saw and the general area…"), "This is long enough for validation");
    await user.click(screen.getByRole("button", { name: /Submit community report/i }));
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.getByRole("alert").textContent).toContain("Submission rate limit reached");
  });

  it("keeps the public navigation focused on the map and reporting", async () => {
    render(<App/>);
    expect(screen.getByRole("link", { name: "Map" })).toBeTruthy();
    expect(screen.getByRole("link", { name: /Report police sighting/i })).toBeTruthy();
    expect(screen.queryByRole("link", { name: "My contributions" })).toBeNull();
    expect(screen.queryByRole("link", { name: "About & safety" })).toBeNull();
  });

  it("protects the admin screen behind the configured server token", async () => {
    const user = userEvent.setup();
    render(<App/>);
    await user.click(screen.getByRole("link", { name: "Admin" }));
    await user.type(screen.getByLabelText("Administrator token"), "admin-token");
    await user.click(screen.getByRole("button", { name: "Open dashboard" }));
    expect(await screen.findByText("Admin dashboard")).toBeTruthy();
    expect(api.verifyAdmin).toHaveBeenCalledWith("admin-token");
  });
});
