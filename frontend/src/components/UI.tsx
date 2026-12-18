import type { ReactNode } from "react";
import { useEffect, useState } from "react";
import { ArrowUpRight, CheckCircle2, Info } from "lucide-react";
import { Link } from "react-router-dom";
import { api } from "../api";

export function Container({ children, className = "" }: { children: ReactNode; className?: string }) { return <div className={`container ${className}`}>{children}</div>; }
export function Card({ children, className = "" }: { children: ReactNode; className?: string }) { return <div className={`card ${className}`}>{children}</div>; }
export function StatusNotice({ children }: { children: ReactNode }) { return <div className="notice"><Info size={18} /><span>{children}</span></div>; }
export function StatusBadge() {
  const [status, setStatus] = useState("Dataset loading and initial EDA done; model training and evaluation in progress");
  useEffect(() => { api<{project_status:string}>("/api/site-settings").then(data => setStatus(data.project_status)).catch(() => undefined); }, []);
  return <span className="status-badge"><span /> {status}</span>;
}
export function CTA({ to, children, secondary = false }: { to: string; children: ReactNode; secondary?: boolean }) { return <Link className={`button ${secondary ? "button-outline" : ""}`} to={to}>{children}<ArrowUpRight size={17} /></Link>; }
export function CheckItem({ children }: { children: ReactNode }) { return <li className="check-item"><CheckCircle2 size={18} />{children}</li>; }
