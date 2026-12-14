import { createContext, type ReactNode, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { JsonValue } from "../../generated/protocol";
import type { HoverPreviewOptions } from "../../tabletop/renderingOptions";
import { activeInspection, endInspection, sameInspection } from "./inspectionState.ts";
import type { InspectionReference, InspectionRole, InspectionScope, InspectionState, InspectionTarget } from "./inspectionState.ts";

type Target = InspectionTarget<HTMLElement>;
type Candidate = Readonly<{ card: JsonValue; incarnation: string; scope: InspectionScope }>;

type InspectionChannel = Readonly<{
  begin(ref: string, role: InspectionRole, source: HTMLElement, scope?: InspectionScope): symbol | undefined;
  end(token: symbol): void;
  togglePin(ref?: string, anchor?: HTMLElement): void;
  clearPin(): void;
  hold(held: boolean): void;
  shouldAnnounceUpdate(ref: string): boolean;
}>;

export const InspectionContext = createContext<InspectionChannel | null>(null);
export const HoverPreviewContext = createContext<HoverPreviewOptions | null>(null);

export function TableInspectionScope({ enabled, channel, options, children }: {
  enabled: boolean;
  channel: InspectionChannel;
  options: HoverPreviewOptions;
  children: ReactNode;
}) {
  return <InspectionContext.Provider value={enabled ? channel : null}>
    <HoverPreviewContext.Provider value={enabled ? options : null}>{children}</HoverPreviewContext.Provider>
  </InspectionContext.Provider>;
}

export function useInspectionHoldShortcut(channel: InspectionChannel, enabled: boolean, toggle = false) {
  useEffect(() => {
    if (!enabled) return;
    let held = false;
    function release() {
      if (!held) return;
      held = false;
      channel.hold(false);
    }
    function keydown(event: KeyboardEvent) {
      if (held && event.key === "Escape") { release(); return; }
      if (event.key !== "Alt" || event.repeat || event.defaultPrevented || event.isComposing
        || event.ctrlKey || event.metaKey || event.shiftKey || document.querySelector("dialog:modal, [aria-modal='true']")) return;
      if (event.target instanceof HTMLElement
        && (event.target.isContentEditable || event.target.closest("input, textarea, select"))) return;
      event.preventDefault();
      if (toggle && held) { release(); return; }
      held = true;
      channel.hold(true);
    }
    function keyup(event: KeyboardEvent) {
      if (event.key !== "Alt" || !held) return;
      event.preventDefault();
      if (!toggle) release();
    }
    window.addEventListener("keydown", keydown);
    window.addEventListener("keyup", keyup);
    window.addEventListener("blur", release);
    return () => {
      window.removeEventListener("keydown", keydown);
      window.removeEventListener("keyup", keyup);
      window.removeEventListener("blur", release);
      release();
    };
  }, [channel, enabled, toggle]);
}

export function useInspectionOwner(
  session: string,
  resolve: (ref: string, scope: InspectionScope) => Candidate | undefined,
) {
  const [state, setState] = useState<InspectionState<HTMLElement>>({});
  const allowed = (row: InspectionReference) => {
    if (row.session !== session) return false;
    const candidate = resolve(row.ref, row.scope);
    return candidate?.incarnation === row.incarnation;
  };
  const active = activeInspection(state, allowed);
  const contextual = active && (active.token === state.hover?.token || state.held && active.token === state.lock?.token) ? active : undefined;
  const pinned = state.pin && allowed(state.pin) ? state.pin : undefined;
  const reading = state.reading && allowed(state.reading) ? state.reading : undefined;
  const companionReading = state.held && active?.scope === "public-companion" ? active : state.companionReading;
  const latest = useRef({ session, resolve, active, pinned });
  useLayoutEffect(() => { latest.current = { session, resolve, active, pinned }; }, [session, resolve, active, pinned]);
  const channel = useMemo<InspectionChannel>(() => ({
    begin(ref, role, anchor, scope = "main") {
      const { session, resolve } = latest.current;
      const candidate = resolve(ref, scope);
      if (!candidate) return undefined;
      const token = Symbol();
      const reference = { ref, scope, session, incarnation: candidate.incarnation };
      const hover = { ...reference, role, anchor, token };
      setState(previous => ({
        ...previous,
        hover,
        lock: previous.held ? previous.lock ?? hover : undefined,
        reading: scope === "main" && role !== "choice" && role !== "mention" ? reference : previous.reading,
        companionReading: scope === "public-companion" ? reference : previous.companionReading,
      }));
      return token;
    },
    end(token) {
      setState(previous => endInspection(previous, token));
    },
    togglePin(ref, anchor) {
      const { active, resolve, session } = latest.current;
      const card = ref && anchor ? resolve(ref, "main") : undefined;
      const target = active ?? (card && ref && anchor ? {
        ref, anchor, token: Symbol(), role: "zone" as const, scope: "main" as const,
        incarnation: card.incarnation, session,
      } : undefined);
      if (!target) return;
      setState(previous => ({
        ...previous,
        pin: previous.pin && sameInspection(previous.pin, target) ? undefined : target,
      }));
    },
    clearPin() {
      setState(previous => previous.pin ? { ...previous, pin: undefined } : previous);
    },
    shouldAnnounceUpdate(ref) {
      const { active, pinned } = latest.current;
      if (pinned?.ref === ref) return true;
      return active?.ref === ref && active.anchor.contains(active.anchor.ownerDocument.activeElement);
    },
    hold(held) {
      setState(previous => Boolean(previous.held) === held ? previous
        : { ...previous, held, lock: held ? latest.current.active : undefined });
    },
  }), []);
  useEffect(() => {
    if (!contextual) return;
    const owner = contextual.anchor.ownerDocument.defaultView;
    if (!owner) return;
    const dismiss = () => channel.end(contextual.token);
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape" && !event.isComposing) dismiss();
    }
    const visibility = typeof owner.IntersectionObserver === "function"
      ? new owner.IntersectionObserver(entries => {
        if (entries.some(entry => !entry.isIntersecting)) dismiss();
      }) : undefined;
    visibility?.observe(contextual.anchor);
    owner.addEventListener("keydown", onKey, true);
    return () => {
      visibility?.disconnect();
      owner.removeEventListener("keydown", onKey, true);
    };
  }, [channel, contextual]);
  return { channel, contextual, pinned, card: active && resolve(active.ref, active.scope)?.card,
    readingCard: !state.held && reading ? resolve(reading.ref, reading.scope)?.card : undefined,
    companionCard: companionReading && allowed(companionReading)
      ? resolve(companionReading.ref, companionReading.scope)?.card : undefined,
    locked: Boolean(state.held && state.lock) };
}

