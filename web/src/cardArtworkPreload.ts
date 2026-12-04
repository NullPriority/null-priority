import { useEffect, useRef } from "react";

const artworkPreloadConcurrency = 4;

export function useArtworkPreload(urls: readonly (string | undefined)[]) {
  const warmed = useRef(new Set<string>());
  const key = JSON.stringify([...new Set(urls.filter(Boolean))]);
  useEffect(() => {
    const queue = (JSON.parse(key) as string[]).filter((url) => !warmed.current.has(url));
    const loading = new Set<HTMLImageElement>();
    let cursor = 0;
    let stopped = false;

    async function warm() {
      while (!stopped && cursor < queue.length) {
        const url = queue[cursor++];
        const image = new Image();
        image.fetchPriority = "low";
        loading.add(image);
        image.src = url;
        try {
          await image.decode();
        } catch {
          // The tile handles unavailable crops and tries the full card image when shown.
        }
        loading.delete(image);
        if (!stopped) warmed.current.add(url);
      }
    }

    for (let worker = 0; worker < Math.min(artworkPreloadConcurrency, queue.length); worker++) {
      void warm();
    }
    return () => {
      stopped = true;
      for (const image of loading) image.removeAttribute("src");
    };
  }, [key]);
}
