import { createContext, useContext } from "react";
import type { AppConfig } from "../services/types";

/** App-wide /api/config, provided once by <App/> (null until loaded or if the API is down). */
export const ConfigContext = createContext<AppConfig | null>(null);
export const useConfig = () => useContext(ConfigContext);
