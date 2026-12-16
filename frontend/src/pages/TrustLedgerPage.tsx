import { useEffect, useState } from "react";
import { api, ApiError } from "../api/client";
import type { TrustEvent } from "../api/types";
import { Alert, Badge, Card, Empty, ErrorText, Field, Icon, Loading, SectionHeading } from "../components/ui";

export function TrustLedgerPage() {
  const [eventType, setEventType] = useState("");
  const [timeContext, setTimeContext] = useState("");
  const [linkStatus, setLinkStatus] = useState("");
  const [events, setEvents] = useState<TrustEvent[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = async () => {
    setLoading(true); setError("");
    try { setEvents((await api.trustLedger({ event_type: eventType, event_time_context: timeContext, link_status: linkStatus })).data); }
    catch (reason) { setError(reason instanceof ApiError ? reason.message : "Could not load the event timeline."); setEvents([]); }
    finally { setLoading(false); }
  };

  useEffect(() => { void load(); }, [eventType, timeContext, linkStatus]);

  return <div className="page-stack">
    <SectionHeading eyebrow="SOURCE-AWARE EVENT HISTORY" title="TrustLedger" detail="Review public-event records with dates, linkage explanations, and source availability visible." />
    <Alert>This local timeline contains synthetic demonstration events. A notice is not a current certification status, and an event is not linked to a manufacturer unless the returned record explicitly supports that link.</Alert>
    <Card className="filter-card"><div className="filter-form ledger-filter">
      <Field label="Event type"><select value={eventType} onChange={(event) => setEventType(event.target.value)}><option value="">All event types</option><option value="certification_granted">Certification granted</option><option value="certification_status_notice">Certification status notice</option><option value="publication">Publication</option><option value="enforcement_notice">Enforcement notice</option></select></Field>
      <Field label="Time context"><select value={timeContext} onChange={(event) => setTimeContext(event.target.value)}><option value="">All periods</option><option value="current">Current context</option><option value="historical">Historical</option></select></Field>
      <Field label="Manufacturer link"><select value={linkStatus} onChange={(event) => setLinkStatus(event.target.value)}><option value="">All links</option><option value="linked">Linked</option><option value="unlinked">Unlinked</option></select></Field>
      <div className="filter-result-count"><span>{events.length}</span> events</div>
    </div></Card>
    {error && <ErrorText message={error} />}
    {loading ? <Loading label="Loading source-aware events" /> : events.length === 0 ? <Empty title="No events match these filters" detail="Try a broader time or linkage filter. An empty timeline does not mean there were no notices." /> : <div className="timeline-list">{events.map((event) => <TimelineEvent key={event.event_id} event={event} />)}</div>}
    {!loading && <p className="fine-print timeline-footnote">Event dates and linkage reflect the loaded record. Historical events do not establish a manufacturer's current certification status.</p>}
  </div>;
}

function TimelineEvent({ event }: { event: TrustEvent }) {
  const linked = event.link_status === "linked" && Boolean(event.manufacturer_id);
  return <article className="timeline-item"><div className="timeline-rail"><span className={`timeline-dot ${event.event_time_context === "current" ? "timeline-dot-current" : ""}`} /><span className="timeline-line" /></div>
    <Card className="timeline-card"><div className="timeline-card-top"><div className="timeline-date"><Icon name="clock" size={14} />{formatDate(event.publication_date)}</div><div className="timeline-tags"><Badge tone={event.event_time_context === "current" ? "positive" : "neutral"}>{event.event_time_context} context</Badge><Badge tone={linked ? "source" : "warning"}>{linked ? "Manufacturer linked" : "Unlinked event"}</Badge></div></div>
      <div className="timeline-card-main"><div><h3>{event.title}</h3><p>{event.summary}</p></div><Badge tone="neutral">{event.event_type.replaceAll("_", " ")}</Badge></div>
      <div className="timeline-link-note"><span className={linked ? "link-indicator link-indicator-yes" : "link-indicator"} />{linked ? `Linked record: ${event.manufacturer_id}` : event.link_explanation || "No supported manufacturer association is present."}</div>
      <div className="timeline-source"><span><b>Record provenance</b> {event.provenance.classification.replaceAll("_", " ")}</span>{event.source_url ? <a href={event.source_url} target="_blank" rel="noreferrer">Open source <Icon name="external" size={13} /></a> : <span className="muted-small">Source URL not supplied</span>}</div>
      <p className="timeline-implication">{event.current_status_implication}</p>
    </Card>
  </article>;
}

function formatDate(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : new Intl.DateTimeFormat(undefined, { day: "2-digit", month: "short", year: "numeric" }).format(date);
}
