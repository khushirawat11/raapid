import { hintFor, titleFromFilename, validateUploadFile } from "./uploads";
import { describe, expect, it } from "vitest";
import { abstentionTitle, ABSTENTION_TITLES, APPROVAL_CONFIRMATION, caseOutcome, fmtRatio, isCodingGap, isRateLimited, READY_STATUS_NOTE, reviewProgress, reviewStatusNote, shortEmbedder, sourceNotice, timelineLayout, usd } from "./helpers";

describe("presentation wording", () => {
  it("tags only the coding-detail notes from the official rules", () => {
    expect(isCodingGap("Coding detail not documented for 'Heart failure': acuity. The more specific code is not suggested.")).toBe(true);
    expect(isCodingGap("Documentation supporting the request was not found in the ingested corpus.")).toBe(false);
  });
  it("states that READY_FOR_REVIEW is not an approval, and only for that state", () => {
    expect(reviewStatusNote("READY_FOR_REVIEW")).toBe(READY_STATUS_NOTE);
    expect(READY_STATUS_NOTE).toBe("Awaiting a human reviewer. Nothing has been approved.");
    expect(reviewStatusNote("APPROVED_BY_REVIEWER")).toBeNull();
    expect(reviewStatusNote("NEEDS_MORE_EVIDENCE")).toBeNull();
  });
  it("says approval needs confirmation and never approves a code", () => {
    expect(APPROVAL_CONFIRMATION).toBe("Approval needs your confirmation. Approving records your decision for the selected findings only; codes are never approved by this action.");
  });
});
import { buildApiUrl } from "../services/api";

describe("sourceNotice", () => {
  it("is null when every cited source is still available", () => {
    expect(sourceNotice("ALL_SOURCES_AVAILABLE", [])).toBeNull();
    expect(sourceNotice(undefined, undefined)).toBeNull();
    expect(sourceNotice(null, null)).toBeNull();
  });
  it("names a single deleted source and says it is not backed by available evidence", () => {
    const msg = sourceNotice("SOURCE_UNAVAILABLE", ["UPL-0001"], "READY_FOR_REVIEW");
    expect(msg).toContain("A cited source document (UPL-0001) was deleted");
    expect(msg).toContain("not currently backed by available evidence");
  });
  it("uses plural wording for several deleted sources", () => {
    const msg = sourceNotice("SOURCE_UNAVAILABLE", ["UPL-0001", "UPL-0002"], "READY_FOR_REVIEW");
    expect(msg).toContain("Cited source documents (UPL-0001, UPL-0002) were deleted");
  });
  it("still returns a notice when the ids are missing", () => {
    expect(sourceNotice("SOURCE_UNAVAILABLE", [], "READY_FOR_REVIEW")).toContain("A cited source document was deleted");
  });
  it("tells the reviewer an approved case keeps its approval as recorded and is not reopened", () => {
    const msg = sourceNotice("SOURCE_UNAVAILABLE", ["UPL-0001"], "APPROVED_BY_REVIEWER")!;
    expect(msg).toContain("approved before the source was removed");
    expect(msg).toContain("kept as they were recorded");
    expect(msg).toContain("the case is not reopened");
    expect(msg).not.toContain("are blocked");
  });
  it("tells the reviewer a rejected case keeps its rejection", () => {
    expect(sourceNotice("SOURCE_UNAVAILABLE", ["UPL-0001"], "REJECTED_BY_REVIEWER")).toContain("rejected by a reviewer");
  });
  it("says new approvals are blocked for a pending case", () => {
    const msg = sourceNotice("SOURCE_UNAVAILABLE", ["UPL-0001"], "READY_FOR_REVIEW")!;
    expect(msg).toContain("New approvals that cite these documents are blocked");
    expect(msg).toContain("run a fresh analysis");
  });
});

describe("buildApiUrl", () => {
  it("handles empty base", () => expect(buildApiUrl("", "/health")).toBe("/api/health"));
  it("handles undefined base", () => expect(buildApiUrl(undefined, "/health")).toBe("/api/health"));
  it("strips trailing slashes", () => {
    expect(buildApiUrl("https://x.example.com/", "/cases")).toBe("https://x.example.com/api/cases");
    expect(buildApiUrl("https://x.example.com///", "/cases")).toBe("https://x.example.com/api/cases");
  });
  it("adds a missing leading slash on path", () => expect(buildApiUrl("http://h", "ready")).toBe("http://h/api/ready"));
});

describe("fmtRatio", () => {
  it("returns n/a for null, never 0%", () => { expect(fmtRatio(null)).toBe("n/a"); expect(fmtRatio(undefined)).toBe("n/a"); });
  it("formats zero as 0%", () => expect(fmtRatio(0)).toBe("0%"));
  it("formats digits", () => expect(fmtRatio(0.8667, 1)).toBe("86.7%"));
});

