import { lazy, Suspense, useCallback, useEffect, useRef, useState, type PointerEvent } from "react";
import { preload } from "react-dom";
import { interfaceSound } from "../tabletop/audio/interfaceSound";
import { CardInspect, CardPrint, CardTags } from "./CardInspect";
import { printUrl } from "./campaignPrint";
import type { PackRevealProps } from "./presentation";
import { SceneBoundary, useReducedMotion } from "./scene/SceneSupport";
import { clamp, openingMs, type Flight, type Speed } from "./scene/packMotion";
import "./PackReveal.css";

export type { PackRevealProps, CampaignPack, CampaignCard } from "./presentation";
const loadStage = () => import("./scene/Wrapper");
const Wrapper = lazy(loadStage);
const motionKey = "np.campaign.pack-motion";
function readSpeed(): Speed {
  try {
    const saved = localStorage.getItem(motionKey);
    if (saved === "fast" || saved === "still") return saved;
  } catch { /* Private windows can disable preference storage. */ }
  return "full";
}

// This module is part of the lazy campaign route. Fetch code during an idle turn,
// without opening a context, loading a private reward or delaying the starter gallery.
if (typeof window !== "undefined" && "requestIdleCallback" in window) {
  window.requestIdleCallback(() => {
    if (!document.hidden && readSpeed() !== "still" && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
      void loadStage().catch(() => {}); // The actual mount has its own failure boundary.
    }
  }, {timeout:900});
}

