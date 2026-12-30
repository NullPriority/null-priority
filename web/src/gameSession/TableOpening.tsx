import { createContext, useLayoutEffect, useState, type RefObject } from "react";
import styles from "./tableOpening.module.css";
import mark from "../../../docs/design/tabletop-ui-v2/null-mark.svg";

export const OpeningTable = createContext(false);

export function OpeningSurface({ progress, onContinue, onExit }: {
  progress: string;
  onContinue?: () => void;
  onExit?: () => void;
}) {
  const [slow, setSlow] = useState(false);
  useLayoutEffect(() => {
    const timer = window.setTimeout(() => setSlow(true), 8000);
    return () => window.clearTimeout(timer);
  }, []);
  return <section className={styles.cover} data-table-opening="">
    <div className={styles.seal}><img src={mark} alt="" /></div>
    <h1>Preparing your table</h1>
    <p role="status">{progress}</p>
    {slow && onContinue && <button type="button" onClick={onContinue}>Play while artwork loads</button>}
    {slow && onExit && <button type="button" onClick={onExit}>Return to lobby</button>}
  </section>;
}

// Watch the mounted prints, including the current face, approved artwork,
// and the final fallback. No second image list or speculative deck requests.
export function TableOpening({ host, expectHand, principal, reveal }: {
  host: RefObject<HTMLElement | null>;
  expectHand: boolean;
  principal: string;
  reveal: (principal: string) => void;
}) {
  const [progress, setProgress] = useState("");
  useLayoutEffect(() => {
    const deadline = window.setTimeout(() => reveal(principal), 30_000);
    return () => window.clearTimeout(deadline);
  }, [principal, reveal]);
  useLayoutEffect(() => {
    const root = host.current!;
    const owner = root.ownerDocument.defaultView!;
    const images = new WeakMap<HTMLImageElement, { src: string; ready: boolean }>();
    let disposed = false;
    let frame = 0;

    function decoded(image: HTMLImageElement) {
      const known = images.get(image);
      if (known?.src === image.src) return known.ready;
      const entry = { src: image.src, ready: false };
      images.set(image, entry);
      function settled() {
        if (disposed || images.get(image) !== entry) return;
        // Failed images are replaced by their own component. Wait for
        // that commit instead of presenting a broken thumbnail.
        entry.ready = image.complete && image.naturalWidth > 0;
        check();
      }
      void image.decode().then(settled, settled);
      return false;
    }

    function check() {
      if (disposed) return;
      const field = root.querySelector("#meridian-battlefield");
      const board = !!field && !field.querySelector("[data-scene-loading], [data-paint-pending], [data-scene-key][data-print-pending]")
        && (field.getAttribute("data-field-renderer") === "webgl" ||
          [...field.querySelectorAll<HTMLImageElement>("[data-scene-key] img")].map(decoded).every(Boolean));
      const cards = [...root.querySelectorAll("#meridian-hand [data-hand-print]")];
      const offers = [...root.querySelectorAll("#meridian-hand [data-zone-offer='cmd']")];
      const settled = (card: Element) => !card.querySelector("[data-print-pending]") &&
        [...card.querySelectorAll("img")].map(decoded).every(Boolean);
      // Start every decode before checking readiness, so prints load in parallel.
      const ready = cards.map(settled).every(Boolean);
      const commander = offers.map(settled).every(Boolean);
      const hand = (!expectHand || cards.length > 0) && ready && commander;
      setProgress([board ? "Battlefield ready" : "Preparing the battlefield",
        cards.length ? (ready ? "Hand ready" : "Building cache…") : expectHand ? "Dealing your hand" : "",
        commander ? "" : "Loading commander"].filter(Boolean).join(" · "));

      if (!board || !hand) {
        owner.cancelAnimationFrame(frame);
        frame = 0;
      } else if (!frame) {
        // Allow a complete paint after the final decode and the renderer's
        // first frame. A print swap during either frame cancels the reveal.
        frame = owner.requestAnimationFrame(() => {
          frame = owner.requestAnimationFrame(() => reveal(principal));
        });
      }
    }

    const observer = new MutationObserver(check);
    observer.observe(root, { subtree: true, childList: true, attributes: true,
      attributeFilter: ["src", "data-scene-loading", "data-paint-pending", "data-field-renderer", "data-print-pending"] });
    // The table is inert, but document shortcuts also listen outside it.
    const block = (event: KeyboardEvent) => event.stopImmediatePropagation();
    owner.addEventListener("keydown", block, true);
    check();
    return () => {
      disposed = true;
      observer.disconnect();
      owner.cancelAnimationFrame(frame);
      owner.removeEventListener("keydown", block, true);
    };
  }, [host, principal, expectHand, reveal]);

  return <OpeningSurface progress={progress} onContinue={() => reveal(principal)} />;
}
