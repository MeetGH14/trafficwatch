import { useCallback, useState } from "react";
import { categories } from "../data/categories";
import { fetchAdminAdvisories, fetchAdminFlags, fetchAdminReports, fetchAdminStats, fetchAdminUsers, fetchModerationHistory, moderateReport, publishAdvisory, removeAdvisory, resolveFlag, suspendUser, verifyAdmin, type Advisory, type AdminStats, type Report } from "../services/api";

type Tab = "reports" | "flags" | "advisories" | "users" | "history";
type Flag = { id: string; report: Report; reason: string; details: string | null; created_at: string };
type LogItem = { id: string; action: string; note: string | null; created_at: string; report_id: string | null };
type AdminUser = { id: string; created_at: string; suspended: boolean; reports: number };

export default function AdminPage() {
  const [tokenInput, setTokenInput] = useState("");
  const [token, setToken] = useState("");
  const [authError, setAuthError] = useState("");
  const [stats, setStats] = useState<AdminStats>();
  const [reports, setReports] = useState<(Report & { user_id: string })[]>([]);
  const [flags, setFlags] = useState<Flag[]>([]);
  const [history, setHistory] = useState<LogItem[]>([]);
  const [advisories, setAdvisories] = useState<Advisory[]>([]);
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [tab, setTab] = useState<Tab>("reports");
  const [filter, setFilter] = useState("pending");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [advisory, setAdvisory] = useState({ title: "", description: "", area: "", source_url: "https://trafficpolicemumbai.maharashtra.gov.in/en/", published_at: "", expires_at: "" });

  const loadDashboard = useCallback(async (key: string) => {
    try {
      const [summary, review, flagged, logs, notices, identities] = await Promise.all([fetchAdminStats(key), fetchAdminReports(key), fetchAdminFlags(key), fetchModerationHistory(key), fetchAdminAdvisories(key), fetchAdminUsers(key)]);
      setStats(summary); setReports(review.items); setFlags(flagged.items); setHistory(logs.items); setAdvisories(notices.items); setUsers(identities.items);
    } catch (e) { setError(e instanceof Error ? e.message : "Admin data could not be loaded."); }
  }, []);
  async function login(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setAuthError(""); setError("");
    try { await verifyAdmin(tokenInput); setToken(tokenInput); setTokenInput(""); void loadDashboard(tokenInput); }
    catch (error) { setAuthError(error instanceof Error ? error.message : "Authentication failed."); }
    finally { setBusy(false); }
  }
  async function review(report: Report, action: "approve" | "reject" | "remove") {
    try { await moderateReport(token, report.id, action, action === "remove" ? "Removed in admin dashboard" : undefined); await loadDashboard(token); }
    catch (e) { setError(e instanceof Error ? e.message : "Moderation action failed."); }
  }
  async function submitAdvisory(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setError("");
    try { await publishAdvisory(token, { ...advisory, published_at: new Date(advisory.published_at).toISOString(), expires_at: advisory.expires_at ? new Date(advisory.expires_at).toISOString() : null }); setAdvisory({ ...advisory, title: "", description: "", area: "" }); await loadDashboard(token); setError("Advisory published."); }
    catch (e) { setError(e instanceof Error ? e.message : "Could not publish advisory."); }
    finally { setBusy(false); }
  }

  if (!token) return <main className="admin-login-page"><section className="admin-login-card"><div className="eyebrow"><span/> RESTRICTED AREA</div><h1 className="page-title">Administrator access</h1><p className="page-lead">Admin access is configured by the server operator. Your bearer token is held in memory for this page and is not saved in browser storage.</p><form onSubmit={(e) => void login(e)}><label>Administrator token<input type="password" value={tokenInput} onChange={(e) => setTokenInput(e.target.value)} autoComplete="current-password" required/></label>{authError && <p className="form-error" role="alert">{authError}</p>}<button className="primary-button" disabled={busy}>{busy ? "Checking…" : "Open dashboard"}</button></form></section></main>;

  return <main className="admin-page"><div className="admin-heading"><div><div className="eyebrow"><span/> TRAFFICWATCH OPERATIONS</div><h1 className="page-title">Admin dashboard</h1></div><button className="quiet-button" onClick={() => { setToken(""); setStats(undefined); }}>Sign out</button></div>{error && <div className={error === "Advisory published." ? "success-banner" : "page-error"} role="status">{error}</div>}
    <div className="admin-stats">{stats && [["All reports", stats.total_reports], ["Pending review", stats.pending], ["Verified", stats.verified], ["Disputed", stats.disputed], ["Flagged", stats.flagged], ["Contributors", stats.anonymous_contributors]].map(([label, value]) => <article key={String(label)}><span>{label}</span><b>{value}</b></article>)}</div>
    <div className="admin-tabs">{(["reports", "flags", "advisories", "users", "history"] as Tab[]).map((item) => <button className={tab === item ? "active" : ""} key={item} onClick={() => setTab(item)}>{item === "reports" ? "Reports" : item === "flags" ? `Flags${flags.length ? ` (${flags.length})` : ""}` : item === "advisories" ? "Official advisories" : item === "users" ? "Anonymous users" : "Moderation history"}</button>)}</div>
    {tab === "reports" && <section className="content-card"><div className="section-title"><h2>Report queue</h2><select value={filter} onChange={(e) => setFilter(e.target.value)}><option value="pending">Pending</option><option value="verified">Verified</option><option value="disputed">Disputed</option><option value="rejected">Rejected</option><option value="all">All</option></select></div>{reports.filter((r) => filter === "all" || r.status === filter).map((report) => <article className="admin-report-row" key={report.id}><div><b>{categories.find((c) => c.id === report.category)?.label}</b><span className={`badge ${report.status}`}>{report.status}</span><p>{report.description}</p><small>{new Date(report.created_at).toLocaleString("en-IN")} · {report.latitude.toFixed(3)}, {report.longitude.toFixed(3)} · {report.flags_count} flags</small></div><div className="admin-actions"><button onClick={() => void review(report, "approve")}>Approve</button><button onClick={() => void review(report, "reject")}>Reject</button><button className="danger-action" onClick={() => void review(report, "remove")}>Remove</button></div></article>)}</section>}
    {tab === "flags" && <section className="content-card"><div className="section-title"><h2>Flag review</h2><span>{flags.length}</span></div>{flags.length ? flags.map((flag) => <article className="admin-report-row" key={flag.id}><div><b>{flag.reason} · {categories.find((c) => c.id === flag.report.category)?.label}</b><p>{flag.report.description}</p>{flag.details && <small>{flag.details}</small>}<small>Flagged {new Date(flag.created_at).toLocaleString("en-IN")}</small></div><div className="admin-actions"><button onClick={() => void resolveFlag(token, flag.id, "keep").then(() => loadDashboard(token)).catch((e) => setError(e.message))}>Keep report</button><button className="danger-action" onClick={() => void resolveFlag(token, flag.id, "remove").then(() => loadDashboard(token)).catch((e) => setError(e.message))}>Remove</button></div></article>) : <div className="page-empty"><b>No open flags</b><p>Community flags that need review will appear here.</p></div>}</section>}
    {tab === "advisories" && <div className="admin-two-col"><section className="content-card"><div className="section-title"><h2>Publish official advisory</h2></div><p className="page-lead">Add a public notice from an attributable source. TrafficWatch does not scrape or claim a live authority feed.</p><form className="advisory-form" onSubmit={(e) => void submitAdvisory(e)}><label>Title<input required minLength={5} value={advisory.title} onChange={(e) => setAdvisory({ ...advisory, title: e.target.value })}/></label><label>Area<input required value={advisory.area} onChange={(e) => setAdvisory({ ...advisory, area: e.target.value })}/></label><label>Details<textarea required minLength={10} value={advisory.description} onChange={(e) => setAdvisory({ ...advisory, description: e.target.value })}/></label><label>Source URL<input type="url" required value={advisory.source_url} onChange={(e) => setAdvisory({ ...advisory, source_url: e.target.value })}/></label><div className="date-fields"><label>Published<input type="datetime-local" required value={advisory.published_at} onChange={(e) => setAdvisory({ ...advisory, published_at: e.target.value })}/></label><label>Expires (optional)<input type="datetime-local" value={advisory.expires_at} onChange={(e) => setAdvisory({ ...advisory, expires_at: e.target.value })}/></label></div><button className="primary-button" disabled={busy}>Publish advisory</button></form></section><section className="content-card"><h2>Published advisories</h2>{advisories.map((item) => <article className="admin-report-row" key={item.id}><div><b>{item.title}</b><p>{item.area} · {new Date(item.published_at).toLocaleString("en-IN")}</p>{item.source_url ? <a href={item.source_url} target="_blank" rel="noreferrer">Source ↗</a> : <small>Source attribution needed before public release</small>}</div><div className="admin-actions"><button className="danger-action" onClick={() => void removeAdvisory(token, item.id).then(() => loadDashboard(token)).catch((e) => setError(e.message))}>Remove</button></div></article>)}</section></div>}
    {tab === "users" && <section className="content-card"><div className="section-title"><h2>Anonymous identities</h2><span>{users.length}</span></div><p className="page-lead">Only internal IDs and activity counts are shown. No raw session tokens or contact details are stored.</p>{users.map((user) => <article className="admin-report-row" key={user.id}><div><b>{user.id.slice(0, 8)}…</b><span className={`badge ${user.suspended ? "rejected" : "verified"}`}>{user.suspended ? "suspended" : "active"}</span><small>Created {new Date(user.created_at).toLocaleString("en-IN")} · {user.reports} reports</small></div>{!user.suspended && <div className="admin-actions"><button className="danger-action" onClick={() => { if (window.confirm("Suspend this anonymous identity? Its current session will be blocked.")) void suspendUser(token, user.id, "Suspended after administrator review").then(() => loadDashboard(token)).catch((e) => setError(e.message)); }}>Suspend</button></div>}</article>)}</section>}
    {tab === "history" && <section className="content-card"><div className="section-title"><h2>Moderation history</h2><span>{history.length}</span></div>{history.map((item) => <article className="verification-row" key={item.id}><span className="verify-icon">·</span><span><b>{item.action.replaceAll("_", " ")}</b><small>{item.note} · {new Date(item.created_at).toLocaleString("en-IN")}</small></span></article>)}</section>}
  </main>;
}
