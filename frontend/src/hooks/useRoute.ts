import { useEffect, useState } from "react";

/** Hash routes, one per page. Works on direct refresh, deep links and browser back/forward. */
export const ROUTES = ["overview", "documents", "case-analysis", "evidence-ledger", "evaluation", "human-review"] as const;
export type Route = (typeof ROUTES)[number];

/** Earlier route names still work, so old bookmarks and links open the right page. */
const LEGACY: Record<string, Route> = { workspace: "case-analysis", ledger: "evidence-ledger", review: "human-review" };

const parse = (): { route: Route; param: string } => {
  const h = window.location.hash.replace(/^#\/?/, "");
  const [r, ...rest] = h.split("/");
  const route = (ROUTES as readonly string[]).includes(r) ? (r as Route) : LEGACY[r] ?? "overview";
  return { route, param: rest.join("/") };
};

export function useRoute() {
  const [state, setState] = useState(parse);
  useEffect(() => {
    const on = () => setState(parse());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return state;
}

export const go = (route: Route, param?: string) => {
  window.location.hash = "/" + route + (param ? "/" + param : "");
};
