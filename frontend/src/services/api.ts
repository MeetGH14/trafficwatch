const configuredApiUrl = (import.meta.env.VITE_API_URL ?? "http://localhost:8000/api/v1").replace(/\/$/, "");
export const API_URL = /\/api\/v1$/i.test(configuredApiUrl) ? configuredApiUrl : `${configuredApiUrl}/api/v1`;

export type ReportCategory = "accident" | "congestion" | "closure" | "signal" | "hazard" | "wrong_way" | "dangerous_driving" | "safety" | "enforcement_awareness";
export type Report = { id: string; category: ReportCategory; description: string; latitude: number; longitude: number; status: string; source: string; confirms: number; disputes: number; flags_count: number; created_at: string; expires_at: string; media?: string[] };
export type ContributionData = { reports: Report[]; verifications: { report_id: string; vote: string; created_at: string }[]; stats: { reports: number; verifications: number } };
export type Advisory = { id: string; title: string; description: string; area: string; source_url: string | null; published_at: string; expires_at: string | null; source: "official" };
export type AdminStats = { total_reports: number; pending: number; verified: number; disputed: number; rejected: number; expired: number; flagged: number; categories: Record<string, number>; anonymous_contributors: number; active_advisories: number };

async function request<T>(path: string, init: RequestInit = {}, adminToken?: string): Promise<T> {
  const isForm = init.body instanceof FormData;
  const headers = new Headers(init.headers);
  if (!isForm && init.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  if (adminToken) headers.set("Authorization", `Bearer ${adminToken}`);
  let response: Response;
  try { response = await fetch(`${API_URL}${path}`, { ...init, credentials: "include", headers }); }
  catch { throw new Error("The TrafficWatch API is unavailable. Check the connection and try again."); }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(typeof body?.detail === "string" ? body.detail : `Request failed (${response.status}).`);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export function fetchSession() { return request<{ id: string; anonymous: boolean; expires_at: string }>("/session"); }
export async function fetchNearbyReports(latitude = 19.076, longitude = 72.878, radiusKm = 30) { const qs = new URLSearchParams({ latitude: String(latitude), longitude: String(longitude), radius_km: String(radiusKm) }); const data = await request<{ items: Report[] }>(`/reports/nearby?${qs}`); return data.items; }
export async function fetchReports(filters: { category?: string; status?: string; limit?: number } = {}) { const qs = new URLSearchParams(Object.fromEntries(Object.entries(filters).filter(([, value]) => value !== undefined).map(([key, value]) => [key, String(value)]))); const data = await request<{ items: Report[] }>(`/reports${qs.size ? `?${qs}` : ""}`); return data.items; }
export function createReport(input: Pick<Report, "category" | "description" | "latitude" | "longitude">) { return request<Report>("/reports", { method: "POST", body: JSON.stringify(input) }); }
export function uploadReportImage(id: string, file: File) { const form = new FormData(); form.append("file", file); return request<{ id: string; url: string }>(`/reports/${id}/media`, { method: "POST", body: form }); }
export function verifyReport(id: string, vote: "confirm" | "inaccurate") { return request<Report>(`/reports/${id}/verify`, { method: "POST", body: JSON.stringify({ vote }) }); }
export function flagReport(id: string, reason: string, details?: string) { return request<{ status: string; flag_count: number }>(`/reports/${id}/flag`, { method: "POST", body: JSON.stringify({ reason, details }) }); }
export function fetchContributions() { return request<ContributionData>("/me/contributions"); }
export async function fetchAdvisories() { const data = await request<{ items: Advisory[] }>("/advisories"); return data.items; }

export function verifyAdmin(token: string) { return request<{ authenticated: boolean }>("/admin/auth", {}, token); }
export function fetchAdminStats(token: string) { return request<AdminStats>("/admin/stats", {}, token); }
export async function fetchAdminReports(token: string, filters: { status?: string; flagged_only?: boolean } = {}) { const qs = new URLSearchParams(Object.entries(filters).filter(([, value]) => value !== undefined).map(([key, value]) => [key, String(value)])); return request<{ items: (Report & { user_id: string })[] }>(`/admin/reports?${qs}`, {}, token); }
export function moderateReport(token: string, id: string, action: "approve" | "reject" | "remove", note?: string) { return request<Report>(`/admin/reports/${id}`, { method: "PATCH", body: JSON.stringify({ action, note }) }, token); }
export async function fetchAdminFlags(token: string) { return request<{ items: { id: string; report: Report; reason: string; details: string | null; created_at: string }[] }>("/admin/flags", {}, token); }
export function resolveFlag(token: string, id: string, action: "keep" | "remove") { return request<{ status: string; action: string }>(`/admin/flags/${id}`, { method: "PATCH", body: JSON.stringify({ action }) }, token); }
export async function fetchAdminAdvisories(token: string) { return request<{ items: Advisory[] }>("/admin/advisories", {}, token); }
export function removeAdvisory(token: string, id: string) { return request<void>(`/admin/advisories/${id}`, { method: "DELETE" }, token); }
export function fetchAdminUsers(token: string) { return request<{ items: { id: string; created_at: string; suspended: boolean; reports: number }[] }>("/admin/users", {}, token); }
export function suspendUser(token: string, id: string, note: string) { return request<{ status: string }>(`/admin/users/${id}/suspend`, { method: "POST", body: JSON.stringify({ note }) }, token); }
export function publishAdvisory(token: string, advisory: Omit<Advisory, "id" | "source">) { return request<Advisory>("/admin/advisories", { method: "POST", body: JSON.stringify(advisory) }, token); }
export async function fetchModerationHistory(token: string) { return request<{ items: { id: string; action: string; note: string | null; created_at: string; report_id: string | null }[] }>("/admin/moderation", {}, token); }
