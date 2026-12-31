import { useArtworkSession } from "./ArtworkSession";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { ArtworkCardFace, type ArtworkFace } from "./ArtworkCardFace";
import type { ArtworkFrameSpec } from "./artwork-frame";
import { artworkPreviewSource, type ArtworkPixels } from "./artworkPreview";
import { useArtworkHover } from "./ArtworkHover";
import { fetchSameOriginBlob } from "./fetchSameOriginBlob";
import "./deck-card-artwork.css";

export type SharedArtworkFace = {
  name: string;
  oracle?: string;
  face?: number;
  image_url: string;
  card?: ArtworkFace;
  frame?: ArtworkFrameSpec;
};
export type DeckCardArtSource = SharedArtworkFace | { privatePath: string };
type LoadedArtwork = { src: string; card?: ArtworkFace; frame?: ArtworkFrameSpec };

function artworkKey(source: DeckCardArtSource) {
  return "privatePath" in source ? source.privatePath : source.image_url;
}

function readImage(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = reject;
    reader.readAsDataURL(blob);
  });
}

function makeArtworkCache(readArtworkPreview: ReturnType<typeof useArtworkSession>["preview"]) {
  const maxBytes = 32 * 1024 * 1024;
  const assets = new Map<string, { art: LoadedArtwork; expires: number }>();
  const pending = new Map<string, Promise<LoadedArtwork>>();
  let bytes = 0;
  let warming = 0;

  function get(source: DeckCardArtSource) {
    const hit = assets.get(artworkKey(source));
    return hit && hit.expires > Date.now() ? hit.art : undefined;
  }

  function load(source: DeckCardArtSource) {
    const key = artworkKey(source);
    const hit = get(source);
    if (hit) return Promise.resolve(hit);
    const existing = pending.get(key);
    if (existing) return existing;
    const owner = "privatePath" in source;
    const read = owner
      ? readArtworkPreview<ArtworkPixels & { card: ArtworkFace; frame?: ArtworkFrameSpec; crop?: ArtworkFace["crop"] }>(
        source.privatePath,
      ).then(({ card, frame, crop, ...pixels }) => {
        const src = artworkPreviewSource(pixels);
        if (!src) throw new Error("Artwork unavailable");
        return { src, card: { ...card, crop }, frame };
      })
      : fetchSameOriginBlob(source.image_url, {
        cache: "no-store",
        credentials: "same-origin",
        headers: { Accept: "image/webp" },
        errorMessage: "Artwork unavailable",
      }).then(readImage)
        .then((src) => ({ src, card: source.card, frame: source.frame }));
    const promise = read.then((art) => {
      bytes -= assets.get(key)?.art.src.length ?? 0;
      assets.delete(key);
      // A public share can be revoked while a tab is open. Reuse briefly within this view only.
      assets.set(key, { art, expires: Date.now() + (owner ? 120_000 : 5_000) });
      bytes += art.src.length;
      while (bytes > maxBytes || assets.size > 24) {
        const oldest = assets.entries().next().value!;
        bytes -= oldest[1].art.src.length;
        assets.delete(oldest[0]);
      }
      return art;
    }).finally(() => pending.delete(key));
    pending.set(key, promise);
    return promise;
  }

  return {
    get, load,
    warm(source: DeckCardArtSource) {
      if (warming >= 2 || pending.has(artworkKey(source)) || get(source)) return;
      warming++;
      void load(source).catch(() => undefined).finally(() => warming--);
    },
  };
}

export function useDeckArtworkCache() {
  const { preview } = useArtworkSession();
  const [cache] = useState(() => makeArtworkCache(preview));
  return cache;
}
export type DeckArtworkCache = ReturnType<typeof makeArtworkCache>;

export function DeckCardArtwork({ source, fallback, label, lazy = false, pending = false, cache }: {
  source?: DeckCardArtSource;
  fallback?: ReactNode;
  label: string;
  lazy?: boolean;
  pending?: boolean;
  cache?: DeckArtworkCache;
}) {
  const isolated = useDeckArtworkCache();
  const images = cache ?? isolated;
  const host = useRef<HTMLDivElement>(null);
  const [visible, setVisible] = useState(!lazy);
  const [resolved, setResolved] = useState<{ key: string; art: LoadedArtwork }>();
  const [loaded, setLoaded] = useState("");
  const [failed, setFailed] = useState("");
  const key = source ? artworkKey(source) : "";
  const art = resolved && resolved.key === key ? resolved.art : source && images.get(source);
  const hover = useArtworkHover(failed !== key ? art?.src : undefined);

  useEffect(() => {
    const element = host.current;
    if (!key || visible || !element) return;
    if (!("IntersectionObserver" in window)) { setVisible(true); return; }
    const observer = new IntersectionObserver(([entry]) => {
      if (entry?.isIntersecting) { setVisible(true); observer.disconnect(); }
    }, { rootMargin: "120px" });
    observer.observe(element);
    return () => observer.disconnect();
  }, [key, visible]);

  useEffect(() => {
    if (!source || !visible) return;
    let current = true;
    void images.load(source).then((art) => {
      if (current) { setFailed(""); setResolved({ key, art }); }
    }).catch(() => { if (current) setFailed(key); });
    return () => { current = false; };
    // The URL contains the exact owner revision or public grant, as well as face identity.
  }, [key, visible, images]);

  const placeholder = !lazy ? <span role="status">Loading artwork…</span> : null;
  if (!source && !pending) return fallback;
  const showCustom = Boolean(art && loaded === key && failed !== key);
  return <div ref={host} className="deck-custom-art" data-custom-ready={showCustom || undefined} {...hover.pointerHandlers}>
    {hover.preview}
    {!showCustom && (key && failed === key ? fallback ?? <span>Artwork unavailable</span> : placeholder)}
    {art && failed !== key && <div className="deck-custom-art-image" key={key} aria-hidden={!showCustom || undefined}>
      {art.card ? <ArtworkCardFace face={art.card} src={art.src} frameSpec={art.frame}
        onLoad={() => setLoaded(key)} onError={() => setFailed(key)} /> :
        <img src={art.src} alt={label + " artwork"} decoding="async" onLoad={() => setLoaded(key)} onError={() => setFailed(key)} />}
    </div>}
  </div>;
}