export function useInspectionAnchor(ref: string, role: InspectionRole, scope?: InspectionScope) {
  const channel = useContext(InspectionContext);
  const tokens = useRef<{ hover?: symbol; focus?: symbol }>({});
  function enter(source: HTMLElement, kind: "hover" | "focus") {
    const owner = source.closest(".detached-table") ? "public-companion" : scope;
    tokens.current[kind] = channel?.begin(ref, role, source, owner);
  }
  function leave(kind: "hover" | "focus") {
    const token = tokens.current[kind];
    tokens.current[kind] = undefined;
    if (token) channel?.end(token);
  }
  useLayoutEffect(() => () => {
    for (const token of Object.values(tokens.current)) if (token) channel?.end(token);
  }, [channel]);
  return { channel, enter, leave };
}

export function useBoardInspection(channel: InspectionChannel, loopPlayback: boolean) {
  const boardTokens = useRef(new Map<HTMLElement, symbol>());
  function inspectBoard(ref: string, anchor: HTMLButtonElement, entered: boolean) {
    const previous = boardTokens.current.get(anchor);
    if (previous) {
      channel.end(previous);
      boardTokens.current.delete(anchor);
    }
    if (!entered || loopPlayback) return;
    const token = channel.begin(ref, "field", anchor);
    if (token) boardTokens.current.set(anchor, token);
  }
  return inspectBoard;
}
