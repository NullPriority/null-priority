import { useMemo, useState } from "react";
import { Dialog, picture } from "./Collection";
import { PackReveal } from "./PackReveal";
import type { CampaignPack } from "./presentation";
import type { Catalog, Role } from "./types";

// An illustration drawn from the public catalog. Preview never receives a
// campaign revision, an owner, a pending grant or a mutation callback.
function sample(catalog: Catalog, starter: string, siege: boolean): CampaignPack {
  const selected = catalog.starters[starter];
  const pool = selected.compatible.map(id => catalog.cards[id]).filter(card => !card.basic);
  const signatures = pool.filter(card => card.tier === "signature");
  const high = (siege ? signatures.at(-1) : signatures[0]) ?? pool.at(-1);
  const used = new Set([high?.id]);
  const roles: Role[] = siege
    ? ["protection", "ramp", "interaction", "threat"] : ["threat", "interaction", "draw", "protection"];
  const cards = roles.flatMap(role => {
    const eligible = pool.filter(card => !used.has(card.id));
    const card = eligible.find(c => c.role === role && c.tier === "specialist")
      ?? eligible.find(c => c.role === role) ?? eligible[0];
    if (!card) return [];
    used.add(card.id);
    return [card];
  });
  if (high) cards.push(high);
  return {
    id: "preview-" + selected.id + (siege ? "-boss" : "-defense"),
    title: siege ? "Spoils of the siege" : "Defender’s pack",
    boss: siege, theme: siege ? undefined : "crossroads",
    cards: cards.map(card => ({ ...picture(card), compatible: true, signature: card === high })),
  };
}

export function PreviewPack({ catalog, starter }: { catalog: Catalog; starter: string }) {
  const [open, setOpen] = useState(false);
  const [siege, setSiege] = useState(false);
  const pack = useMemo(() => open ? sample(catalog, starter, siege) : null, [catalog, starter, siege, open]);
  function close() { setOpen(false); }
  return <>
    <button type="button" className="em-preview-button" aria-haspopup="dialog" onClick={() => setOpen(true)}>
      <span className="em-mini-pack" aria-hidden="true"><i /></span>
      Preview a pack
    </button>
    {pack && <Dialog title="Pack preview" wide onClose={close}>
      <div className="em-row em-preview-options">
        <span>Example cards only. This preview grants no cards or gold.</span>
        <div role="group" aria-label="Preview opening">
          <button type="button" className="em-quiet" aria-pressed={!siege} onClick={() => setSiege(false)}>Defense</button>
          <button type="button" className="em-quiet" aria-pressed={siege} onClick={() => setSiege(true)}>Boss</button>
        </div>
      </div>
      <PackReveal pack={pack} preview onContinue={close} />
    </Dialog>}
  </>;
}
