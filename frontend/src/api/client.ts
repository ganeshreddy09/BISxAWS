import type {
  BulkVerifyData,
  ComplianceResult,
  Dashboard,
  Envelope,
  Health,
  ManufacturerDetail,
  ManufacturerMatch,
  Certification,
  Standard,
  StandardCompare,
  TrustEvent,
} from "./types";

const configuredBase = import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000";
export const API_BASE_URL = configuredBase.replace(/\/$/, "");

export class ApiError extends Error {
  status: number;
  code?: string;
  details?: Array<Record<string, unknown>>;

  constructor(message: string, status: number, code?: string, details?: Array<Record<string, unknown>>) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<Envelope<T>> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...init,
      headers: { Accept: "application/json", ...init?.headers },
    });
  } catch {
    throw new ApiError(`Can't reach the BIS Nexus API at ${API_BASE_URL}. Start the backend or update VITE_API_BASE_URL.`, 0, "NETWORK_ERROR");
  }

  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    const error = body?.error;
    throw new ApiError(
      error?.message || `The request failed (${response.status}).`,
      response.status,
      error?.code,
      error?.details,
    );
  }
  return body as Envelope<T>;
}

function queryString(values: Record<string, string | number | undefined>): string {
  const query = new URLSearchParams();
  Object.entries(values).forEach(([key, value]) => {
    if (value !== undefined && String(value).trim() !== "") query.set(key, String(value));
  });
  const result = query.toString();
  return result ? `?${result}` : "";
}

export const api = {
  health: () => requestJson<Health>("/health"),
  dashboard: () => requestJson<Dashboard>("/api/v1/dashboard"),
  manufacturers: (q = "") =>
    requestJson<ManufacturerMatch[]>(`/api/v1/manufacturers${queryString({ q, page_size: 100 })}`),
  manufacturer: (id: string) => requestJson<ManufacturerDetail>(`/api/v1/manufacturers/${encodeURIComponent(id)}`),
  certifications: (filters: { manufacturer_id?: string; category?: string; record_status?: string; identifier?: string } = {}) =>
    requestJson<Certification[]>(`/api/v1/certifications${queryString({ ...filters, page_size: 100 })}`),
  standards: () => requestJson<Standard[]>("/api/v1/standards?page_size=100"),
  trustLedger: (filters: { event_type?: string; event_time_context?: string; link_status?: string } = {}) =>
    requestJson<TrustEvent[]>(`/api/v1/trust-ledger${queryString({ ...filters, page_size: 100 })}`),
  bulkVerify: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return requestJson<BulkVerifyData>("/api/v1/bulk-verify", { method: "POST", body: form });
  },
  exportBulkVerify: async (file: File): Promise<Blob> => {
    const form = new FormData();
    form.append("file", file);
    let response: Response;
    try {
      response = await fetch(`${API_BASE_URL}/api/v1/bulk-verify?download=csv`, { method: "POST", body: form });
    } catch {
      throw new ApiError(`Can't reach the BIS Nexus API at ${API_BASE_URL}.`, 0, "NETWORK_ERROR");
    }
    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      throw new ApiError(body?.error?.message || `Export failed (${response.status}).`, response.status, body?.error?.code);
    }
    return response.blob();
  },
  compareStandards: (payload: Record<string, unknown>) =>
    requestJson<StandardCompare>("/api/v1/standards/compare", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  compareStandardFiles: (fileA: File, fileB: File, explain = false) => {
    const form = new FormData();
    form.append("file_a", fileA);
    form.append("file_b", fileB);
    if (explain) form.append("explain_implications", "true");
    return requestJson<StandardCompare>("/api/v1/standards/compare", { method: "POST", body: form });
  },
  complianceQuery: (payload: {
    question: string;
    product_context?: { product_name?: string; category?: string; materials?: string[]; standard_ref?: string };
    use_ai_explanation: boolean;
  }) => requestJson<ComplianceResult>("/api/v1/compliance/query", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  }),
};
