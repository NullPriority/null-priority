import { lazy, Suspense } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import { tableRendererMode } from "./tabletop/tabletopRoute";
import "mana-font/css/mana.min.css";
import "./styles.css";
import "./table-layout.css";
import "./table-card-layout.css";
import "./table-attachments.css";
import "./table-art-layout.css";
import "./table-card-details.css";
import "./choice-surface.css";
import "./table-hand-occupancy.css";

const rendererMode = tableRendererMode(import.meta.env.VITE_TABLETOP_ENABLED, import.meta.env.VITE_TABLETOP_DUAL_RENDERER);
if (rendererMode !== "classic" && window.location.pathname === "/tabletop/") {
  window.history.replaceState(window.history.state, "", "/tabletop" + window.location.search + window.location.hash);
}
const root = createRoot(document.getElementById("root")!);
if (import.meta.env.DEV && window.location.pathname === "/tabletop-showcase" &&
    new URLSearchParams(window.location.search).get("showcase") === "1") {
  const params = new URLSearchParams(window.location.search);
  const Showcase = params.get("animations") === "1"
    ? lazy(() => import("./tabletop/dev/AnimationReview"))
    : params.get("lab") === "1"
    ? lazy(() => import("./tabletop/dev/InteractionLab"))
    : lazy(() => import("./tabletop/dev/Showcase"));
  root.render(<Suspense fallback={<main>Loading sample table…</main>}><Showcase /></Suspense>);
} else {
  root.render(<App rendererMode={rendererMode} />);
}
