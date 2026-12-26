const API_URL = (import.meta.env.VITE_API_URL ?? "http://localhost:8000/api/v1").replace(/\/$/, "");

export type ReportCategory = "accident" | "congestion" | "closure" | "signal" | "hazard" | "wrong_way" | "dangerous_driving" | "safety" | "enforcement_awareness";
export type Report = { id: string; category: ReportCategory; description: string; latitude: number; longitude: number; status: string; source: string; confirms: number; disputes: number; created_at: string; expires_at: string };

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try { response = await fetch(`${API_URL}${path}`, { ...init, credentials: "include", headers: { "Content-Type": "application/json", ...init?.headers } }); }
  catch { throw new Error("The TrafficWatch API is unavailable. Start the backend and try again."); }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(typeof body?.detail === "string" ? body.detail : `Request failed (${response.status}).`);
  }
  return response.json() as Promise<T>;
}

export async function fetchSession() { return request<{ id: string; anonymous: boolean; expires_at: string }>("/session"); }
export async function fetchReports() { const data = await request<{ items: Report[] }>("/reports"); return data.items; }
export async function createReport(input: Pick<Report, "category" | "description" | "latitude" | "longitude">) { return request<Report>("/reports", { method: "POST", body: JSON.stringify(input) }); }
export async function verifyReport(id: string, vote: "confirm" | "inaccurate") { return request<Report>(`/reports/${id}/verify`, { method: "POST", body: JSON.stringify({ vote }) }); }
