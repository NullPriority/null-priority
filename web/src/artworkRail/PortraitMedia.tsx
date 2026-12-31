import { memo, useEffect, useRef, useState } from "react";
import { ArtworkCardFace } from "../ArtworkCardFace";
import { useArtworkHover } from "../ArtworkHover";
import { useArtworkSession } from "../ArtworkSession";
import { cardImageUrl } from "../CardSurface";
import type { DeckPrinting } from "../api";
import { artworkPreviewSource, type ArtworkPreviewWidth } from "../artworkPreview";
import type { Portrait, WorkFace } from "./model";

export function usePortrait(url: string | undefined, known?: Portrait, previousSource?: string, imageKey?: string,
    width: ArtworkPreviewWidth = 976) {
  const { preview: readArtworkPreview } = useArtworkSession();
  const identity = url ? imageKey ?? url : undefined;
  const [record, setRecord] = useState<{ identity: string; url: string; portrait?: Portrait }>();
  useEffect(() => {
    if (!url || !identity) return;
    if (known) {
      setRecord({ identity, url, portrait: known });
      return;
    }
    if (record?.identity === identity && record.portrait) return;
    const controller = new AbortController();
    void readArtworkPreview<Portrait>(url, controller.signal, width).then(portrait => {
      if (!controller.signal.aborted) setRecord({ identity, url, portrait });
    }).catch(() => { if (!controller.signal.aborted) setRecord({ identity, url }); });
    return () => controller.abort();
  }, [url, known, identity, width]);
  if (known && url) return { url, portrait: known };
  if (record?.identity === identity || (previousSource && record?.url === previousSource)) return record;
}

export const PortraitImage = memo(function PortraitImage({ portrait }: { portrait: Portrait }) {
  const src = artworkPreviewSource(portrait);
  return src ? <ArtworkCardFace face={{ ...portrait.card, crop: portrait.crop }} frameSpec={portrait.frame} src={src} /> : null;
});

export function RailFaceImage({ face, source, printing, known, previousSource, imageKey }: {
  face: WorkFace; source?: string; printing?: DeckPrinting; known?: Portrait; previousSource?: string; imageKey?: string;
}) {
  const { preview: readArtworkPreview } = useArtworkSession();
  const tile = useRef<HTMLDivElement>(null);
  const [visible, setVisible] = useState(false);
  const [detail, setDetail] = useState<{ key: string; src: string }>();
  useEffect(() => {
    if (!tile.current || visible) return;
    const observer = new IntersectionObserver(entries => {
      if (entries.some(entry => entry.isIntersecting)) {
        setVisible(true);
        observer.disconnect();
      }
    }, { rootMargin: "200px" });
    observer.observe(tile.current);
    return () => observer.disconnect();
  }, [visible]);
  const image = usePortrait(visible || known ? source : undefined, known, previousSource, imageKey, 488);
  const selectedPrint = printing ?? face.card.printing;
  const requested = selectedPrint ? cardImageUrl({ n: face.name, cid: face.oracle, printing: { ...selectedPrint } },
    "normal", face.index, { preview: true, allowDefault: false }) : undefined;
  const legacyPreview = /^(plist|plst|mb1)$/i.test(selectedPrint?.set_code ?? "");
  const [failedPrinting, setFailedPrinting] = useState<string>();
  const [failedDefault, setFailedDefault] = useState<string>();
  const defaultImage = cardImageUrl({ n: face.name, cid: face.oracle }, "normal", face.index, { preview: true });
  const substituted = Boolean(requested && requested === failedPrinting && requested !== defaultImage);
  // The tile and its hover are illustrative. Keep the selected generation input exact.
  const displayImage = substituted ? defaultImage : requested ?? defaultImage;
  const original = displayImage === failedDefault ? undefined : displayImage;
  const detailKey = source ? imageKey ?? source : undefined;
  const large = detail && detail.key === detailKey ? detail.src : undefined;
  const thumbnail = image?.portrait && artworkPreviewSource(image.portrait);
  const hover = useArtworkHover(thumbnail ? large ?? thumbnail : source && !image ? undefined : original);
  const canEnlarge = Boolean(thumbnail && hover.active && !known && !large);
  useEffect(() => {
    if (!canEnlarge || !source || !detailKey) return;
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      void readArtworkPreview<Portrait>(source, controller.signal).then(portrait => {
        const src = artworkPreviewSource(portrait);
        if (src && !controller.signal.aborted) setDetail({ key: detailKey, src });
      }).catch(() => undefined);
    }, 150);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [canEnlarge, source, detailKey]);
  return <div className="workbench-card-image" ref={tile} {...hover.pointerHandlers}>
    {hover.preview}
    {image?.portrait ? <PortraitImage portrait={image.portrait} />
      : source && !image ? <span>Loading artwork…</span>
      : original ? <>
        <img key={original} src={original} alt={face.name} loading="lazy"
          onError={() => original === defaultImage ? setFailedDefault(original) : setFailedPrinting(original)} />
        {substituted ? <span className="workbench-printing-notice">Default image · Printing unavailable</span>
          : legacyPreview && <span className="workbench-printing-notice">Preview · Verify printing</span>}
      </> : <span>Image unavailable · {face.name}</span>}
  </div>;
}
