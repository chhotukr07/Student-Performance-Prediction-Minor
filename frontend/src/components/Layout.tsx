import { useEffect, useState } from "react";
import { Link, NavLink, Outlet, useNavigate } from "react-router-dom";
import { BookOpen, ChevronDown, Menu, Moon, Sun, UserRound, X } from "lucide-react";
import { useAuth } from "../auth";
import { api } from "../api";

const links = [["About", "/about"], ["Dataset", "/dataset"], ["EDA", "/eda"], ["Methodology", "/methodology"], ["Models", "/models"], ["Results", "/results"], ["Ethics", "/ethics"], ["Future scope", "/future-scope"]] as const;
export function Layout() {
  const { user, logout } = useAuth();
  const [menu, setMenu] = useState(false);
  const [userMenu, setUserMenu] = useState(false);
  const [dark, setDark] = useState(() => localStorage.getItem("theme") === "dark");
  const [maintenance, setMaintenance] = useState(false);
  const [registrationsAllowed, setRegistrationsAllowed] = useState(true);
  const navigate = useNavigate();
  useEffect(() => { document.documentElement.classList.toggle("dark", dark); }, [dark]);
  useEffect(() => { api<{maintenance_mode:boolean;registrations_allowed:boolean}>("/api/site-settings").then(data => {setMaintenance(data.maintenance_mode);setRegistrationsAllowed(data.registrations_allowed)}).catch(() => undefined); }, []);
  const toggleTheme = () => { const next = !dark; setDark(next); localStorage.setItem("theme", next ? "dark" : "light"); };
  const signOut = async () => { await logout(); navigate("/"); };
  return <div className="min-h-screen">
    <header className="site-header">
      {maintenance && <div className="maintenance-banner" role="status">Maintenance mode is active. Some features may be temporarily unavailable.</div>}
      <div className="nav-wrap">
        <Link to="/" className="brand"><span className="brand-mark"><BookOpen size={19} /></span><span>Student Performance Prediction <small>USING MACHINE LEARNING</small></span></Link>
        <button className="mobile-menu" aria-label="Toggle navigation" onClick={() => setMenu(!menu)}>{menu ? <X /> : <Menu />}</button>
        <nav className={`main-nav ${menu ? "open" : ""}`} aria-label="Main navigation">
          {links.map(([label, path]) => <NavLink key={path} to={path} onClick={() => setMenu(false)}>{label}</NavLink>)}
          {user && <NavLink to="/predict" className="predict-nav" onClick={() => setMenu(false)}>Predict</NavLink>}
          {!user && <NavLink className="mobile-auth" to="/login" onClick={() => setMenu(false)}>Log in</NavLink>}
          {!user && registrationsAllowed && <NavLink className="mobile-auth" to="/register" onClick={() => setMenu(false)}>Create account</NavLink>}
        </nav>
        <div className="nav-actions">
          <button className="icon-btn theme-toggle" aria-label="Toggle dark mode" onClick={toggleTheme}>{dark ? <Sun size={18} /> : <Moon size={18} />}</button>
          {user ? <div className={`user-menu ${userMenu ? "user-menu-open" : ""}`}><button className="user-chip" onClick={() => setUserMenu(!userMenu)} aria-expanded={userMenu}><span className="avatar">{user.name?.slice(0, 1).toUpperCase() ?? "U"}</span><span className="user-name">{user.name}</span><ChevronDown size={14} /></button>
            <div className="dropdown">
              {user.role === "admin" && <Link to="/admin">Admin dashboard</Link>}
              <Link to="/profile"><UserRound size={15} /> Profile</Link><Link to="/history">My predictions</Link>
              <button onClick={() => void signOut()}>Sign out</button>
            </div></div> : <><Link className="login-link" to="/login">Log in</Link>{registrationsAllowed&&<Link className="button button-small" to="/register">Create account</Link>}</>}
        </div>
      </div>
      {user?.role === "admin" && <div className="admin-strip">Administrator access <span>•</span> You have full project management permissions</div>}
    </header>
    <main><Outlet /></main>
    <Footer />
  </div>;
}

export function Footer() {
  return <footer className="footer">
    <div className="footer-main">
      <div className="footer-brand"><div className="brand"><span className="brand-mark"><BookOpen size={19} /></span><span>Student Performance Prediction<small>USING MACHINE LEARNING</small></span></div><p>A B.Tech minor project exploring responsible machine learning for educational data.</p></div>
      <div><h4>Project</h4><Link to="/about">About</Link><Link to="/methodology">Methodology</Link><Link to="/references">References</Link></div>
      <div><h4>Explore</h4><Link to="/dataset">Dataset</Link><Link to="/eda">Exploratory analysis</Link><Link to="/results">Results</Link></div>
      <div><h4>Academic details</h4><p>Jagannath University, Jaipur<br />Department of Computer Science<br />Session 2023–27</p><p>Chhotu Kumar · 0201230130<br />Guide: Dr. Rishi Kumar Sharma<br />Coordinator: Prof. (Dr.) Om Prakash Sharma</p></div>
    </div>
    <div className="footer-bottom"><span>© 2026 Student Performance Prediction · B.Tech CSE</span><span>Dataset: UCI Student Performance · CC BY 4.0 · DOI 10.24432/C5TG7T</span></div>
  </footer>;
}

export function PageHeader({ eyebrow, title, description }: { eyebrow: string; title: string; description: string }) {
  return <div className="page-header"><span className="eyebrow">{eyebrow}</span><h1>{title}</h1><p>{description}</p></div>;
}
export function SectionTitle({ title, note }: { title: string; note?: string }) {
  return <div className="section-title"><h2>{title}</h2>{note && <span>{note}</span>}</div>;
}
