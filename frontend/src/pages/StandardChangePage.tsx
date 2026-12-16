import { useEffect, useState, type FormEvent } from "react";
import { api, ApiError } from "../api/client";
import type { Dashboard, Standard, StandardChange, StandardCompare } from "../api/types";
import { Alert, Badge, Card, Empty, ErrorText, Field, Icon, Loading, SectionHeading } from "../components/ui";

export function StandardChangePage() {
  const [catalog, setCatalog] = useState<Standard[]>([]);
  const [documents, setDocuments] = useState<Dashboard["documents"]>([]);
  const [sourceMode, setSourceMode] = useState<"workspace" | "files">("workspace");
  const [docA, setDocA] = useState("");
  const [docB, setDocB] = useState("");
  const [fileA, setFileA] = useState<File | null>(null);
  const [fileB, setFileB] = useState<File | null>(null);
  const [explain, setExplain] = useState(false);
  const [result, setResult] = useState<StandardCompare | null>(null);
  const [showUnchanged, setShowUnchanged] = useState(false);
  const [loading, setLoading] = useState(true);
  const [comparing, setComparing] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    Promise.all([api.standards(), api.dashboard()]).then(([standardResult, dashboardResult]) => {
      if (!active) return;
      const items = standardResult.data;
      const docs = dashboardResult.data.documents;
      setCatalog(items); setDocuments(docs);
      if (docs.length) { setDocA(docs[0].document_id); setDocB(docs[1]?.document_id ?? docs[0].document_id); }
    }).catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "Could not load standard metadata."))
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, []);

  const compare = async (event: FormEvent) => {
    event.preventDefault(); setError(""); setResult(null);
    if (sourceMode === "files" && (!fileA || !fileB)) { setError("Choose both documents before comparing."); return; }
    if (sourceMode === "workspace" && (!docA || !docB)) { setError("Choose two documents from the workspace."); return; }
    setComparing(true);
    try {
      const response = sourceMode === "workspace"
        ? await api.compareStandards({ document_id_a: docA, document_id_b: docB, explain_implications: explain })
        : await api.compareStandardFiles(fileA!, fileB!, explain);
      setResult(response.data);
    } catch (reason) { setError(reason instanceof ApiError ? reason.message : "The documents could not be compared."); }
    finally { setComparing(false); }
  };

  const differences = result?.changes.filter((item) => showUnchanged || item.change_type !== "unchanged") ?? [];
  if (loading) return <Loading label="Loading the standards catalog and available documents" />;

  return <div className="page-stack">
    <SectionHeading eyebrow="EDITION COMPARISON" title="StandardChange" detail="Compare supplied text or the workspace's illustrative documents. Review extraction limits before drawing conclusions." />
    <Alert>BIS standards may be copyrighted. Compare only documents you are entitled to use. This textual comparison is not a current-status check or an official compliance determination.</Alert>

    <Card className="catalog-card"><div className="card-title-row"><div><div className="eyebrow">SOURCED CATALOG METADATA</div><h3>Standards reference</h3><p>Catalog metadata is separate from the illustrative comparison corpus.</p></div><Badge tone="source">Agent A source</Badge></div>
      {catalog.length === 0 ? <Empty title="No standard metadata available" detail="The API returned an empty standards catalog." /> : <div className="standard-metadata-grid">{catalog.map((item) => <div className="standard-metadata" key={item.standard_id}><span className="standard-code">{item.designation}</span><strong>{item.title ?? "Title not supplied"}</strong><div className="standard-source-line"><span>Status: {item.status ?? "Unknown / not supplied"}</span><span>{item.synthetic ? <Badge tone="demo">Synthetic</Badge> : <Badge tone="source">Sourced metadata</Badge>}</span></div><a href={item.source.url} target="_blank" rel="noreferrer">{item.source.publisher} · evidence source <Icon name="external" size={13} /></a><small>Retrieved {formatDate(item.source.retrieved_at)}. Source metadata does not prove current status.</small></div>)}</div>}
    </Card>

    <Card className="compare-form-card"><div className="card-title-row"><div><div className="eyebrow">COMPARE DOCUMENTS</div><h3>Choose two editions</h3><p>Results are based only on the selected text; missing text remains unknown.</p></div><Icon name="compare" size={22} /></div>
      <div className="segmented-tabs" role="tablist" aria-label="Document source"><button role="tab" aria-selected={sourceMode === "workspace"} className={sourceMode === "workspace" ? "segment-active" : ""} onClick={() => setSourceMode("workspace")}>Workspace documents</button><button role="tab" aria-selected={sourceMode === "files"} className={sourceMode === "files" ? "segment-active" : ""} onClick={() => setSourceMode("files")}>Upload documents</button></div>
      <form onSubmit={compare} className="compare-form">
        {sourceMode === "workspace" ? <div className="compare-select-grid"><Field label="Earlier document"><select value={docA} onChange={(event) => setDocA(event.target.value)}><option value="">Select a document</option>{documents.map((doc) => <option key={doc.document_id} value={doc.document_id}>{doc.name} · {doc.edition} ({doc.classification.replaceAll("_", " ")})</option>)}</select></Field><span className="compare-vs">VS</span><Field label="Later document"><select value={docB} onChange={(event) => setDocB(event.target.value)}><option value="">Select a document</option>{documents.map((doc) => <option key={doc.document_id} value={doc.document_id}>{doc.name} · {doc.edition} ({doc.classification.replaceAll("_", " ")})</option>)}</select></Field></div> : <div className="compare-select-grid file-select-grid"><FileChooser label="Document A" file={fileA} onChange={setFileA} /><span className="compare-vs">VS</span><FileChooser label="Document B" file={fileB} onChange={setFileB} /></div>}
        <div className="compare-actions"><label className="checkbox-line"><input type="checkbox" checked={explain} onChange={(event) => setExplain(event.target.checked)} /><span>Request an impact explanation</span><small>Interpretation is labelled separately; local mode uses a mock provider.</small></label><button className="button button-primary" disabled={comparing}>{comparing ? "Comparing documents…" : "Compare editions"}<Icon name="arrow" size={16} /></button></div>
      </form>
      {error && <ErrorText message={error} />}
    </Card>

    {comparing && <Loading label="Extracting and comparing clause text" />}
    {result && <section className="page-stack result-stack">
      <SectionHeading eyebrow="COMPARISON RESULTS" title={`${result.document_a.label} and ${result.document_b.label}`} detail={`${result.document_a.clause_count} and ${result.document_b.clause_count} clauses extracted`} action={<Badge tone={result.confidence === "high" ? "positive" : "warning"}>{result.confidence} extraction confidence</Badge>} />
      <div className="change-summary">{(["added", "removed", "modified", "unchanged"] as const).map((kind) => <Card key={kind} className={`change-stat change-stat-${kind}`}><span>{kind}</span><strong>{result.summary[kind]}</strong></Card>)}</div>
      <Card className="table-card change-table-card"><div className="change-toolbar"><div><h3>Clause changes</h3><p>Text comparison, not legal interpretation.</p></div><label className="checkbox-compact"><input type="checkbox" checked={showUnchanged} onChange={(event) => setShowUnchanged(event.target.checked)} />Show unchanged</label></div><div className="table-scroll"><table><thead><tr><th>Clause</th><th>Change</th><th>{result.document_a.label}</th><th>{result.document_b.label}</th></tr></thead><tbody>
        {differences.map((change) => <ChangeRow key={change.clause_id} change={change} />)}
      </tbody></table>{differences.length === 0 && <Empty title="No differences to display" detail="Only unchanged clauses were found. Turn on “Show unchanged” to inspect them." />}</div></Card>
      {result.extraction_warnings.length > 0 && <Card className="warning-list-card"><div className="eyebrow">EXTRACTION WARNINGS</div><h3>Review before relying on this comparison</h3><ul>{result.extraction_warnings.map((warning, index) => <li key={index}>{warning}</li>)}</ul>{result.confidence_limitations.map((limitation) => <p className="fine-print" key={limitation}>{limitation}</p>)}</Card>}
      {result.implications && <Card className="interpretation-card"><div className="interpretation-label"><Icon name="spark" size={16} /> SEPARATE INTERPRETATION · {explain ? "PROVIDER OUTPUT" : "MOCK OUTPUT"}</div><p>{result.implications}</p><small>{result.copyright_notice}</small></Card>}
      <p className="fine-print">{result.copyright_notice}</p>
    </section>}
  </div>;
}

