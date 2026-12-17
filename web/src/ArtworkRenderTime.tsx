import { useEffect, useState } from "react";

export function ArtworkRenderTime({ started, name }: { started?: number; name: string }) {
  // Some older jobs and deck-wide runs have no server start time.
  const [observed] = useState(Date.now);
  const [now, setNow] = useState(observed);
  useEffect(() => {
    const interval = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(interval);
  }, []);
  const seconds = Math.max(0, Math.floor((now - (started ?? observed)) / 1000));
  return <span role="timer" aria-label={"Render time for " + name}
    style={{ fontVariantNumeric: "tabular-nums" }}>
    {Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, "0")}
  </span>;
}
