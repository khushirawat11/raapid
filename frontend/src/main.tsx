import { applyTheme, readTheme } from "./hooks/useTheme";
import React from "react";
import { createRoot } from "react-dom/client";
import "@fontsource-variable/inter";
import "@fontsource/ibm-plex-mono/400.css";
import "@fontsource/ibm-plex-mono/500.css";
import "./styles/global.css";
import App from "./App";

applyTheme(readTheme()); // saved theme before first paint
createRoot(document.getElementById("root")!).render(<React.StrictMode><App /></React.StrictMode>);