describe("timelineLayout", () => {
  it("single date sits in the middle", () => expect(timelineLayout(["2024-01-01"])).toEqual([{ pos: 0.5, lane: 0 }]));
  it("equal dates share the middle but use separate lanes", () => {
    const r = timelineLayout(["2024-01-01", "2024-01-01"]);
    expect(r.map((x) => x.pos)).toEqual([0.5, 0.5]);
    expect(r[0].lane).not.toBe(r[1].lane);
  });
  it("orders dates proportionally", () => {
    const r = timelineLayout(["2024-01-01", "2024-01-11", "2024-01-21"]);
    expect(r.map((x) => x.pos)).toEqual([0, 0.5, 1]);
    expect(r.map((x) => x.lane)).toEqual([0, 0, 0]);
  });
  it("is independent of input order", () => {
    const r = timelineLayout(["2024-01-21", "2024-01-01"]);
    expect(r.map((x) => x.pos)).toEqual([1, 0]);
  });
});

describe("abstention titles", () => {
  const codes = ["EMPTY_RETRIEVAL", "NO_SUPPORTED_CONCEPT", "PATIENT_NOT_SPECIFIED", "NO_EVIDENCE_FOR_REQUESTED_CONDITION",
    "EVIDENCE_NEGATES_CONDITION", "ALL_FINDINGS_UNSUPPORTED", "MODEL_ABSTAINED", "PIPELINE_FAILURE"];
  it("covers every code with a human title", () => {
    for (const c of codes) { expect(ABSTENTION_TITLES[c]).toBeTruthy(); expect(ABSTENTION_TITLES[c]).not.toBe(c); }
  });
  it("maps EMPTY_RETRIEVAL", () => expect(abstentionTitle("EMPTY_RETRIEVAL")).toBe("Nothing relevant in the corpus"));
  it("falls back for unknown codes", () => expect(abstentionTitle("SOME_NEW_CODE")).toBe("Some new code"));
});

describe("misc", () => {
  it("shortens embedder names", () => {
    expect(shortEmbedder("fastembed:sentence-transformers/all-MiniLM-L6-v2")).toBe("neural · all-MiniLM-L6-v2");
    expect(shortEmbedder("hashing-lexical-2048")).toBe("lexical · hashing-lexical-2048");
  });
  it("detects rate limiting", () => {
    expect(isRateLimited({ code: "RATE_LIMITED", status: 429 })).toBe(true);
    expect(isRateLimited({ code: "X", status: 500 })).toBe(false);
  });
  it("formats usd with n/a", () => { expect(usd(null)).toBe("n/a"); expect(usd(0.0042)).toBe("$0.0042"); });
});

describe("reviewProgress", () => {
  it("counts decided cases separately from the pending queue, so approving one moves a case from pending to decided", () => {
    expect(reviewProgress(85, 0)).toEqual({ pending: 85, decided: 0, total: 85, pct: 0 });
    expect(reviewProgress(84, 1)).toEqual({ pending: 84, decided: 1, total: 85, pct: 1 });
  });
  it("never shows a fabricated zero while the pending count is still loading", () => {
    expect(reviewProgress(null, 3)).toBeNull();
  });
  it("handles an empty workflow without dividing by zero", () => {
    expect(reviewProgress(0, 0)).toEqual({ pending: 0, decided: 0, total: 0, pct: 0 });
  });
});

describe("caseOutcome", () => {
  it("passed cases are pass regardless of check detail", () => {
    expect(caseOutcome({ passed: true, checks: [{ passed: true }] })).toBe("pass");
  });
  it("a failed case with some passing checks is partial", () => {
    expect(caseOutcome({ passed: false, checks: [{ passed: true }, { passed: false }] })).toBe("partial");
  });
  it("a failed case with no passing checks, or no checks at all, is fail", () => {
    expect(caseOutcome({ passed: false, checks: [{ passed: false }] })).toBe("fail");
    expect(caseOutcome({ passed: false, checks: [] })).toBe("fail");
  });
});

