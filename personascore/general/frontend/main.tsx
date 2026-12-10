/**
 * The browser entry point (loaded by index.html): global styles, then the app.
 */
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
// Global styles: tokens.css defines the --ps-* variables that app.css and every component stylesheet use.
import "@/general/frontend/styles/tokens.css";
import "@/general/frontend/styles/app.css";
import { App } from "./App";

// The `!` is safe: index.html always has #root. StrictMode runs effects twice in development, which flushes out
// effects without a proper cleanup (https://react.dev/reference/react/StrictMode).
createRoot(document.querySelector("#root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
