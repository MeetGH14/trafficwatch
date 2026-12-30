import { useState } from "react";
import { categories } from "../data/categories";
import type { ReportCategory } from "../services/api";

type Props = { location: { latitude: number; longitude: number }; initialCategory?: ReportCategory; onClose: () => void; onSubmit: (data: { category: ReportCategory; description: string; latitude: number; longitude: number; photo?: File }) => Promise<void>; onPick: (category: ReportCategory) => void };
export default function ReportDialog({ location, initialCategory = "congestion", onClose, onSubmit, onPick }: Props) {
  const [category, setCategory] = useState<ReportCategory>(initialCategory);
  const [description, setDescription] = useState("");
  const [photo, setPhoto] = useState<File>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    if (description.trim().length < 10) { setError("Add at least 10 characters so others can understand the report."); return; }
    if (photo && (!/^(image\/jpeg|image\/png|image\/webp)$/.test(photo.type) || photo.size > 4 * 1024 * 1024)) { setError("Choose a JPEG, PNG, or WebP image no larger than 4 MB."); return; }
    setBusy(true);
    try { await onSubmit({ category, description: description.trim(), ...location, photo }); }
    catch (e) { setError(e instanceof Error ? e.message : "Your report could not be submitted."); }
    finally { setBusy(false); }
  }

  return <div className="modal-backdrop" onMouseDown={(e) => { if (e.target === e.currentTarget && !busy) onClose(); }}><section className="report-modal" role="dialog" aria-modal="true" aria-labelledby="report-title"><button className="modal-close" onClick={onClose} aria-label="Close report form">×</button><div className="eyebrow"><span/> COMMUNITY REPORT</div><h2 id="report-title">{category === "enforcement_awareness" ? "Report a police sighting" : "What’s happening on the road?"}</h2><p className="modal-intro">Share a useful update with nearby commuters. Please don’t report while driving.</p><form onSubmit={(e) => void submit(e)}><label>Issue type<select value={category} onChange={(e) => setCategory(e.target.value as ReportCategory)}>{categories.map((item) => <option value={item.id} key={item.id}>{item.id === "enforcement_awareness" ? "Police sighting (delayed area report)" : item.label}</option>)}</select></label><label>What should people know?<textarea value={description} onChange={(e) => setDescription(e.target.value)} minLength={10} maxLength={1000} placeholder="Describe what you saw and the general area…" required/><small className="field-hint">Keep it factual and avoid personal details. {description.length}/1000</small></label><label>Photo (optional)<input type="file" accept="image/jpeg,image/png,image/webp" onChange={(e) => setPhoto(e.target.files?.[0])}/><small className="field-hint">JPEG, PNG, or WebP up to 4 MB. Avoid faces and number plates.</small></label><div className="location-row"><span><b>Report location</b><small>{location.latitude.toFixed(5)}, {location.longitude.toFixed(5)}</small></span><button type="button" className="quiet-button" onClick={() => onPick(category)}>⌖ Pick on map</button></div>{category === "enforcement_awareness" && <div className="enforcement-note"><b>Delayed area report:</b> your location is rounded to about 1 km, held for moderation, and hidden for at least one hour. Keep descriptions general; never include precise officer positions or details that could help someone evade enforcement.</div>}<div className="report-guideline">Reports are community submitted and may be wrong or outdated. Use official emergency channels when needed.</div>{error && <p className="form-error" role="alert">{error}</p>}<button className="primary-button submit-button" disabled={busy}>{busy ? "Submitting…" : "Submit community report  →"}</button><small className="identity-note">Your anonymous browser identity helps prevent duplicate activity. Clearing browser data or changing devices may remove it.</small></form></section></div>;
}
