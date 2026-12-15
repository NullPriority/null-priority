import { lazy, Suspense } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import { ARTWORK_GALLERY_PATH } from "./lobbyRoutes";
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

const ArtworkPublicGallery = lazy(() => import("./ArtworkPublicGallery"));
const showGallery = window.location.pathname.replace(/\/+$/, "") === ARTWORK_GALLERY_PATH.slice(0, -1);
const rendererMode = tableRendererMode(import.meta.env.VITE_TABLETOP_ENABLED, import.meta.env.VITE_TABLETOP_DUAL_RENDERER);
if (rendererMode !== "classic" && window.location.pathname === "/tabletop/") {
  window.history.replaceState(window.history.state, "", "/tabletop" + window.location.search + window.location.hash);
}
const root = createRoot(document.getElementById("root")!);
if (import.meta.env.DEV && window.location.pathname === "/tabletop-showcase" &&
    new URLSearchParams(window.location.search).get("showcase") === "1") {
  const Showcase = lazy(() => import("./tabletop/dev/Showcase"));
  root.render(<Suspense fallback={<main>Loading sample table…</main>}><Showcase /></Suspense>);
} else {
  root.render(showGallery
    ? <Suspense fallback={<main>Loading artwork gallery…</main>}><ArtworkPublicGallery /></Suspense>
    : <App rendererMode={rendererMode} />);
}
