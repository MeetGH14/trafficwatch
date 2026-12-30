import type { ReportCategory } from "../services/api";

export const categories: { id: ReportCategory; label: string; icon: string }[] = [
  { id: "accident", label: "Accident", icon: "✳" },
  { id: "congestion", label: "Congestion", icon: "≋" },
  { id: "closure", label: "Road closure", icon: "⊘" },
  { id: "signal", label: "Signal malfunction", icon: "◉" },
  { id: "hazard", label: "Road hazard", icon: "▲" },
  { id: "wrong_way", label: "Wrong-side driving", icon: "↯" },
  { id: "dangerous_driving", label: "Dangerous driving", icon: "!" },
  { id: "safety", label: "Road safety", icon: "♡" },
  { id: "enforcement_awareness", label: "Police sighting (delayed)", icon: "P" },
];

