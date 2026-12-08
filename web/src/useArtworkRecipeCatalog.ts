import { useSyncExternalStore } from "react";
import { request } from "./api";
import { readArtworkCatalog, setArtworkCatalog, subscribeArtworkCatalog, type ArtworkRecipeCatalog } from "./artworkRecipeCatalog";

let subscribers = 0;
let timer: ReturnType<typeof setInterval>;
let loading = false;

async function refresh() {
  if (loading || document.visibilityState === "hidden") return;
  loading = true;
  try {
    const catalog = await request<ArtworkRecipeCatalog>("/api/v1/artwork/templates/recipe-catalog", {cache:"no-cache"});
    if (catalog.schema_version === 1) setArtworkCatalog(catalog);
  } catch {
    // Keep the last validated catalog available while the endpoint is unavailable.
  } finally {
    loading = false;
  }
}

function subscribe(notify: () => void) {
  const unsubscribe = subscribeArtworkCatalog(notify);
  subscribers += 1;
  if (subscribers === 1) {
    void refresh();
    window.addEventListener("focus", refresh);
    timer = setInterval(refresh, 30000);
  }
  return () => {
    unsubscribe();
    subscribers -= 1;
    if (subscribers === 0) {
      window.removeEventListener("focus", refresh);
      clearInterval(timer);
    }
  };
}

export function useArtworkRecipeCatalog() {
  return useSyncExternalStore(subscribe, readArtworkCatalog);
}
