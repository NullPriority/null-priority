import { useEffect, useState } from "react";
import { api } from "./api";

export type DeckAdviceAccess = { review: boolean; primer: boolean };

// Fail closed while permissions are loading or unavailable. Reading already
// published content is independent of authorizing a new generation.
export function useDeckAdviceAccess(scope: string) {
  const [resolved, setResolved] = useState<{ scope: string; access: DeckAdviceAccess }>();
  useEffect(() => {
    const controller = new AbortController();
    void api.deckCodexAccess(controller.signal).then(({ review, primer }) => {
      if (!controller.signal.aborted) setResolved({ scope, access: { review: review === true, primer: primer === true } });
    }).catch(() => {});
    return () => controller.abort();
  }, [scope]);
  return resolved?.scope === scope ? resolved.access : undefined;
}
