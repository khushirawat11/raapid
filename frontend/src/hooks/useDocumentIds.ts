import { useEffect, useState } from "react";
import { api } from "../services/api";

/** Ids of documents that exist in the library now. A cited document that is missing here was deleted. */
export function useDocumentIds(): { ids: Set<string> | null; available: (docId: string) => boolean | null } {
  const [ids, setIds] = useState<Set<string> | null>(null);
  useEffect(() => {
    let live = true;
    api.documents().then((docs) => { if (live) setIds(new Set(docs.map((d) => d.doc_id))); }).catch(() => { /* unknown: shown as not checked */ });
    return () => { live = false; };
  }, []);
  return { ids, available: (docId: string) => (ids ? ids.has(docId) : null) };
}
