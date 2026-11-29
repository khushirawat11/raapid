import { useState } from "react";
import { ConfigContext } from "./hooks/useConfig";
import { Icon } from "./components/Icon";
import { useAsync } from "./hooks/useAsync";
import { ROUTES, Route, useRoute } from "./hooks/useRoute";
import { useTheme } from "./hooks/useTheme";
import { api } from "./services/api";
import { BrandMark, Wordmark } from "./components/Brand";
import Overview from "./pages/Overview";
import Documents from "./pages/Documents";
import Workspace from "./pages/Workspace";
import Ledger from "./pages/Ledger";
import Evaluation from "./pages/Evaluation";
import Review from "./pages/Review";

const LABEL: Record<Route, string> = {
  overview: "Overview", documents: "Document Explorer", "case-analysis": "Case Analysis",
  "evidence-ledger": "Evidence Ledger", evaluation: "Evaluation Center", "human-review": "Human Review",
};
const shortModel = (p?: string) => (p ? p.split("/").pop() : "");

export default function App() {
  const { route, param } = useRoute();
  const cfg = useAsync(() => api.config(), []);
  const c = cfg.data;
  const health = useAsync(() => api.health(), []);
  const [dismissed, setDismissed] = useState(false);
  const [theme, toggleTheme] = useTheme();
  const [menuOpen, setMenuOpen] = useState(false);
  const [epoch, setEpoch] = useState(0); // bumping remounts the page so all data reloads
  const down = !!health.error && !dismissed;
  const retry = () => { setDismissed(false); health.reload(); cfg.reload(); setEpoch((n) => n + 1); };
  const status = c
    ? `${c.llm_is_mock ? "Mock mode" : "Live · " + c.llm_model} · ${shortModel(c.embedding_provider)}`
    : cfg.error ? "API offline" : "Connecting…";

  return (
    <ConfigContext.Provider value={c}>
    <div className="app app-top">
      <header className="appnav">
        <a className="appnav-brand" href="#/overview" aria-label="MedNexa, go to Overview"><BrandMark size={42} /><Wordmark /></a>
        <button type="button" className="appnav-menu" aria-expanded={menuOpen} aria-controls="appnav-links" onClick={() => setMenuOpen((o) => !o)}>
          <Icon name={menuOpen ? "x" : "chev"} size={16} /><span>Menu</span>
        </button>
        <nav aria-label="Primary">
          <ul id="appnav-links" className={"appnav-links" + (menuOpen ? " open" : "")}>
            {ROUTES.map((r) => (
              <li key={r}>
                <a href={"#/" + r} aria-current={route === r ? "page" : undefined} onClick={() => setMenuOpen(false)}>{LABEL[r]}</a>
              </li>
            ))}
          </ul>
        </nav>
        <div className="appnav-tools">
          <span className={"appnav-status" + (c && c.llm_is_mock ? " mock" : "")} title={status}><i aria-hidden="true" />{c ? (c.llm_is_mock ? "Mock mode" : "Live") : cfg.error ? "Offline" : "…"}</span>
          <button type="button" className="theme-toggle" onClick={toggleTheme} aria-pressed={theme === "dark"} aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}>
            <span className="sw" aria-hidden="true" />{theme === "dark" ? "Dark" : "Light"}
          </button>
        </div>
      </header>
      <div className="main">
        {down && (
          <div className="api-down" role="alert">
            <Icon name="alert" size={16} /><span><b>MedNexa API unavailable</b> — {health.error!.status === 0 ? "the backend did not respond (it may be waking up)." : health.error!.message}</span>
            <span className="row" style={{ gap: 8, marginLeft: "auto" }}>
              <button className="btn sm" onClick={retry} disabled={health.loading}>{health.loading ? <span className="spinner" /> : null}Retry</button>
              <button className="btn sm" onClick={() => setDismissed(true)} aria-label="Dismiss"><Icon name="x" size={14} /></button>
            </span>
          </div>
        )}
        <div className="banner" role="note">
          <span><i className="dot" />Decision-support prototype · synthetic data · human review required</span>
          <span className="row" style={{ gap: 10 }}>
            {c?.llm_is_mock && <span className="mock-badge">MOCK MODE</span>}
            {c && !c.llm_is_mock && <span>Live LLM: {c.llm_model}</span>}
            {cfg.error && <span style={{ color: "var(--banner-warn)" }}>API offline</span>}
          </span>
        </div>
        <div key={epoch} style={{ display: "contents" }}>
        {route === "overview" && <Overview />}
        {route === "documents" && <Documents param={param} />}
        {route === "case-analysis" && <Workspace config={c} param={param} />}
        {route === "evidence-ledger" && <Ledger />}
        {route === "evaluation" && <Evaluation config={c} />}
        {route === "human-review" && <Review param={param} />}
        </div>
      </div>
    </div>
    </ConfigContext.Provider>
  );
}
