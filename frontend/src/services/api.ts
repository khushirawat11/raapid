import type * as T from "./types";

export class ApiError extends Error {
  constructor(public code: string, message: string, public status: number, public requestId?: string, public detail?: unknown) { super(message); }
}

// Optional absolute backend origin (e.g. for a separate static deployment). Empty/unset = same origin,
// so the Vite dev proxy keeps working. Holds a public URL only, never a secret.
const API_BASE = (import.meta.env?.VITE_API_BASE_URL as string | undefined) ?? "";
/** Joins an optional backend origin with "/api" + path. Trailing slashes on the base are ignored. */
export function buildApiUrl(base: string | undefined | null, path: string): string {
  return (base ?? "").replace(/\/+$/, "") + "/api" + (path.startsWith("/") ? path : "/" + path);
}
const apiUrl = (path: string) => buildApiUrl(API_BASE, path);

async function req<R>(path: string, init?: RequestInit): Promise<R> {
  let res: Response;
  try {
    res = await fetch(apiUrl(path), {
      ...init,
      headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
    });
  } catch {
    throw new ApiError("NETWORK_ERROR", "Cannot reach the MedNexa API. It may be starting up (free hosting sleeps when idle) or unavailable — try again in a moment.", 0);
  }
  const rid = res.headers.get("X-Request-ID") || undefined;
  if (!res.ok) {
    let code = "HTTP_" + res.status, msg = res.statusText;
    try {
      const j = await res.json();
      if (j?.error) { code = j.error.code; msg = j.error.message; rid && (void 0); }
      else if (j?.detail) msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail);
    } catch { /* non-JSON error body */ }
    throw new ApiError(code, msg, res.status, rid);
  }
  return res.json() as Promise<R>;
}
const post = <R,>(p: string, body: unknown) => req<R>(p, { method: "POST", body: JSON.stringify(body) });
const qs = (o: Record<string, string | number | boolean | undefined | null>) => {
  const p = new URLSearchParams();
  Object.entries(o).forEach(([k, v]) => { if (v !== undefined && v !== null && v !== "" && v !== false) p.set(k, String(v)); });
  const s = p.toString(); return s ? "?" + s : "";
};

export const api = {
  health: () => req<{ status: string }>("/health"),
  ready: () => req<T.ReadyStatus>("/ready"),
  config: () => req<T.AppConfig>("/config"),
  patients: () => req<T.Patient[]>("/patients"),
  overview: () => req<T.OverviewStats>("/overview"),
  documents: () => req<T.DocumentSummary[]>("/documents"),
  patientOverview: (pid: string) => req<T.PatientOverview>("/patients/" + pid + "/overview"),
  patientTimeline: (pid: string) => req<T.PatientTimeline>("/patients/" + pid + "/timeline"),
  uploads: (limit = 50) => req<T.UploadRecord[]>("/uploads" + qs({ limit })),
  upload: (id: string) => req<T.UploadRecord>("/uploads/" + id),
  retryUpload: (id: string) => post<T.UploadRecord>(`/uploads/${id}/retry`, {}),
  deleteDocument: (id: string) => req<{ deleted: string }>("/documents/" + id, { method: "DELETE" }),
  /** Real upload: reports bytes sent through onProgress (0-100). Resolves with the server's record (INDEXED or FAILED). */
  uploadDocument: (form: FormData, onProgress: (pct: number) => void) => new Promise<T.UploadRecord>((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", apiUrl("/documents/upload"));
    xhr.upload.onprogress = (e) => { if (e.lengthComputable) onProgress(Math.round((e.loaded / e.total) * 100)); };
    xhr.upload.onloadend = () => onProgress(100);
    xhr.onerror = () => reject(new ApiError("NETWORK_ERROR", "Cannot reach the MedNexa API. The upload did not complete; check the connection and try again.", 0));
    xhr.onload = () => {
      const rid = xhr.getResponseHeader("X-Request-ID") || undefined;
      let body: any = null;
      try { body = JSON.parse(xhr.responseText); } catch { /* non-JSON */ }
      if (xhr.status >= 200 && xhr.status < 300) return resolve(body as T.UploadRecord);
      if (body?.error) return reject(new ApiError(body.error.code, body.error.message, xhr.status, rid, body.upload ?? undefined));
      reject(new ApiError("HTTP_" + xhr.status, xhr.statusText || "Upload failed.", xhr.status, rid));
    };
    xhr.send(form);
  }),
  document: (id: string) => req<T.DocumentDetail>("/documents/" + id),
  chunkPreview: (doc_id: string, chunk_size: number, overlap: number) =>
    post<{ doc_id: string; chunk_size: number; overlap: number; chunks: T.Chunk[] }>("/chunk-preview", { doc_id, chunk_size, overlap }),
  retrieve: (b: { query: string; patient_id?: string; top_k?: number; threshold?: number }) => post<T.RetrievalResult>("/retrieve", b),
  analyze: (b: { query: string; patient_id?: string; prompt_version?: string; fault?: string }) => post<T.CaseResult>("/cases/analyze", b),
  cases: (review_state?: string, limit = 100) => req<T.CaseSummary[]>("/cases" + qs({ review_state, limit })),
  caseById: (id: string) => req<T.CaseResult>("/cases/" + id),
  reviewQueue: () => req<T.CaseSummary[]>("/review-queue"),
  review: (id: string, b: { decision: "APPROVE" | "REJECT"; reviewer_id: string; note: string; approved_finding_ids: string[] }) =>
    post<T.CaseResult>(`/cases/${id}/review`, b),
  ledger: (f: { patient_id?: string; coverage?: string; conflicts_only?: boolean }) => req<T.LedgerEntry[]>("/ledger" + qs(f)),
  runEval: (prompt_version: string) => post<T.EvalReport>("/evaluation/run", { prompt_version }),
  evalLatest: (prompt_version: string) => req<T.EvalReport>("/evaluation/latest" + qs({ prompt_version })),
  retrievalComparison: () => req<T.RetrievalComparison>("/evaluation/retrieval-comparison"),
  evalCompare: () => req<{ v1: T.EvalReport | null; v2: T.EvalReport | null }>("/evaluation/compare"),
};
