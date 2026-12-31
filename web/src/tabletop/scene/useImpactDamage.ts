import { useLayoutEffect, useRef, useState } from "react";
import { useThree } from "@react-three/fiber";
import { reducedMotionQuery } from "../../reducedMotion";

// Only defer an increase when the table has actually launched a contact.
// The accessible description and inspector always use the live projection.
export function useImpactDamage(ref: string, damage: number) {
  const canvas = useThree(state => state.gl.domElement);
  const previous = useRef({ ref, damage });
  const [held, setHeld] = useState<{ ref: string; damage: number; prior: number }>();
  useLayoutEffect(() => {
    const old = previous.current;
    previous.current = { ref, damage };
    const doc = canvas.ownerDocument;
    const owner = doc.defaultView;
    if (!owner || old.ref !== ref || damage <= old.damage || doc.hidden) return;
    const media = reducedMotionQuery(owner);
    if (media.matches) return;
    const field = canvas.closest("[data-testid=meridian-field]");
    const cue = field?.querySelector<HTMLElement>(
      '[data-combat-cue][data-damage-recipient="' + CSS.escape(ref) + '"]' +
      ':is([data-contact-mode="flight"],[data-contact-mode="clash"]):not([data-damage-shown-at])');
    if (!cue) return;
    const key = cue.dataset.combatCue!;
    const contact = cue.dataset.contactMode === "clash" ? "clash-" + key.split("/")[0] : key;
    setHeld({ ref, damage, prior: old.damage });
    const controller = new AbortController();
    const options = { signal: controller.signal };
    const observer = new MutationObserver(() => {
      if (!cue.isConnected || cue.dataset.damageShownAt !== undefined) finish();
    });
    const finish = () => {
      observer.disconnect();
      controller.abort();
      owner.clearTimeout(timeout);
      setHeld(undefined);
    };
    const timeout = owner.setTimeout(finish, 2100);
    if (cue.parentElement) observer.observe(cue.parentElement, { childList: true });
    observer.observe(cue, { attributeFilter: ["data-damage-shown-at"] });
    canvas.addEventListener("meridian-impact-sparks", event => {
      if ((event as CustomEvent).detail?.key === contact) finish();
    }, options);
    doc.addEventListener("visibilitychange", finish, options);
    media.addEventListener("change", finish, options);
    return () => {
      observer.disconnect();
      owner.clearTimeout(timeout);
      controller.abort();
      setHeld(undefined);
    };
  }, [canvas, ref, damage]);
  return held?.ref === ref && held.damage === damage ? held.prior : damage;
}
