import { useState, type FormEvent } from "react";
import { api, ApiError } from "../api/client";
import type { BulkVerifyData, BulkVerifyResult } from "../api/types";
import { Alert, Badge, Card, Empty, ErrorText, Icon, Loading, SectionHeading } from "../components/ui";

const categories: Array<BulkVerifyResult["category"]> = ["matched", "unmatched", "ambiguous", "unknown", "duplicate"];

export function BulkVerifyPage() {
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<BulkVerifyData | null>(null);
  const [loading, setLoading] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [error, setError] = useState("");
  const [exportError, setExportError] = useState("");

  const submit = async (event: FormEvent) => {
    event.preventDefault(); setError(""); setResult(null);
    if (!file) { setError("Choose a CSV file to verify."); return; }
    setLoading(true);
    try { setResult((await api.bulkVerify(file)).data); }
    catch (reason) { setError(reason instanceof ApiError ? reason.message : "The CSV could not be checked."); }
    finally { setLoading(false); }
  };

  const exportCsv = async () => {
    if (!file) return;
    setExportError(""); setExporting(true);
    try {
      const blob = await api.exportBulkVerify(file);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url; link.download = "bulk-verify-results.csv"; link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1_000);
    } catch (reason) { setExportError(reason instanceof Error ? reason.message : "Export failed."); }
    finally { setExporting(false); }
  };

  return <div className="page-stack">
    <SectionHeading eyebrow="CSV IDENTIFIER CHECKS" title="BulkVerify" detail="Review each row against the records loaded by this backend and export the returned classifications." />
    <Alert>“Matched” means a record was found in the loaded dataset. An unmatched row is not evidence of fraud, non-compliance, or absence from an official BIS register.</Alert>

    <div className="bulk-layout">
      <Card className="upload-card"><div className="eyebrow">UPLOAD A FILE</div><h3>Check a CSV</h3><p>Use the backend's CSV contract. The required column is <code>identifier</code>.</p>
        <div className="accepted-fields"><span>REQUIRED</span><code>identifier</code><span>OPTIONAL</span><code>identifier_type</code><code>manufacturer_name</code><code>standard_ref</code></div>
        <form onSubmit={submit}>
          <label className="file-drop"><input type="file" accept=".csv,text/csv" onChange={(event) => { setFile(event.target.files?.[0] ?? null); setResult(null); setError(""); }} />
            <span className="file-drop-icon"><Icon name="upload" size={22} /></span><strong>{file?.name ?? "Choose a CSV file"}</strong><span>{file ? `${(file.size / 1024).toFixed(1)} KB · ready to check` : "Drop it here or browse from your device"}</span><small>CSV · up to 1 MiB by default</small>
          </label>
          <button className="button button-primary full-button" type="submit" disabled={loading || !file}>{loading ? "Checking rows…" : "Verify identifiers"}<Icon name="arrow" size={16} /></button>
        </form>
        {error && <ErrorText message={error} />}
      </Card>
      <Card className="outcome-guide"><div className="eyebrow">HOW TO READ RESULTS</div><h3>Five possible outcomes</h3><div className="outcome-list">
        <Outcome name="Matched" tone="positive" text="One loaded record uses this identifier." />
        <Outcome name="Unmatched" tone="warning" text="No loaded record uses the identifier." />
        <Outcome name="Ambiguous" tone="danger" text="More than one record matched; they remain separate." />
        <Outcome name="Unknown" tone="neutral" text="Format or supplied type did not support a check." />
        <Outcome name="Duplicate" tone="purple" text="The identifier repeats in this uploaded CSV." />
      </div><p className="fine-print">CM/L and R-numbers refer to certification records, not individual physical products.</p></Card>
    </div>

    {loading && <Loading label="Checking rows against the loaded dataset" />}
    {result && <div className="page-stack result-stack">
      <SectionHeading eyebrow="VERIFICATION RESULTS" title="Row outcomes" detail={`${result.results.length} rows classified · ${result.dataset.classification.replaceAll("_", " ")}`} action={<button className="button button-secondary" onClick={() => void exportCsv()} disabled={exporting}><Icon name="file" size={16} />{exporting ? "Preparing export…" : "Export CSV"}</button>} />
      <Alert>Dataset: {result.dataset.dataset_id}. These results are synthetic demonstration output, not live BIS verification.</Alert>
      {exportError && <ErrorText message={exportError} />}
      <div className="outcome-summary">{categories.map((category) => <Card key={category} className={`outcome-stat outcome-stat-${category}`}><span>{category}</span><strong>{result.summary[category] ?? 0}</strong></Card>)}</div>
      <Card className="table-card"><div className="table-scroll"><table><thead><tr><th>Row</th><th>Identifier</th><th>Outcome</th><th>Record context</th><th>Explanation</th><th>Linked record IDs</th></tr></thead><tbody>
        {result.results.map((row) => <tr key={`${row.row_number}-${row.identifier}`}><td>{row.row_number}</td><td><span className="mono-value">{row.identifier || "(empty)"}</span><span className="cell-note">{row.identifier_type ?? "Type unknown"}</span></td><td><Badge tone={toneForCategory(row.category)}>{row.category}</Badge></td><td>{row.record_status ?? "Unknown"}<span className="cell-note">Lifecycle: {row.lifecycle_status ?? "Not stated"}</span></td><td>{row.explanation}<span className="cell-note">{row.disclaimer}</span></td><td><div className="id-stack">{row.matched_certification_ids.map((id) => <code key={id}>{id}</code>)}{row.matched_manufacturer_ids.map((id) => <code key={id}>{id}</code>)}{row.matched_certification_ids.length === 0 && row.matched_manufacturer_ids.length === 0 && <span className="muted-small">No linked records</span>}</div></td></tr>)}
      </tbody></table></div></Card>
    </div>}
    {!result && !loading && <Empty title="Results will appear here" detail="Choose a CSV to see row by row outcomes and export the backend response." />}
  </div>;
}

function Outcome({ name, tone, text }: { name: string; tone: string; text: string }) {
  return <div className="outcome-item"><Badge tone={tone}>{name}</Badge><span>{text}</span></div>;
}

function toneForCategory(category: string): string {
  if (category === "matched") return "positive";
  if (category === "unmatched") return "warning";
  if (category === "ambiguous") return "danger";
  if (category === "duplicate") return "purple";
  return "neutral";
}
