import { lazy, Suspense } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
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
const showGallery = window.location.pathname.replace(/\/+$/, "") === "/artwork/templates";
createRoot(document.getElementById("root")!).render(showGallery
  ? <Suspense fallback={<main>Loading artwork gallery…</main>}><ArtworkPublicGallery /></Suspense>
  : <App />);
