// Pure helpers for the upload workflow (no React, no DOM), so they can be unit-tested.

export const UPLOAD_STATUS_LABEL: Record<string, string> = {
  UPLOADED: "Uploaded", PROCESSING: "Processing", INDEXED: "Indexed", FAILED: "Failed", DELETED: "Deleted",
};

/** Client-side checks run before any bytes are sent. The server repeats them and is the authority. */
export function validateUploadFile(f: { name: string; size: number; type?: string }, maxBytes: number): string | null {
  if (!/\.pdf$/i.test(f.name)) return "Only PDF files can be uploaded. Choose a file ending in .pdf.";
  if (f.type && f.type !== "application/pdf") return "That file is not a PDF. Choose a PDF and try again.";
  if (f.size === 0) return "That file is empty. Choose a PDF with content.";
  if (f.size > maxBytes) return `That file is larger than the ${(maxBytes / (1024 * 1024)).toFixed(1)} MB limit.`;
  return null;
}

/** A starting title from the filename. The user can edit it; it is never sent as document content. */
export function titleFromFilename(name: string): string {
  const t = name.replace(/\.pdf$/i, "").replace(/[_-]+/g, " ").replace(/\s+/g, " ").trim().slice(0, 200);
  return t.length >= 3 ? t : "Uploaded document";
}

/** What the user should do next, given a failure code. The server's own message is shown alongside it. */
export function hintFor(code: string | null, retryable: boolean): string {
  switch (code) {
    case "NO_TEXT_LAYER": return "This looks like a scanned PDF. Use a PDF that contains selectable text.";
    case "ENCRYPTED_PDF": return "Remove the password in your PDF viewer, then upload again.";
    case "TOO_MANY_PAGES": return "Split the PDF into smaller files and upload each part.";
    case "UNSUPPORTED_CONTENT": return "Re-save the PDF without scripts or attachments.";
    case "DUPLICATE_DOCUMENT": return "Nothing was added. Open the existing document instead.";
    case "TOO_LARGE": return "Reduce the file size and upload again.";
    case "INVALID_METADATA": return "Check the form fields and submit again.";
    default: return retryable ? "This failure may be temporary. You can retry the same file." : "Choose a different file and upload again.";
  }
}
