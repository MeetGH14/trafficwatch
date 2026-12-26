import { useEffect, useMemo, useState } from "react";
import { createReport, fetchReports, fetchSession, verifyReport, type Report, type ReportCategory } from "./services/api";
import "./App.css";

const categories: { id: ReportCategory; label: string; icon: string }[] = [
  { id: "accident", label: "Accident", icon: "✳" }, { id: "congestion", label: "Congestion", icon: "≋" },
  { id: "closure", label: "Road closure", icon: "⊘" }, { id: "signal", label: "Signal", icon: "◉" },
  { id: "hazard", label: "Road hazard", icon: "▲" }, { id: "wrong_way", label: "Wrong way", icon: "↯" },
  { id: "dangerous_driving", label: "Dangerous driving", icon: "!" }, { id: "safety", label: "Road safety", icon: "♡" },
  { id: "enforcement_awareness", label: "Enforcement awareness", icon: "i" },
];

function App() {
  const [reports, setReports] = useState<Report[]>([]);
  const [activeCategory, setActiveCategory] = useState<string>("all");
  const [selected, setSelected] = useState<Report | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [category, setCategory] = useState<ReportCategory>("congestion");
  const [description, setDescription] = useState("");
  const [coordinates, setCoordinates] = useState({ latitude: 19.076, longitude: 72.8777 });
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [session, setSession] = useState(false);
  const [locating, setLocating] = useState(false);

  async function refresh() {
    try { setReports(await fetchReports()); } catch { setMessage("Reports could not load. Check that the API is running."); }
  }
  useEffect(() => { void refresh(); fetchSession().then(() => setSession(true)).catch(() => setSession(false)); }, []);

  const visibleReports = useMemo(() => reports.filter((item) => activeCategory === "all" || item.category === activeCategory), [reports, activeCategory]);
  function position(item: Report) {
    return { left: `${Math.max(9, Math.min(91, ((item.longitude - 72.72) / 0.32) * 100))}%`, top: `${Math.max(10, Math.min(90, (1 - (item.latitude - 18.9) / 0.32) * 100))}%` };
  }
  function useLocation() {
    if (!navigator.geolocation) { setMessage("Location access is not available in this browser."); return; }
    setLocating(true);
    navigator.geolocation.getCurrentPosition((p) => { setCoordinates({ latitude: p.coords.latitude, longitude: p.coords.longitude }); setLocating(false); setMessage("Your current location is ready for a report."); }, () => { setLocating(false); setMessage("Location permission was not granted."); }, { timeout: 10000 });
  }
  async function submit(event: React.FormEvent) {
    event.preventDefault(); setBusy(true); setMessage("");
    try { const report = await createReport({ category, description, ...coordinates }); setReports((old) => [report, ...old]); setSelected(report); setShowForm(false); setDescription(""); setMessage("Report submitted. Thanks for helping your community."); }
    catch (error) { setMessage(error instanceof Error ? error.message : "Could not submit report."); }
    finally { setBusy(false); }
  }
  async function verify(report: Report, vote: "confirm" | "inaccurate") {
    try { const updated = await verifyReport(report.id, vote); setReports((old) => old.map((item) => item.id === updated.id ? updated : item)); setSelected(updated); setMessage("Your feedback was recorded."); }
    catch (error) { setMessage(error instanceof Error ? error.message : "Could not record feedback."); }
  }

  return <main className="app-shell">
    <header className="topbar">
      <a className="brand" href="#home" aria-label="TrafficWatch home"><span className="brand-mark">↗</span><span>traffic<span className="brand-strong">watch</span><small>MUMBAI COMMUNITY TRAFFIC</small></span></a>
      <nav><a className="nav-current" href="#map">Live map</a><a href="#how">How it works</a><span className="status-pill"><i /> {session ? "Anonymous session active" : "Connecting…"}</span></nav>
      <button className="primary-button header-report" onClick={() => setShowForm(true)}><span>＋</span> Report an issue</button>
    </header>
    <section className="hero-row" id="home"><div><div className="eyebrow"><span /> COMMUNITY TRAFFIC INTELLIGENCE</div><h1>Know the road<br/><em>before you go.</em></h1><p>Real-time reports from Mumbai commuters, made useful by the people who know the streets best.</p></div><div className="hero-aside"><span className="pulse-dot"/> <div><b>Community powered</b><small>Independent civic technology · Not a government service</small></div></div></section>
    <section className="workspace" id="map">
      <div className="map-column"><div className="map-toolbar"><div className="map-title"><span className="map-pin-icon">⌖</span><span><b>Mumbai</b><small>Greater Mumbai region</small></span><span className="live-label"><i/>LIVE REPORTS</span></div><button className="quiet-button" onClick={useLocation}>{locating ? "Finding you…" : "◎  My location"}</button></div>
        <div className="map-frame" aria-label="Schematic map of Mumbai with community traffic reports">
          <div className="map-grid"/><div className="water west-water"/><div className="water east-water"/><div className="landform land-one"/><div className="landform land-two"/>
          <svg className="roads" viewBox="0 0 900 570" preserveAspectRatio="none" aria-hidden="true"><path d="M90 520 C180 450 160 365 260 310 S370 250 330 155 S420 90 450 12"/><path d="M180 550 C270 460 250 390 330 335 S475 290 450 200 S555 110 580 5"/><path d="M85 395 C250 415 330 390 460 415 S690 430 820 350"/><path d="M130 295 C290 270 340 290 455 260 S690 210 820 255"/><path d="M280 535 C355 460 405 385 490 330 S670 245 770 145"/><path d="M155 185 C290 210 345 170 440 190 S650 155 770 95"/><path className="arterial" d="M112 495 C250 410 300 345 405 300 S610 235 790 125"/><path className="arterial" d="M165 270 C310 300 440 270 535 290 S690 330 805 275"/></svg>
          <span className="place-label label-north">BORIVALI</span><span className="place-label label-west">BANDRA</span><span className="place-label label-mid">DADAR</span><span className="place-label label-south">FORT</span><span className="place-label label-east">GHATKOPAR</span><span className="place-label label-sea">ARABIAN SEA</span><span className="map-watermark">ILLUSTRATIVE BASEMAP</span>
          {visibleReports.map((item) => <button key={item.id} className={`report-marker marker-${item.category}`} style={position(item)} onClick={() => setSelected(item)} title={`${item.category} report`}>{categories.find((cat) => cat.id === item.category)?.icon ?? "•"}</button>)}
          <div className="map-controls"><button aria-label="Zoom in" onClick={() => setMessage("Zoom controls are available on the full interactive map.")}>＋</button><button aria-label="Zoom out" onClick={() => setMessage("Zoom controls are available on the full interactive map.")}>−</button><button aria-label="Recenter map" onClick={useLocation}>⌖</button></div>
          {selected && <article className="report-popover"><button className="close-pop" onClick={() => setSelected(null)} aria-label="Close report">×</button><div className="popover-category">{categories.find((cat) => cat.id === selected.category)?.label} <span className={`badge ${selected.status}`}>{selected.status}</span></div><p>{selected.description}</p><small>{new Date(selected.created_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" })} · Community report</small><div className="verify-actions"><button onClick={() => void verify(selected, "confirm")}>✓ Confirm · {selected.confirms}</button><button onClick={() => void verify(selected, "inaccurate")}>! Inaccurate · {selected.disputes}</button></div></article>}
          {reports.length === 0 && <div className="map-empty"><span>✳</span><b>Your commute starts here</b><small>No community reports in this area yet.</small><button onClick={() => setShowForm(true)}>Be the first to report</button></div>}
        </div>
        <div className="map-footer"><span><i className="legend-dot real"/>Community reports</span><span><i className="legend-dot official"/>Official advisories</span><span className="map-disclaimer">Reports are community submitted and may need verification.</span></div>
      </div>
      <aside className="side-panel"><div className="panel-heading"><div><div className="eyebrow compact">TRAFFIC PULSE</div><h2>On the map</h2></div><span className="count-bubble">{visibleReports.length}</span></div><div className="filter-scroll"><button className={`filter-chip ${activeCategory === "all" ? "active" : ""}`} onClick={() => setActiveCategory("all")}>All reports</button>{categories.map((item) => <button key={item.id} className={`filter-chip ${activeCategory === item.id ? "active" : ""}`} onClick={() => setActiveCategory(activeCategory === item.id ? "all" : item.id)}><span>{item.icon}</span>{item.label}</button>)}</div><div className="report-list-head"><b>Latest reports</b><button onClick={() => void refresh()}>↻ Refresh</button></div><div className="report-list">{visibleReports.length ? visibleReports.slice(0, 8).map((item) => <button className="report-list-item" key={item.id} onClick={() => setSelected(item)}><span className={`category-symbol ${item.category}`}>{categories.find((cat) => cat.id === item.category)?.icon}</span><span className="report-summary"><b>{categories.find((cat) => cat.id === item.category)?.label}</b><small>{item.description}</small><small>{new Date(item.created_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" })}</small></span><span className={`mini-state ${item.status}`}>●</span></button>) : <div className="list-empty"><span>⌖</span><b>Nothing reported yet</b><small>Reports from local commuters will show here.</small></div>}</div><div className="safety-note"><span>✦</span><p><b>Built for safer streets.</b><br/>Please don’t use TrafficWatch while driving. Reports are not official emergency information.</p></div></aside>
    </section>
    {message && <div className="toast" role="status"><span>{message}</span><button onClick={() => setMessage("")}>×</button></div>}
    <footer id="how"><span>TrafficWatch <b>·</b> An independent civic-tech initiative for Mumbai.</span><span>Anonymous by default <b>·</b> Your browser stores a private session cookie.</span></footer>
    {showForm && <div className="modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) setShowForm(false); }}><section className="report-modal" role="dialog" aria-modal="true" aria-labelledby="report-title"><button className="modal-close" onClick={() => setShowForm(false)} aria-label="Close">×</button><div className="eyebrow"><span/> COMMUNITY REPORT</div><h2 id="report-title">What’s happening on the road?</h2><p className="modal-intro">Share a useful update with nearby commuters. Please don’t report while driving.</p><form onSubmit={(event) => void submit(event)}><label>Issue type<select value={category} onChange={(event) => setCategory(event.target.value as ReportCategory)}>{categories.map((item) => <option value={item.id} key={item.id}>{item.label}</option>)}</select></label><label>What should people know?<textarea value={description} onChange={(event) => setDescription(event.target.value)} minLength={10} maxLength={1000} placeholder="Describe what you saw and where…" required/><small className="field-hint">Keep it factual and avoid personal details. {description.length}/1000</small></label><div className="location-row"><span><b>Report location</b><small>{coordinates.latitude.toFixed(4)}, {coordinates.longitude.toFixed(4)}</small></span><button type="button" className="quiet-button" onClick={useLocation}>◎ Use my location</button></div><div className="enforcement-note">Enforcement awareness reports are delayed and generalized for road safety. Precise officer locations are not shown.</div><button className="primary-button submit-button" disabled={busy || description.trim().length < 10}>{busy ? "Submitting…" : "Submit community report  →"}</button><small className="identity-note">Your anonymous browser identity helps prevent repeat submissions. Clearing browser data may remove it.</small></form></section></div>}
  </main>;
}
export default App;
