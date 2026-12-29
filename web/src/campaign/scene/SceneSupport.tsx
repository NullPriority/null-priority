import { Component, type ReactNode, useSyncExternalStore } from "react";

const reducedQuery = "(prefers-reduced-motion: reduce)";

function subscribe(listener: () => void) {
  const media = window.matchMedia(reducedQuery);
  media.addEventListener("change", listener);
  return () => media.removeEventListener("change", listener);
}

export function useReducedMotion() {
  return useSyncExternalStore(subscribe, () => window.matchMedia(reducedQuery).matches, () => true);
}

/** Keep native controls outside the boundary, including when a deferred renderer import fails. */
export class SceneBoundary extends Component<{ children: ReactNode; onUnavailable: () => void }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  componentDidCatch() { this.props.onUnavailable(); }
  render() { return this.state.failed ? null : this.props.children; }
}

export type StageEvents = {
  onReady: () => void;
  onUnavailable: () => void;
};
