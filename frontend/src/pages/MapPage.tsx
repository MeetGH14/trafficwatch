import { lazy, Suspense, useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import type { Map } from "maplibre-gl";
import ReportDialog from "../components/ReportDialog";
import { categories } from "../data/categories";
import { createReport, fetchAdvisories, fetchNearbyReports, flagReport, uploadReportImage, verifyReport, type Advisory, type Report, type ReportCategory } from "../services/api";

const TrafficMap = lazy(() => import("../components/TrafficMap"));

export default function MapPage() {
  const mapRef = useRef<Map | null>(null);
  const [searchParams, setSearchParams] = useSearchParams();
  const [reports, setReports] = useState<Report[]>([]);
  const [advisories, setAdvisories] = useState<Advisory[]>([]);
  const [activeCategory, setActiveCategory] = useState<string>("all");
  const [selected, setSelected] = useState<Report | null>(null);
  const [selectingLocation, setSelectingLocation] = useState(false);
  const [policeReport, setPoliceReport] = useState(false);
  const [location, setLocation] = useState({ latitude: 19.076, longitude: 72.8777 });
  const [userLocation, setUserLocation] = useState<{ latitude: number; longitude: number } | null>(null);
  const [loading, setLoading] = useState(true);
  const [reportsError, setReportsError] = useState(false);
  const [message, setMessage] = useState("");
  const [locating, setLocating] = useState(false);

  async function refresh(at = location) {
    try { setReports(await fetchNearbyReports(at.latitude, at.longitude, 30)); setReportsError(false); setMessage(""); }
    catch (error) { setReportsError(true); setMessage(error instanceof Error ? error.message : "Reports could not load."); }
    finally { setLoading(false); }
  }
  useEffect(() => {
    fetchNearbyReports(19.076, 72.8777, 30).then(setReports).catch((error: unknown) => { setReportsError(true); setMessage(error instanceof Error ? error.message : "Reports could not load."); }).finally(() => setLoading(false));
    fetchAdvisories().then(setAdvisories).catch(() => setAdvisories([]));
  }, []);
  const showForm = searchParams.get("report") === "1" || searchParams.get("report") === "police";
  const initialCategory: ReportCategory = searchParams.get("report") === "police" || policeReport ? "enforcement_awareness" : "congestion";
  const visible = useMemo(() => reports.filter((r) => activeCategory === "all" || r.category === activeCategory), [reports, activeCategory]);

  function locate() {
    if (!navigator.geolocation) { setMessage("Location access is not available in this browser."); return; }
    setLocating(true);
    navigator.geolocation.getCurrentPosition((p) => {
      const next = { latitude: p.coords.latitude, longitude: p.coords.longitude };
      if (next.latitude < 18.8 || next.latitude > 19.5 || next.longitude < 72.7 || next.longitude > 73.2) { setLocating(false); setMessage("TrafficWatch currently covers Mumbai. Your location is outside the supported area."); return; }
      setLocation(next); setUserLocation(next); mapRef.current?.flyTo({ center: [next.longitude, next.latitude], zoom: 13, duration: 700 }); setLoading(true); void refresh(next); setLocating(false);
    }, () => { setLocating(false); setMessage("Location permission was not granted."); }, { timeout: 12000, maximumAge: 60000 });
  }

  function chooseMapLocation(latitude: number, longitude: number) {
    setSelectingLocation(false);
    if (!Number.isFinite(latitude) || !Number.isFinite(longitude)) return;
    setLocation({ latitude, longitude }); setSearchParams({ report: policeReport ? "police" : "1" }, { replace: true });
  }

  async function submitReport(data: { category: ReportCategory; description: string; latitude: number; longitude: number; photo?: File }) {
    let report = await createReport(data);
    let warning = "";
    if (data.photo) {
      try { const media = await uploadReportImage(report.id, data.photo); report = { ...report, media: [media.url] }; }
      catch (error) { warning = `Report submitted, but its photo could not be uploaded: ${error instanceof Error ? error.message : "upload failed"}`; }
    }
    setReports((old) => [report, ...old]); setSelected(report); setSearchParams({}, { replace: true });
    setMessage(warning || "Report submitted. Thanks for helping your community.");
  }

  async function vote(report: Report, value: "confirm" | "inaccurate") {
    try { const updated = await verifyReport(report.id, value); setReports((old) => old.map((r) => r.id === updated.id ? updated : r)); setSelected(updated); setMessage("Your feedback was recorded."); }
    catch (error) { setMessage(error instanceof Error ? error.message : "Could not record your feedback."); }
  }
  async function flag(report: Report) {
    try { await flagReport(report.id, "misleading"); setMessage("Report flagged for moderator review. Thank you."); }
    catch (error) { setMessage(error instanceof Error ? error.message : "Could not flag this report."); }
  }

  return <><section className="hero-row"><div><div className="eyebrow"><span/> COMMUNITY TRAFFIC INTELLIGENCE</div><h1>Know the road<br/><em>before you go.</em></h1><p>Community reports and public advisories, made useful by people who know Mumbai’s streets.</p></div><div className="hero-aside"><span className="pulse-dot"/><div><b>Community powered</b><small>Independent civic technology · Not official traffic guidance</small></div></div></section>
    <section className="workspace"><div className="map-column"><div className="map-toolbar"><div className="map-title"><span className="map-pin-icon">⌖</span><span><b>Mumbai</b><small>Greater Mumbai region</small></span><span className="live-label"><i/>COMMUNITY REPORTS</span></div><button className="quiet-button" onClick={locate}>{locating ? "Finding you…" : "◎  My location"}</button></div>
      <Suspense fallback={<div className="map-stage map-loading"><span className="spinner"/><b>Preparing the Mumbai map…</b></div>}><TrafficMap reports={visible} loading={loading} error={reportsError} selectingLocation={selectingLocation} userLocation={userLocation} onSelectReport={setSelected} onPickLocation={chooseMapLocation} mapRef={mapRef}/></Suspense>
      <div className="map-footer"><span><i className="legend-dot real"/>Community reports</span><span><i className="legend-dot official"/>Official advisories</span><span className="map-disclaimer">Community reports are not official and may need verification.</span></div></div>
      <aside className="side-panel"><div className="panel-heading"><div><div className="eyebrow compact">TRAFFIC PULSE</div><h2>Nearby activity</h2></div><span className="count-bubble">{visible.length}</span></div><div className="filter-scroll"><button className={`filter-chip ${activeCategory === "all" ? "active" : ""}`} onClick={() => setActiveCategory("all")}>All reports</button>{categories.map((item) => <button key={item.id} className={`filter-chip ${activeCategory === item.id ? "active" : ""}`} onClick={() => setActiveCategory(activeCategory === item.id ? "all" : item.id)}><span>{item.icon}</span>{item.label}</button>)}</div>
      <div className="report-list-head"><b>Latest community reports</b><button onClick={() => { setLoading(true); void refresh(); }}>↻ Refresh</button></div><div className="report-list">{loading ? <div className="list-loading"><i/><i/><i/></div> : reportsError ? <div className="list-error">Reports could not be loaded. <button onClick={() => { setLoading(true); void refresh(); }}>Try again</button></div> : visible.length ? visible.slice(0, 10).map((item) => <button className="report-list-item" key={item.id} onClick={() => { setSelected(item); mapRef.current?.flyTo({ center: [item.longitude, item.latitude], zoom: 14 }); }}><span className={`category-symbol ${item.category}`}>{categories.find((cat) => cat.id === item.category)?.icon}</span><span className="report-summary"><b>{categories.find((cat) => cat.id === item.category)?.label}</b><small>{item.description}</small><small>{new Date(item.created_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" })}</small></span><span className={`mini-state ${item.status}`} title={item.status}>●</span></button>) : <div className="list-empty"><span>⌖</span><b>Nothing reported nearby</b><small>Recent reports from local commuters appear here.</small></div>}</div>
      <div className="advisory-block"><div className="report-list-head"><b>Official advisories</b><span className="official-tag">OFFICIAL</span></div>{advisories.length ? advisories.slice(0, 3).map((item) => <article className="advisory-card" key={item.id}><b>{item.title}</b><small>{item.area} · {new Date(item.published_at).toLocaleDateString("en-IN")}</small><p>{item.description}</p>{item.source_url && <a href={item.source_url} target="_blank" rel="noreferrer">View source ↗</a>}</article>) : <p className="no-advisories">No active official advisories have been published.</p>}</div>
      <div className="safety-note"><span>✦</span><p><b>Built for safer streets.</b><br/>Please don’t use TrafficWatch while driving. Use official channels for emergencies.</p></div></aside></section>
    {selected && <div className="detail-backdrop" onMouseDown={(e) => { if (e.target === e.currentTarget) setSelected(null); }}><article className="report-detail" role="dialog" aria-label="Report details"><button className="modal-close" onClick={() => setSelected(null)} aria-label="Close report details">×</button><div className="popover-category">{categories.find((cat) => cat.id === selected.category)?.label}<span className={`badge ${selected.status}`}>{selected.status}</span></div><p>{selected.description}</p><small>{new Date(selected.created_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" })} · Community report</small>{selected.media?.map((media) => <img className="report-photo" src={`${import.meta.env.VITE_API_URL ?? "http://localhost:8000/api/v1"}${media}`} key={media} alt="Community report attachment"/>)}<div className="verify-actions"><button onClick={() => void vote(selected, "confirm")}>✓ Confirm · {selected.confirms}</button><button onClick={() => void vote(selected, "inaccurate")}>! Inaccurate · {selected.disputes}</button><button onClick={() => void flag(selected)}>⚑ Flag</button></div></article></div>}
    {showForm && <ReportDialog key={initialCategory} location={location} initialCategory={initialCategory} onClose={() => { setPoliceReport(false); setSearchParams({}, { replace: true }); }} onSubmit={submitReport} onPick={(category) => { setPoliceReport(category === "enforcement_awareness"); setSearchParams({}, { replace: true }); setSelectingLocation(true); }} />}
    {message && <div className="toast" role="status"><span>{message}</span><button onClick={() => setMessage("")}>×</button></div>}
  </>;
}