function FileChooser({ label, file, onChange }: { label: string; file: File | null; onChange: (file: File | null) => void }) {
  return <label className="file-chooser"><span>{label}</span><input type="file" accept=".txt,.md,.pdf,text/plain,text/markdown,application/pdf" onChange={(event) => onChange(event.target.files?.[0] ?? null)} /><small><Icon name="file" size={16} />{file?.name ?? "Choose a text, Markdown or PDF file"}</small></label>;
}

function ChangeRow({ change }: { change: StandardChange }) {
  const tone = change.change_type === "added" ? "positive" : change.change_type === "removed" ? "danger" : change.change_type === "modified" ? "warning" : "neutral";
  return <tr><td><strong>{change.clause_id}</strong></td><td><Badge tone={tone}>{change.change_type}</Badge><span className="cell-note">Pages {change.page_a ?? "—"} → {change.page_b ?? "—"}</span></td><td><div className={change.change_type === "removed" ? "diff-text diff-removed" : "diff-text"}>{change.title_a && <strong>{change.title_a}</strong>}{change.text_a ?? <span className="muted-small">No corresponding clause</span>}</div></td><td><div className={change.change_type === "added" ? "diff-text diff-added" : "diff-text"}>{change.title_b && <strong>{change.title_b}</strong>}{change.text_b ?? <span className="muted-small">No corresponding clause</span>}</div></td></tr>;
}

function formatDate(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : new Intl.DateTimeFormat(undefined, { dateStyle: "medium" }).format(date);
}
