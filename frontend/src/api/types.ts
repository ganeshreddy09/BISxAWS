export type PageMeta = {
  page: number;
  page_size: number;
  total: number;
  pages: number;
};

export type Envelope<T> = {
  data: T;
  warnings: string[];
  meta?: PageMeta;
};

export type ApiErrorBody = {
  error?: {
    code?: string;
    message?: string;
    details?: Array<Record<string, unknown>>;
  };
};

export type Health = {
  status: string;
  mode: string;
  data_backend: string;
  ai_provider: string;
  version: string;
};

export type Dashboard = {
  dataset: {
    dataset_id: string;
    classification: string;
    official_bis_records: boolean;
    limitation: string;
  };
  counts: {
    standards: number;
    manufacturers: number;
    certifications: number;
    certifications_by_category: Record<string, number>;
    certifications_by_record_status: Record<string, number>;
    trust_events: number;
    documents: number;
  };
  documents: Array<{ document_id: string; name: string; edition: string; classification: string }>;
  modules: Array<{ id: string; status: string }>;
  limitations: string[];
};

export type Manufacturer = {
  manufacturer_id: string;
  legal_name: string;
  normalized_name: string;
  city: string;
  state: string;
  country: string;
  aliases: string[];
  certification_count: number;
};

export type ManufacturerMatch = {
  manufacturer: Manufacturer;
  confidence: number | null;
  ambiguous: boolean;
  match_explanation: string;
};

export type Provenance = {
  classification: string;
  source_url: string | null;
  retrieved_at: string | null;
  note: string;
};

export type Certification = {
  certification_id: string;
  manufacturer_id: string;
  category: string;
  identifier: string;
  record_status: string;
  lifecycle_status: string | null;
  lifecycle_status_supported: boolean;
  status_raw: string | null;
  validity_from: string | null;
  validity_to: string | null;
  scope: string | null;
  standard_ref: string | null;
  product_or_scope: string | null;
  provenance: Provenance;
};

export type ManufacturerDetail = {
  manufacturer: Manufacturer;
  certifications: Certification[];
  trust_events: TrustEvent[];
  name_collision: { ambiguous: boolean; matching_manufacturer_ids: string[]; explanation: string };
};

export type Standard = {
  standard_id: string;
  designation: string;
  title: string | null;
  status: string | null;
  status_raw: string | null;
  published_date: string | null;
  source: {
    url: string;
    publisher: string;
    retrieved_at: string;
    published_at: string | null;
    evidence_type: string;
    content_hash: string | null;
  };
  synthetic: boolean;
};

export type BulkVerifyResult = {
  row_number: number;
  identifier: string;
  normalized_identifier: string | null;
  identifier_type: string | null;
  category: "matched" | "unmatched" | "ambiguous" | "unknown" | "duplicate";
  verification_outcome: string;
  record_status: string | null;
  lifecycle_status: string | null;
  lifecycle_status_supported: boolean;
  matched_certification_ids: string[];
  matched_manufacturer_ids: string[];
  explanation: string;
  disclaimer: string;
};

export type BulkVerifyData = {
  summary: Record<BulkVerifyResult["category"], number>;
  results: BulkVerifyResult[];
  dataset: { dataset_id: string; classification: string; official_bis_records: boolean };
};

export type StandardChange = {
  change_type: "added" | "removed" | "modified" | "unchanged";
  clause_id: string;
  title_a: string | null;
  title_b: string | null;
  page_a: number | null;
  page_b: number | null;
  text_a: string | null;
  text_b: string | null;
};

export type StandardCompare = {
  document_a: { label: string; document_id: string | null; clause_count: number; pages_referenced: number[] };
  document_b: { label: string; document_id: string | null; clause_count: number; pages_referenced: number[] };
  summary: Record<StandardChange["change_type"], number>;
  changes: StandardChange[];
  extraction_warnings: string[];
  confidence: "high" | "low";
  confidence_limitations: string[];
  implications: string | null;
  copyright_notice: string;
};

export type ComplianceResult = {
  evidence_status: "sufficient" | "insufficient" | "needs_clarification";
  answer: string;
  follow_up_questions: string[];
  citations: Array<{
    document_id: string;
    document_name: string;
    section: string;
    page: number | null;
    excerpt: string;
    score: number;
  }>;
  answer_policy: string;
  model: { provider: string; chat_model_id: string | null; embed_model_id: string | null; used_generation: boolean };
  copyright_notice: string;
  corpus: { dataset_id: string; classification: string; document_count: number };
};

export type TrustEvent = {
  event_id: string;
  event_type: string;
  title: string;
  summary: string;
  publication_date: string;
  source_url: string | null;
  event_time_context: "historical" | "current";
  manufacturer_id: string | null;
  link_status: "linked" | "unlinked";
  link_explanation: string;
  current_status_implication: string;
  provenance: Provenance;
};
