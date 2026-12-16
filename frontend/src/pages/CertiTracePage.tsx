import { useEffect, useState, type FormEvent } from "react";
import { api, ApiError } from "../api/client";
import type { Certification, ManufacturerDetail, ManufacturerMatch } from "../api/types";
import { Alert, Badge, Card, Empty, ErrorText, Field, Icon, Loading, SectionHeading } from "../components/ui";

export function CertiTracePage() {
  const [query, setQuery] = useState("");
  const [identifier, setIdentifier] = useState("");
  const [category, setCategory] = useState("");
  const [recordStatus, setRecordStatus] = useState("");
  const [matches, setMatches] = useState<ManufacturerMatch[]>([]);
  const [certifications, setCertifications] = useState<Certification[]>([]);
  const [detail, setDetail] = useState<ManufacturerDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [detailError, setDetailError] = useState("");

  const search = async (event?: FormEvent) => {
    event?.preventDefault();
    setLoading(true); setError(""); setDetail(null);
    try {
      const [manufacturerResult, certificationResult] = await Promise.all([
        api.manufacturers(query),
        api.certifications({ identifier, category, record_status: recordStatus }),
      ]);
      setMatches(manufacturerResult.data);
      setCertifications(certificationResult.data);
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "Unable to load certification records.");
      setMatches([]); setCertifications([]);
    } finally { setLoading(false); }
  };

  useEffect(() => { void search(); }, []);

  const openDetail = async (id: string) => {
    setDetailError("");
    try { const response = await api.manufacturer(id); setDetail(response.data); }
    catch (reason) { setDetailError(reason instanceof Error ? reason.message : "Could not load manufacturer detail."); }
  };

  return <div className="page-stack">
    <SectionHeading eyebrow="CERTIFICATION DISCOVERY" title="CertiTrace" detail="Search loaded manufacturer records and review certification context, match ambiguity, and provenance." />
    <Alert>Results reflect only the records loaded in this workspace. CM/L and CRS R-numbers identify certification records; they do not identify individual physical products.</Alert>
    <Card className="filter-card"><form className="filter-form certi-filter" onSubmit={search}>
      <Field label="Manufacturer name"><div className="input-with-icon"><Icon name="search" size={17} /><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search a loaded manufacturer" maxLength={200} /></div></Field>
      <Field label="Certification identifier"><input value={identifier} onChange={(event) => setIdentifier(event.target.value)} placeholder="CM/L-… or R-…" /></Field>
      <Field label="Scheme"><select value={category} onChange={(event) => setCategory(event.target.value)}><option value="">All schemes</option><option value="cml">CM/L</option><option value="crs">CRS R-number</option><option value="management_system">Management system</option></select></Field>
      <Field label="Record context"><select value={recordStatus} onChange={(event) => setRecordStatus(event.target.value)}><option value="">All contexts</option><option value="current">Current in dataset</option><option value="historical">Historical</option><option value="unknown">Unknown</option><option value="unverified">Unverified</option></select></Field>
      <button className="button button-primary filter-submit" type="submit"><Icon name="search" size={16} /> Search</button>
    </form></Card>

    {error && <ErrorText message={error} />}
    {loading ? <Loading label="Searching loaded records" /> : <>
      <div className="section-heading compact-heading"><div><h2>Manufacturer matches <span className="count-chip">{matches.length}</span></h2><p>Name confidence describes text matching only.</p></div></div>
      {matches.length === 0 ? <Empty title="No manufacturer matches" detail="Try a broader name. An empty result does not confirm the absence of a BIS record." /> : <Card className="table-card"><div className="table-scroll"><table><thead><tr><th>Manufacturer</th><th>Location</th><th>Name match</th><th>Loaded records</th><th></th></tr></thead><tbody>
        {matches.map((row) => <tr key={row.manufacturer.manufacturer_id}>
          <td><div className="primary-cell">{row.manufacturer.legal_name}<span>{row.manufacturer.manufacturer_id}</span></div></td>
          <td>{row.manufacturer.city}, {row.manufacturer.state}</td>
          <td>{row.ambiguous ? <Badge tone="warning">Ambiguous name</Badge> : row.confidence === null ? <span className="muted-small">Not scored</span> : <span className="confidence-value">{Math.round(row.confidence * 100)}% <span>name similarity</span></span>}<span className="cell-note">{row.match_explanation}</span></td>
          <td>{row.manufacturer.certification_count}</td>
          <td><button className="text-button" onClick={() => void openDetail(row.manufacturer.manufacturer_id)}>View record <Icon name="arrow" size={14} /></button></td>
        </tr>)}
      </tbody></table></div></Card>}

      {detailError && <ErrorText message={detailError} />}
      {detail && <Card className="detail-panel"><div className="card-title-row"><div><div className="eyebrow">MANUFACTURER RECORD</div><h3>{detail.manufacturer.legal_name}</h3><p>{detail.manufacturer.city}, {detail.manufacturer.state} · {detail.manufacturer.manufacturer_id}</p></div><button className="icon-button" aria-label="Close manufacturer details" onClick={() => setDetail(null)}><Icon name="close" /></button></div>
        {detail.name_collision.ambiguous && <Alert tone="info">{detail.name_collision.explanation} Resolve by location or certification ID.</Alert>}
        <CertificationTable rows={detail.certifications} />
        {detail.certifications.length === 0 && <Empty title="No loaded certifications" detail="No certification records are attached to this manufacturer in the current dataset." />}
      </Card>}

      <div className="section-heading compact-heading cert-list-heading"><div><h2>Certification records <span className="count-chip">{certifications.length}</span></h2><p>Lifecycle values appear only when the stored record states them.</p></div></div>
      {certifications.length === 0 ? <Empty title="No certification records match" detail="Adjust the filters or inspect manufacturer search results above." /> : <Card className="table-card"><CertificationTable rows={certifications} /></Card>}
    </>}
  </div>;
}

function CertificationTable({ rows }: { rows: Certification[] }) {
  return <div className="table-scroll"><table><thead><tr><th>Identifier</th><th>Scheme</th><th>Dataset context</th><th>Scope</th><th>Provenance</th></tr></thead><tbody>
    {rows.map((record) => <tr key={record.certification_id}>
      <td><div className="primary-cell">{record.identifier}<span>{record.certification_id}</span></div></td>
      <td><Badge tone="neutral">{record.category.replaceAll("_", " ")}</Badge></td>
      <td><Badge tone={record.record_status === "current" ? "positive" : record.record_status === "historical" ? "warning" : "neutral"}>{record.record_status}</Badge><span className="cell-note">Lifecycle: {record.lifecycle_status ?? "Not stated"}</span></td>
      <td>{record.product_or_scope ?? record.scope ?? <span className="muted-small">Not supplied</span>}</td>
      <td><div className="provenance-cell"><Badge tone="demo">{record.provenance.classification.replaceAll("_", " ")}</Badge><span>{record.provenance.note}</span>{record.provenance.source_url && <a href={record.provenance.source_url} target="_blank" rel="noreferrer">Source <Icon name="external" size={12} /></a>}</div></td>
    </tr>)}
  </tbody></table></div>;
}
