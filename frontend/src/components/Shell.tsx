import { useEffect, useState, type ReactNode } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { DemoBanner, useWorkspaceGuard, WorkspaceSwitch } from "./Workspace";
import { useQuery } from "@tanstack/react-query";
import { Menu, Moon, PanelLeftClose, PanelLeftOpen, Sun, UserRound } from "lucide-react";
import { api, type Me } from "../lib/api";
import { CURRENT_PHASE, MODULES } from "../lib/modules";
import { Logo } from "./ui";
import { DataMesh } from "./DataMesh";
import { GuidedDemoButton } from "./GuidedDemo";

function useTheme(): [string, () => void] {
  const [theme, setTheme] = useState(() => {
    try { return localStorage.getItem("sf-theme") ?? "light"; } catch { return "light"; }
  });
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem("sf-theme", theme); } catch { /* storage unavailable */ }
  }, [theme]);
  return [theme, () => setTheme((t) => (t === "dark" ? "light" : "dark"))];
}

export function Shell({ children }: { children: ReactNode }) {
  const [theme, toggleTheme] = useTheme();
  // narrow windows (laptops with a side panel, projectors) start with the icon rail; the user's choice wins afterwards
  const narrow = () => typeof window !== "undefined" && window.matchMedia("(max-width: 1100px)").matches;
  const [collapsed, setCollapsed] = useState(narrow);
  const calm = useLocation().pathname !== "/";            // continuous ambient motion belongs to the Overview only
  useEffect(() => {
    const mq = window.matchMedia("(max-width: 1100px)");
    const on = (e: MediaQueryListEvent) => setCollapsed(e.matches);
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);
  const [navOpen, setNavOpen] = useState(false);
  const me = useQuery({ queryKey: ["me"], queryFn: () => api.get<Me>("/api/me") });
  useWorkspaceGuard();
  const isAdmin = me.data?.roles.includes("admin");
  const groups = ["Overview", "Build", "Deliver", "Activate and govern"] as const;

  return (
    <>
    <DataMesh />
    <div className={`shell${collapsed ? " collapsed" : ""}${navOpen ? " nav-open" : ""}${calm ? " calm" : ""}`}>
      <a className="skip-link" href="#main">Skip to content</a>
      <header className="topbar">
        <button aria-label="Open navigation" onClick={() => setNavOpen((o) => !o)} className="btn ghost icon-btn nav-toggle"><Menu size={18} /></button>
        <div className="brand">
          <Logo />
          <div>
            <div className="brand-name">SEMANTIC <b>FORGE</b></div>
            <div className="brand-sub">AI Data Product Studio</div>
          </div>
        </div>
        <div className="tagline">
          <span>Transform enterprise data into business knowledge.</span>
          <span className="steps">Discover · Understand · Connect · Govern · Activate</span>
        </div>
        <div className="spacer" />
        <WorkspaceSwitch />
        {me.data?.mode === "demo" && (
          <span className="badge warn" title="This deployment runs with SF_MODE=demo: relaxed sign-in and a generated key. Use SF_MODE=enterprise for production.">
            <span className="dot" /> Trial deployment
          </span>
        )}
        <GuidedDemoButton />
        <button className="btn ghost icon-btn" onClick={toggleTheme} aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}>
          {theme === "dark" ? <Sun size={18} /> : <Moon size={18} />}
        </button>
        {me.data && (
          <span className="row" style={{ gap: 8 }} title={Object.values(me.data.role_labels).join(", ")}>
            <UserRound size={18} aria-hidden />
            <span style={{ fontWeight: 550, whiteSpace: "nowrap" }}>{me.data.username}</span>
            <span className="faint" style={{ fontSize: 12, whiteSpace: "nowrap", maxWidth: 170, overflow: "hidden", textOverflow: "ellipsis" }}>{me.data.roles.filter((r) => r !== "consumer").join(" · ") || "consumer"}</span>
          </span>
        )}
        <PoweredBy />
      </header>
      <nav className="sidebar" aria-label="Modules">
        {groups.map((g) => (
          <div key={g}>
            <div className="nav-group"><span>{g}</span></div>
            {MODULES.filter((m) => m.group === g && (!m.role || isAdmin)).map((m) => {
              const Icon = m.icon;
              return (
                <NavLink key={m.path} to={m.path} end={m.path === "/"} className={({ isActive }) => `nav-link${isActive ? " active" : ""}`}
                  title={collapsed ? m.label : undefined} onClick={() => setNavOpen(false)}>
                  <Icon size={18} aria-hidden />
                  <span className="nav-label">{m.label}</span>
                  {m.phase > CURRENT_PHASE && <span className="soon">planned</span>}
                </NavLink>
              );
            })}
          </div>
        ))}
        <div className="spacer" />
        <button className="btn ghost" onClick={() => setCollapsed((c) => !c)} aria-label={collapsed ? "Expand navigation" : "Collapse navigation"} style={{ justifyContent: collapsed ? "center" : "flex-start" }}>
          {collapsed ? <PanelLeftOpen size={18} /> : <><PanelLeftClose size={18} /><span className="nav-label">Collapse</span></>}
        </button>
      </nav>
      <main className="main" id="main" tabIndex={-1}>
        <DemoBanner />
        {me.data?.first_admin && <FirstAdminNotice />}
        {children}
      </main>
    </div>
    </>
  );
}

/** "Powered by Cloudera". Drop the official wordmark at frontend/public/brand/cloudera-wordmark.svg
 *  and it is used; otherwise the name is set in type. */
function PoweredBy() {
  const [logo, setLogo] = useState(true);
  return (
    <div className="powered" aria-label="Powered by Cloudera">
      <span>Powered by</span>
      {logo ? <img src="/brand/cloudera-wordmark.svg" alt="Cloudera" height={16} onError={() => setLogo(false)} /> : <b>CLOUDERA</b>}
    </div>
  );
}

/** Shown to the person who became administrator by signing in first, until they dismiss it. */
function FirstAdminNotice() {
  const [hidden, setHidden] = useState(() => { try { return localStorage.getItem("sf-first-admin-ack") === "1"; } catch { return false; } });
  if (hidden) return null;
  return (
    <div className="notice info first-admin" role="status">
      <b>You're the administrator.</b> You were the first to sign in and no administrator was configured, so Semantic Forge made you one.
      Grant roles to your team under Admin and settings → Roles.
      <button className="btn sm ghost" onClick={() => { setHidden(true); try { localStorage.setItem("sf-first-admin-ack", "1"); } catch { /* storage unavailable */ } }}>Got it</button>
    </div>
  );
}