describe("validateUploadFile", () => {
  const MB = 1024 * 1024;
  it("accepts a PDF within the size limit", () => {
    expect(validateUploadFile({ name: "note.pdf", size: 1000, type: "application/pdf" }, 5 * MB)).toBeNull();
  });
  it("rejects a non-PDF extension and a non-PDF MIME type", () => {
    expect(validateUploadFile({ name: "note.txt", size: 10 }, 5 * MB)).toMatch(/Only PDF/);
    expect(validateUploadFile({ name: "note.pdf", size: 10, type: "text/plain" }, 5 * MB)).toMatch(/not a PDF/);
  });
  it("rejects empty and oversized files with the limit in the message", () => {
    expect(validateUploadFile({ name: "a.pdf", size: 0 }, 5 * MB)).toMatch(/empty/);
    expect(validateUploadFile({ name: "a.pdf", size: 6 * MB }, 5 * MB)).toMatch(/5\.0 MB/);
  });
});
describe("titleFromFilename", () => {
  it("turns a filename into an editable title", () => {
    expect(titleFromFilename("discharge_summary-2025.pdf")).toBe("discharge summary 2025");
  });
  it("falls back when the name is too short to be a title", () => {
    expect(titleFromFilename("a.pdf")).toBe("Uploaded document");
  });
});
describe("hintFor", () => {
  it("tells the user what to do for scanned and encrypted files", () => {
    expect(hintFor("NO_TEXT_LAYER", false)).toMatch(/selectable text/);
    expect(hintFor("ENCRYPTED_PDF", false)).toMatch(/password/);
  });
  it("suggests retrying only for failures that may be temporary", () => {
    expect(hintFor("STORAGE_FAILED", true)).toMatch(/retry/);
    expect(hintFor("CORRUPT_PDF", false)).toMatch(/different file/);
  });
});

import { dateNote, filterEvents, handoffLine, STATUS_LABEL } from "./patient";
import type { TimelineEvent } from "../services/types";
const ev = (kind: "document" | "evidence", extra: Partial<TimelineEvent> = {}): TimelineEvent =>
  ({ kind, date: "2025-03-04", date_basis: "document_date", doc_id: "DOC-001", doc_type: "progress_note", source_available: true, ...extra } as TimelineEvent);
describe("filterEvents", () => {
  const events = [ev("document"), ev("evidence", { verified: true }), ev("evidence", { verified: false, basis: "not_verified" })];
  it("keeps the order and filters by kind and verification", () => {
    expect(filterEvents(events, "all")).toHaveLength(3);
    expect(filterEvents(events, "documents")).toHaveLength(1);
    expect(filterEvents(events, "evidence")).toHaveLength(2);
    expect(filterEvents(events, "verified")).toHaveLength(1);
  });
});
describe("handoffLine", () => {
  it("says so when there are no analysed conditions instead of inventing a summary", () => {
    expect(handoffLine({ conditions: 0, status_counts: {}, contradictions: 0, pending_reviews: [], decided_cases: 0 })).toMatch(/No analysed conditions/);
  });
  it("counts only what the record holds and never approves", () => {
    const line = handoffLine({ conditions: 3, status_counts: { SUPPORTED: 1, CONFLICTING: 1, NOT_ESTABLISHED: 1 }, contradictions: 1, pending_reviews: [{}, {}], decided_cases: 0 });
    expect(line).toMatch(/3 conditions in the record · 2 need attention · 1 conflict/);
    expect(line).toMatch(/2 cases awaiting review/);
    expect(line).toMatch(/Nothing is approved automatically/);
  });
});
describe("dateNote and labels", () => {
  it("labels every date as a document date and never as an upload or clinical event date", () => {
    expect(dateNote(ev("document"))).toBe("Document dated 2025-03-04");
    expect(dateNote(ev("document", { date: "" }))).toBe("Undated document");
  });
  it("never calls an unsupported condition established", () => {
    expect(STATUS_LABEL.NOT_ESTABLISHED).toBe("Not established");
  });
});

import { ACTION_LABEL, STRENGTH_LABEL, TEMPORAL_LABEL, REASONING_NOTE, statementVisibility, temporalLine } from "./reasoning";
describe("P2C reasoning labels", () => {
  it("every strength, temporal and action label is defined and never claims confirmation", () => {
    const all = [...Object.values(STRENGTH_LABEL), ...Object.values(TEMPORAL_LABEL), ...Object.values(ACTION_LABEL), REASONING_NOTE];
    for (const t of all) expect(/(?<!not )(?<!not a )\bconfirmed\b|\bvalidated\b/i.test(t)).toBe(false);
  });
  it("temporal line names the document date, never an upload time", () => {
    expect(temporalLine({ temporal_status: "CURRENT_ACTIVE", latest_document_date: "2025-09-10" })).toContain("latest document date 2025-09-10");
    expect(temporalLine({ temporal_status: "NO_DATED_STATEMENT", latest_document_date: null })).not.toMatch(/upload/i);
  });
  it("a statement is shown only when its source is known to exist", () => {
    expect(statementVisibility(true)).toBe("shown");
    expect(statementVisibility(false)).toBe("deleted");
    expect(statementVisibility(null)).toBe("unchecked");
  });
});
