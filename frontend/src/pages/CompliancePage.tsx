import { useState, type FormEvent } from "react";
import { api, ApiError } from "../api/client";
import type { ComplianceResult } from "../api/types";
import { Alert, Badge, Card, Empty, ErrorText, Field, Icon, SectionHeading } from "../components/ui";

export function CompliancePage() {
  const [question, setQuestion] = useState("");
  const [productName, setProductName] = useState("");
  const [category, setCategory] = useState("");
  const [materials, setMaterials] = useState("");
  const [standardRef, setStandardRef] = useState("");
  const [generate, setGenerate] = useState(true);
  const [result, setResult] = useState<ComplianceResult | null>(null);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const ask = async (event: FormEvent) => {
    event.preventDefault(); setLoading(true); setError(""); setResult(null); setWarnings([]);
    try {
      const response = await api.complianceQuery({
        question,
        product_context: { product_name: productName, category, materials: materials.split(",").map((item) => item.trim()).filter(Boolean), standard_ref: standardRef },
        use_ai_explanation: generate,
      });
      setResult(response.data); setWarnings(response.warnings ?? []);
    } catch (reason) { setError(reason instanceof ApiError ? reason.message : "The evidence query could not be completed."); }
    finally { setLoading(false); }
  };

  return <div className="page-stack">
    <SectionHeading eyebrow="PASSAGE-GROUNDED ASSISTANCE" title="Compliance Navigator" detail="Ask a focused question, then inspect the retrieved passages that support the response." />
    <Alert>Answers use only the indexed local corpus and are not official BIS requirements. The current corpus is synthetic demonstration text; it does not establish compliance.</Alert>
    <div className="navigator-layout">
      <Card className="question-card"><div className="eyebrow">PRODUCT CONTEXT</div><h3>What are you assessing?</h3><form onSubmit={ask}>
        <div className="form-two-col"><Field label="Product name"><input value={productName} onChange={(event) => setProductName(event.target.value)} placeholder="e.g. component name" /></Field><Field label="Product category"><input value={category} onChange={(event) => setCategory(event.target.value)} placeholder="Describe the category" /></Field></div>
        <div className="form-two-col"><Field label="Materials or components" hint="Separate multiple entries with commas."><input value={materials} onChange={(event) => setMaterials(event.target.value)} placeholder="Material or component" /></Field><Field label="Standard reference (optional)"><input value={standardRef} onChange={(event) => setStandardRef(event.target.value)} placeholder="Only if already known" /></Field></div>
        <Field label="Your question"><textarea value={question} onChange={(event) => setQuestion(event.target.value)} required minLength={3} maxLength={2000} rows={4} placeholder="Ask about a requirement supported by the loaded passages…" /></Field>
        <label className="checkbox-line generation-toggle"><input type="checkbox" checked={generate} onChange={(event) => setGenerate(event.target.checked)} /><span>Generate an explanation from retrieved evidence</span><small>When off, the API returns a passage-only response.</small></label>
        <button className="button button-primary full-button" type="submit" disabled={loading || question.trim().length < 3}>{loading ? "Searching the corpus…" : "Ask Navigator"}<Icon name="arrow" size={16} /></button>
      </form>{error && <ErrorText message={error} />}</Card>
      <Card className="navigator-sidecard"><span className="navigator-orb"><Icon name="spark" size={22} /></span><div className="eyebrow">EVIDENCE, NOT ASSUMPTION</div><h3>How answers are grounded</h3><ol className="grounding-steps"><li><span>01</span><div><strong>Retrieve</strong><p>Search only the indexed passages.</p></div></li><li><span>02</span><div><strong>Check evidence</strong><p>Weak matches return an insufficient-evidence result.</p></div></li><li><span>03</span><div><strong>Show sources</strong><p>Document, section, page and excerpt travel with the response.</p></div></li></ol><div className="sidecard-note">If evidence is missing, the interface keeps that uncertainty visible.</div></Card>
    </div>

    {loading && <div className="loading-state"><span className="spinner" aria-hidden="true" />Searching indexed passages and checking evidence strength…</div>}
    {result && <section className="page-stack result-stack">
      <SectionHeading eyebrow="EVIDENCE RESPONSE" title="Navigator result" action={<Badge tone={result.evidence_status === "sufficient" ? "positive" : result.evidence_status === "needs_clarification" ? "warning" : "danger"}>{result.evidence_status.replaceAll("_", " ")}</Badge>} />
      <div className="answer-provenance"><Badge tone="demo">{result.corpus.classification.replaceAll("_", " ")}</Badge><span>Provider: {result.model.provider}</span><span>{result.model.used_generation ? "Generated explanation" : "Passage-only response"}</span></div>
      {warnings.map((warning) => <Alert key={warning}>{warning}</Alert>)}
      {result.follow_up_questions.length > 0 && <Card className="followup-card"><div className="eyebrow">MORE CONTEXT NEEDED</div><h3>Help narrow the question</h3><ul>{result.follow_up_questions.map((item) => <li key={item}>{item}</li>)}</ul></Card>}
      <Card className="answer-card"><div className="card-title-row"><div><div className="eyebrow">{result.model.used_generation ? "AI-GENERATED INTERPRETATION" : "RETRIEVED PASSAGE RESPONSE"}</div><h3>Answer</h3></div><span className="answer-status-mark"><Icon name={result.evidence_status === "insufficient" ? "alert" : "check"} size={17} /></span></div><p className="answer-text">{result.answer}</p><p className="answer-policy">{result.answer_policy}</p></Card>
      <div className="section-heading compact-heading"><div><h2>Supporting passages <span className="count-chip">{result.citations.length}</span></h2><p>Citations refer to the indexed corpus shown by the API.</p></div></div>
      {result.citations.length === 0 ? <Empty title="No supporting passages found" detail="The API reported insufficient evidence. No requirement has been inferred." /> : <div className="citation-list">{result.citations.map((citation, index) => <Card key={`${citation.document_id}-${citation.section}-${index}`} className="citation-card"><div className="citation-index">{String(index + 1).padStart(2, "0")}</div><div className="citation-body"><div className="citation-meta"><strong>{citation.document_name}</strong><span>Section {citation.section} · page {citation.page ?? "unknown"}</span></div><blockquote>{citation.excerpt}</blockquote><div className="citation-source">Corpus record: {citation.document_id} <span>Retrieval score {citation.score.toFixed(2)}</span></div></div></Card>)}</div>}
      <p className="fine-print">{result.copyright_notice}</p>
    </section>}
  </div>;
}
