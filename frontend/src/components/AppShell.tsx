import type { ReactNode } from "react";
import { useEffect, useState } from "react";
import { api } from "../api/client";
import { Icon } from "./ui";

export type PageId = "overview" | "certitrace" | "bulk-verify" | "standard-change" | "compliance" | "trust-ledger";

const navigation: Array<{ id: PageId; label: string; short: string; icon: string }> = [
  { id: "overview", label: "Overview", short: "Overview", icon: "grid" },
  { id: "certitrace", label: "CertiTrace", short: "Trace", icon: "search" },
  { id: "bulk-verify", label: "BulkVerify", short: "Verify", icon: "upload" },
  { id: "standard-change", label: "StandardChange", short: "Compare", icon: "compare" },
  { id: "compliance", label: "Compliance Navigator", short: "Navigator", icon: "spark" },
  { id: "trust-ledger", label: "TrustLedger", short: "Ledger", icon: "clock" },
];

export function AppShell({ page, onNavigate, children }: { page: PageId; onNavigate: (page: PageId) => void; children: ReactNode }) {
  const [online, setOnline] = useState<boolean | null>(null);
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    let active = true;
    const check = async () => {
      try {
        await api.health();
        if (active) setOnline(true);
      } catch { if (active) setOnline(false); }
    };
    void check();
    const timer = window.setInterval(check, 30_000);
    return () => { active = false; window.clearInterval(timer); };
  }, []);

  const activeItem = navigation.find((item) => item.id === page) ?? navigation[0];
  const select = (nextPage: PageId) => { onNavigate(nextPage); setMobileOpen(false); };

  return <div className="app-shell">
    <aside className={`sidebar ${mobileOpen ? "sidebar-open" : ""}`}>
      <a className="brand" href="#overview" onClick={() => select("overview")} aria-label="BIS Nexus overview">
        <span className="brand-mark"><span /></span>
        <span className="brand-name">BIS <b>NEXUS</b><small>STANDARDS INTELLIGENCE</small></span>
      </a>
      <div className="workspace-label">WORKSPACE</div>
      <nav className="primary-nav" aria-label="Main navigation">
        {navigation.map((item) => <button key={item.id} className={`nav-item ${page === item.id ? "nav-active" : ""}`} onClick={() => select(item.id)} aria-current={page === item.id ? "page" : undefined}>
          <Icon name={item.icon} size={18} /><span>{item.label}</span>{page === item.id && <span className="nav-indicator" />}
        </button>)}
      </nav>
      <div className="sidebar-bottom">
        <div className="sidebar-rule" />
        <div className="sidebar-note"><span className="sidebar-note-mark">i</span><div><strong>Evidence first</strong><span>Every result carries its context and limits.</span></div></div>
        <div className="sidebar-version">BIS NEXUS <span>v0.1 · MVP</span></div>
      </div>
    </aside>
    {mobileOpen && <button className="scrim" onClick={() => setMobileOpen(false)} aria-label="Close navigation" />}
    <div className="main-frame">
      <header className="topbar">
        <button className="mobile-menu icon-button" aria-label="Open navigation" onClick={() => setMobileOpen(true)}><Icon name="menu" /></button>
        <div className="breadcrumbs"><span>Workspace</span><span className="crumb-separator">/</span><strong>{activeItem.label}</strong></div>
        <div className="topbar-right">
          <div className={`connection-pill ${online === true ? "connection-online" : online === false ? "connection-offline" : ""}`}><span className="connection-dot" />{online === true ? "API connected" : online === false ? "API offline" : "Checking API"}</div>
          <span className="topbar-divider" />
          <span className="environment-tag"><span />LOCAL DEMO</span>
        </div>
      </header>
      <main id="main-content" className="main-content">
        <div className="demo-ribbon"><span className="demo-ribbon-dot" /> DEMONSTRATION WORKSPACE <span className="demo-ribbon-copy">Synthetic records · Not live BIS data</span></div>
        {children}
        <footer className="page-footer"><span>BIS Nexus is an independent product and is not an official BIS service.</span><span>From Indian Standards to Intelligent Compliance.</span></footer>
      </main>
    </div>
  </div>;
}

export const pageTitles = Object.fromEntries(navigation.map(({ id, label }) => [id, label])) as Record<PageId, string>;
