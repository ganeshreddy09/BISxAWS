import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { Dashboard, Health } from "../api/types";
import type { PageId } from "../components/AppShell";
import { Alert, Badge, Card, Empty, Icon, Loading } from "../components/ui";

const moduleCards: Array<{ id: PageId; name: string; icon: string; description: string; verb: string }> = [
  { id: "certitrace", name: "CertiTrace", icon: "search", description: "Explore loaded manufacturer and certification records with clear provenance.", verb: "Search records" },
  { id: "bulk-verify", name: "BulkVerify", icon: "upload", description: "Check a CSV against the current demo dataset and export the row outcomes.", verb: "Verify a file" },
  { id: "standard-change", name: "StandardChange", icon: "compare", description: "Compare document editions and review clause level changes and extraction limits.", verb: "Compare editions" },
  { id: "compliance", name: "Compliance Navigator", icon: "spark", description: "Ask a question against indexed passages and inspect the supporting citations.", verb: "Ask a question" },
  { id: "trust-ledger", name: "TrustLedger", icon: "clock", description: "Review a dated timeline while keeping event linkage and status context explicit.", verb: "View timeline" },
];

export function DashboardPage({ onNavigate }: { onNavigate: (page: PageId) => void }) {
  const [dashboard, setDashboard] = useState<Dashboard | null>(null);
  const [health, setHealth] = useState<Health | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    Promise.all([api.dashboard(), api.health()]).then(([dashboardResult, healthResult]) => {
      if (!active) return;
      setDashboard(dashboardResult.data);
      setHealth(healthResult.data);
    }).catch((reason: unknown) => {
      if (active) setError(reason instanceof Error ? reason.message : "Could not load dashboard data.");
    }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, []);

  if (loading) return <Loading label="Loading the BIS Nexus overview" />;

  return <div className="page-stack">
    <section className="hero-panel">
      <div className="hero-copy">
        <div className="hero-kicker"><span className="hero-kicker-line" /> REGULATORY INTELLIGENCE, WITH CONTEXT</div>
        <h1>Standards are complex.<br /><span>Clarity should not be.</span></h1>
        <p>Explore certification records, compare supplied documents, and trace every answer back to its evidence.</p>
        <button className="button button-primary hero-button" onClick={() => onNavigate("certitrace")}>Explore the workspace <Icon name="arrow" size={16} /></button>
      </div>
      <div className="hero-art" aria-hidden="true">
        <div className="orbit orbit-one" /><div className="orbit orbit-two" /><div className="orbit orbit-three" />
        <div className="orbit-core"><span className="core-sun" /><span className="core-ring" /><span className="core-caption">EVIDENCE<br />IN CONTEXT</span></div>
        <span className="orbit-node node-one" /><span className="orbit-node node-two" /><span className="orbit-node node-three" />
        <span className="orbit-label label-one">SOURCE</span><span className="orbit-label label-two">STATUS</span><span className="orbit-label label-three">TRACE</span>
      </div>
      <div className="hero-bottom"><span>From Indian Standards to Intelligent Compliance.</span><span className="hero-bottom-mark">BIS NEXUS <b>·</b> 2026</span></div>
    </section>

    {error && <Alert tone="error">{error}</Alert>}
    {dashboard && <>
      <div className="section-heading dashboard-section-heading"><div><div className="eyebrow">YOUR DATASET AT A GLANCE</div><h2>Workspace overview</h2><p>A view of what is loaded here, with the source context kept visible.</p></div><Badge tone="demo">SYNTHETIC DATASET</Badge></div>
      <div className="stat-grid">
        <StatCard label="Manufacturers" value={dashboard.counts.manufacturers} icon="search" note="Loaded demo records" />
        <StatCard label="Certifications" value={dashboard.counts.certifications} icon="check" note="Not official verification" />
        <StatCard label="Standards metadata" value={dashboard.counts.standards} icon="file" note="Catalog metadata only" />
        <StatCard label="Timeline events" value={dashboard.counts.trust_events} icon="clock" note="Synthetic event fixtures" />
      </div>

      <div className="section-heading modules-heading"><div><div className="eyebrow">FIVE CONNECTED WORKFLOWS</div><h2>Choose a module</h2></div><span className="muted-small">Each result remains tied to its evidence</span></div>
      <div className="module-grid">
        {moduleCards.map((module, index) => <button key={module.id} className={`module-card module-card-${index + 1}`} onClick={() => onNavigate(module.id)}>
          <span className="module-icon"><Icon name={module.icon} size={20} /></span><span className="module-index">0{index + 1}</span>
          <strong>{module.name}</strong><span className="module-description">{module.description}</span><span className="module-link">{module.verb}<Icon name="arrow" size={15} /></span>
        </button>)}
      </div>

      <div className="dashboard-lower">
        <Card className="dataset-card"><div className="card-title-row"><div><div className="eyebrow">DATA PROVENANCE</div><h3>What powers this workspace</h3></div><span className="dataset-seal"><Icon name="check" size={16} /> DISCLOSED</span></div>
          <div className="dataset-id">{dashboard.dataset.dataset_id}</div><p className="dataset-copy">{dashboard.dataset.limitation}</p>
          <div className="dataset-metadata"><span><b>Environment</b>{health?.mode ?? "local"}</span><span><b>AI provider</b>{health?.ai_provider ?? "mock"}</span><span><b>Data backend</b>{health?.data_backend ?? "memory"}</span></div>
        </Card>
        <Card className="limitations-card"><div className="eyebrow">IMPORTANT CONTEXT</div><h3>Read every result in context</h3>
          <ul className="limitation-list">{(dashboard.limitations ?? []).slice(0, 4).map((item) => <li key={item}><span className="limitation-bullet" />{item}</li>)}</ul>
        </Card>
      </div>
    </>}
    {!dashboard && !loading && !error && <Empty title="No dashboard data" detail="The API returned no dashboard record." />}
  </div>;
}

function StatCard({ label, value, icon, note }: { label: string; value: number; icon: string; note: string }) {
  return <Card className="stat-card"><span className="stat-icon"><Icon name={icon} size={18} /></span><span className="stat-label">{label}</span><strong className="stat-value">{value.toLocaleString()}</strong><span className="stat-note">{note}</span></Card>;
}
