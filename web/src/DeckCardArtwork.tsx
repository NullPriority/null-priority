import { type ReactNode, useEffect, useRef, useState } from "react";
import { request } from "./api";
import { ArtworkCardFace, type ArtworkFace } from "./ArtworkCardFace";
import type { ArtworkFrameSpec } from "./artwork-frame";
import "./deck-card-artwork.css";

export type SharedArtworkFace = {
  name: string;
  oracle?: string;
  face?: number;
  image_url: string;
  card?: ArtworkFace;
  frame?: ArtworkFrameSpec;
};
type DeckCardArtSource = SharedArtworkFace | { privatePath: string };
type LoadedArtwork = { src: string; card?: ArtworkFace; frame?: ArtworkFrameSpec };
type PrivateArtwork = LoadedArtwork & { path: string };

export function DeckCardArtwork({ source, fallback, label, lazy = false }: {
  source?: DeckCardArtSource;
  fallback?: ReactNode;
  label: string;
  lazy?: boolean;
}) {
  const host = useRef<HTMLDivElement>(null);
  const [visible, setVisible] = useState(!lazy);
  const [privateArtwork, setPrivateArtwork] = useState<PrivateArtwork>();
  const [loaded, setLoaded] = useState("");
  const [failed, setFailed] = useState("");
  const privatePath = source && "privatePath" in source ? source.privatePath : undefined;
  const shared = source && "image_url" in source ? source : undefined;
  const art = shared ? { src: shared.image_url, card: shared.card, frame: shared.frame }
    : privateArtwork && privateArtwork.path === privatePath ? privateArtwork : undefined;
  const key = privatePath ?? shared?.image_url ?? "";

  useEffect(() => {
    const element = host.current;
    if (!privatePath || visible || !element) return;
    if (!("IntersectionObserver" in window)) { setVisible(true); return; }
    const observer = new IntersectionObserver(([entry]) => {
      if (entry?.isIntersecting) { setVisible(true); observer.disconnect(); }
    }, { rootMargin: "120px" });
    observer.observe(element);
    return () => observer.disconnect();
  }, [privatePath, visible]);

  useEffect(() => {
    if (!privatePath || !visible) return;
    const controller = new AbortController();
    void request<{ png: string; card: ArtworkFace; frame?: ArtworkFrameSpec; crop?: ArtworkFace["crop"] }>(
      privatePath, { signal: controller.signal },
    ).then(({ png, card, frame, crop }) => {
      if (!controller.signal.aborted) {
        setPrivateArtwork({ path: privatePath, src: "data:image/png;base64," + png, card: { ...card, crop }, frame });
      }
    }).catch(() => { if (!controller.signal.aborted) setFailed(privatePath); });
    return () => controller.abort();
  }, [privatePath, visible]);

  if (!source) return fallback;
  const showCustom = Boolean(art && loaded === key && failed !== key);
  const load = () => setLoaded(key);
  const fail = () => setFailed(key);
  const loading = lazy && shared ? "lazy" : "eager";
  return <div ref={host} className="deck-custom-art" data-custom-ready={showCustom || undefined}>
    {!showCustom && (fallback ?? (failed === key ? <span>Artwork unavailable</span> : null))}
    {art && failed !== key && <div className="deck-custom-art-image" key={key} aria-hidden={!showCustom || undefined}>
      {art.card ? <ArtworkCardFace face={art.card} src={art.src} frameSpec={art.frame}
        loading={loading} onLoad={load} onError={fail} /> :
        <img src={art.src} alt={label + " artwork"} loading={loading} decoding="async" onLoad={load} onError={fail} />}
    </div>}
  </div>;
}