export function PackReveal({ pack, onContinue, onEditDeck, busy = false, preview, replay, className }: PackRevealProps) {
  const reduced = useReducedMotion();
  const [speed, setSpeed] = useState<Speed>(readSpeed);
  const [graphics, setGraphics] = useState<"loading" | "ready" | "flat">("loading");
  const [flight, setFlight] = useState<Flight>();
  const [finished, setFinished] = useState<string>();
  const [inspection, setInspection] = useState<{ id: string; index: number }>();
  const first = useRef<HTMLButtonElement>(null);
  const stage = useRef<HTMLDivElement>(null);
  const open = useRef<HTMLButtonElement>(null);
  const press = useRef<number | undefined>(undefined);
  const pull = useRef(0);
  const skipClick = useRef(false);
  const watchFocus = useRef(false);
  const focusCards = useRef(false);
  const ready = useCallback(() => setGraphics(current => current === "flat" ? current : "ready"), []);
  const fallback = useCallback(() => setGraphics("flat"), []);
  const active = flight?.id === pack.id ? flight : undefined;
  const revealed = finished === pack.id;
  const motion = reduced ? "still" : speed;
  const flat = graphics === "flat" || motion === "still";
  const opening = !revealed && !!active;
  for (const card of pack.cards) {
    const url = printUrl(card);
    if (url) preload(url, { as:"image" });
  }
  const finish = useCallback(() => {
    setFinished(pack.id);
    setFlight(undefined);
  }, [pack.id]);

  // Reuse the renderer for consecutive packs, never a previous receipt's unfinished animation.
  useEffect(() => {
    pull.current = 0;
    press.current = undefined;
    watchFocus.current = false;
    setFlight(old => old?.id === pack.id ? old : undefined);
    setFinished(old => old === pack.id ? old : undefined);
    setInspection(old => old?.id === pack.id ? old : undefined);
  }, [pack.id]);
  useEffect(() => {
    if (motion === "still") setGraphics(old => old === "ready" ? "loading" : old);
  }, [motion]);

  useEffect(() => {
    if (!active) return;
    if (flat || document.hidden) { finish(); return; }
    if (active.start === undefined && graphics === "ready") {
      const start = performance.now() - active.duration * active.fraction;
      setFlight(current => current === active ? { ...current,start } : current);
      return;
    }
    const hidden = () => { if (document.hidden) finish(); };
    document.addEventListener("visibilitychange", hidden);
    const start = active.start;
    if (start === undefined) {
      // A driver that never paints must not block the already-saved cards.
      const limit = window.setTimeout(finish, 4800);
      return () => {
        window.clearTimeout(limit);
        document.removeEventListener("visibilitychange",hidden);
      };
    }
    const timer = window.setTimeout(finish, Math.max(0, start + active.duration - performance.now()));
    const cue = (at: number, sound: "deal" | "shuffle") => window.setTimeout(() => {
      if (!document.hidden) interfaceSound(sound);
    }, Math.max(0, start + active.duration * at - performance.now()));
    const tear = cue(.145,"shuffle");
    const deal = cue(pack.boss ? .33 : .488,"deal");
    return () => {
      document.removeEventListener("visibilitychange", hidden);
      window.clearTimeout(timer);
      window.clearTimeout(tear);
      window.clearTimeout(deal);
    };
  }, [active, finish, flat, graphics, pack.boss]);

  useEffect(() => {
    if (revealed && focusCards.current) {
      focusCards.current = false;
      first.current?.focus({ preventScroll: true });
      first.current?.scrollIntoView({ block: "nearest", behavior: "instant" });
    } else if (opening && watchFocus.current) {
      watchFocus.current = false;
      open.current?.focus({ preventScroll:true });
    }
  }, [opening,revealed]);
  function reveal(immediate: boolean, fraction = 0) {
    focusCards.current = true;
    if (immediate || flat || active) { finish(); return; }
    const bounds = stage.current?.getBoundingClientRect();
    if (bounds && (bounds.top < 0 || bounds.bottom > window.innerHeight)) {
      stage.current?.scrollIntoView({ block: "center", behavior: "instant" });
    }
    const duration = openingMs(!!pack.boss, speed);
    setFinished(undefined);
    // Starting the clock before the driver paints used to discard the seal and peel on cold loads.
    const start = graphics === "ready" ? performance.now() - fraction * duration : undefined;
    setFlight({ id:pack.id, start, duration, fraction });
  }

  function drag(event: PointerEvent<HTMLButtonElement>) {
    if (press.current == null || !event.currentTarget.hasPointerCapture(event.pointerId)) return;
    const amount = clamp((event.clientX-press.current)/Math.min(125, event.currentTarget.clientWidth*.33));
    pull.current = amount * (pack.boss ? .113 : .17);
  }
  function again() {
    watchFocus.current = true;
    reveal(false);
  }

  const cards = pack.cards;
  const caption = preview ? "Example cards only. Your collection stays unchanged." :
    replay ? "Replay only. No additional cards or gold." : "These rewards are already saved.";
  return <section className={["ember-pack", className].filter(Boolean).join(" ")} aria-label={pack.title}
    data-pack-view={revealed ? "revealed" : opening ? "opening" : "sealed"}
    data-playback={opening ? active?.start === undefined ? "preparing" : "playing" : undefined}
    data-renderer={flat ? "flat" : graphics} data-boss={pack.boss || undefined} data-theme={pack.theme}
    data-preview={preview || undefined} data-replay={replay || undefined} data-speed={motion}>
    <header>
      <div>
        <span>{preview ? "Example" : replay ? "Replay" : "The Ember March"} · {pack.boss ? "Boss spoils · " : ""}{cards.length} cards</span>
        <h2>{pack.title}</h2>
      </div>
      {!revealed && (reduced ? <span>Reduced motion</span> : <label>Reveal speed
        <select value={speed} disabled={opening} onChange={event => {
          const next = event.currentTarget.value as Speed;
          setSpeed(next);
          try { localStorage.setItem(motionKey, next); } catch { /* Keep this session's choice. */ }
        }}>
          <option value="full">Cinematic</option>
          <option value="fast">Fast reveal</option>
          <option value="still">No motion</option>
        </select>
      </label>)}
    </header>
    <div className="ember-pack-surface" ref={stage}>
      {!flat && <SceneBoundary onUnavailable={fallback}>
        <Suspense fallback={null}>
          <Wrapper pack={pack} flight={active} pull={pull} finished={revealed} onReady={ready} onUnavailable={fallback} />
        </Suspense>
      </SceneBoundary>}
      {!revealed && (flat || graphics !== "ready") && <div className="ember-sealed" aria-hidden="true">
        <span>Null Priority</span><strong>The Ember March</strong><span>✦</span>
      </div>}
      {!revealed && <button type="button" className="ember-open" ref={open}
        onPointerDown={event => {
          skipClick.current = false;
          if (opening || flat || !event.isPrimary || event.button !== 0) return;
          press.current = event.clientX;
          event.currentTarget.setPointerCapture(event.pointerId);
        }}
        onPointerMove={drag}
        onPointerUp={event => {
          drag(event);
          if (press.current != null && pull.current > .04) {
            skipClick.current = true;
            reveal(false,pull.current);
          }
          press.current = undefined;
          pull.current = 0;
        }}
        onPointerCancel={() => { press.current = undefined; pull.current = 0; }}
        onClick={event => {
          if (!skipClick.current || event.detail === 0) reveal(false);
          skipClick.current = false;
        }}>
        <span>{opening ? "Skip animation" : "Open pack"}</span>
      </button>}
      {revealed && <ol className="ember-rewards" aria-label="Cards in this pack">
        {cards.map((card, index) => <li key={index}>
          <button type="button" ref={index === 0 ? first : undefined}
            onPointerMove={event => {
              if (motion === "still" || event.pointerType !== "mouse") return;
              const node = event.currentTarget;
              const rect = node.getBoundingClientRect();
              const x = clamp((event.clientX - rect.left) / rect.width);
              const y = clamp((event.clientY - rect.top) / rect.height);
              node.style.setProperty("--tilt-x", ((.5-y)*8) + "deg");
              node.style.setProperty("--tilt-y", ((x-.5)*10) + "deg");
              node.style.setProperty("--shine", (x*130-15) + "%");
            }}
            onClick={() => setInspection({ id: pack.id, index })}>
            <CardPrint card={card} />
            <span><strong>{card.name}</strong><CardTags card={card} /></span>
          </button>
        </li>)}
      </ol>}
    </div>
    <footer>
      <span role="status">{preview || replay ? caption : revealed ? "Select a card to inspect it." : opening
        ? "Opening your pack…" : caption}</span>
      {revealed ? <div>
        {!flat && <button type="button" disabled={busy} onClick={again}>Watch again</button>}
        {!preview && onEditDeck && <button type="button" disabled={busy} onClick={onEditDeck}>Edit deck</button>}
        <button type="button" disabled={busy} onClick={onContinue}>{preview ? "Close preview" : "Continue"}</button>
      </div> : !opening && <button type="button" onClick={() => reveal(true)}>Show cards now</button>}
    </footer>
    {revealed && inspection?.id === pack.id && cards[inspection.index] &&
      <CardInspect cards={cards} index={inspection.index} onChoose={index => setInspection({ id: pack.id, index })}
        onClose={() => setInspection(undefined)} />}
  </section>;
}
