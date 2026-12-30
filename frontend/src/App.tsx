import { useEffect, useState } from "react";
import { BrowserRouter, Link, NavLink, Route, Routes } from "react-router-dom";
import { fetchSession } from "./services/api";
import MapPage from "./pages/MapPage";
import AdminPage from "./pages/AdminPage";
import InfoPage from "./pages/InfoPage";
import "./App.css";
import "./extended.css";

function Layout() {
  const [session, setSession] = useState<"loading" | "active" | "offline">("loading");
  useEffect(() => { fetchSession().then(() => setSession("active")).catch(() => setSession("offline")); }, []);
  return <div className="app-shell"><header className="topbar"><Link className="brand" to="/" aria-label="TrafficWatch home"><span className="brand-mark">↗</span><span>traffic<span className="brand-strong">watch</span><small>MUMBAI COMMUNITY TRAFFIC</small></span></Link><nav className="main-nav"><NavLink to="/" end>Map</NavLink><span className={`status-pill ${session}`}><i/> {session === "active" ? "Ready to report" : session === "offline" ? "Connecting to service…" : "Connecting…"}</span></nav><Link className="primary-button header-report" to="/?report=police"><span>＋</span> Report police sighting</Link></header><Routes><Route path="/" element={<MapPage/>}/><Route path="/admin" element={<AdminPage/>}/><Route path="/privacy" element={<InfoPage kind="privacy"/>}/><Route path="/terms" element={<InfoPage kind="terms"/>}/><Route path="*" element={<InfoPage kind="not-found"/>}/></Routes><footer className="site-footer"><span>TrafficWatch <b>·</b> Independent civic technology for Mumbai, not a government service.</span><span><Link to="/privacy">Privacy</Link><Link to="/terms">Terms</Link><Link to="/admin">Admin</Link></span></footer></div>;
}

export default function App() { return <BrowserRouter><Layout/></BrowserRouter>; }
