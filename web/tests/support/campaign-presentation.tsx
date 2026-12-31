import { StrictMode, useState } from "react";
import { createRoot } from "react-dom/client";
import { WarTable } from "../../src/campaign/WarTable";
import { PackReveal } from "../../src/campaign/PackReveal";
import type { CampaignCard, CampaignTown } from "../../src/campaign/presentation";
import keyArt from "../../src/campaign/frontier.svg";
import "../../src/campaign/campaign.css";

const towns: CampaignTown[] = [
  { id: "crossroads", name: "Stonebridge", role: "crossroads", occupied: false, front: true },
  { id: "archive", name: "The Glass Archive", role: "archive", occupied: true, front: true },
  { id: "foundry", name: "Cinderforge", role: "foundry", occupied: true },
  { id: "sanctuary", name: "Thornveil", role: "sanctuary", occupied: false, protected: true },
];

function Surface({ view }: { view: "chart" | "pack" | "boss" | "entry" }) {
  const [number, next] = useState(0);
  const [selectedId, select] = useState("crossroads");
  const [deck, edit] = useState(false);
  const [live, toggle] = useState(true);
  const boss = (view === "boss") === (number % 2 === 0);
  const cards: CampaignCard[] = ["Hearth Warden","Sanctuary Bell","Sunken Observatory","Amber Well","Spire of the East"].map(
    (name, i) => ({
      name, role: "Utility", typeLine: "Artifact", manaCost: "{1}{G}",
      rulesText: "A fixture card for inspection.", signature: i === 2 && boss,
      oracleId: "00000000-0000-0000-0000-" + String(i + number*5).padStart(12,"0"),
      compatible: i !== 4, new: i !== 1, converted: i === 1 ? 10 : 0,
    }));
  return <div className="ember-march" style={{padding: "12px"}}>
    <div style={{maxWidth: "1024px",margin: "0 auto"}}>
      {live && (view === "entry" ? <img alt="Emberwatch" style={{width:"100%"}} src={keyArt} />
        : view === "chart" ? <WarTable towns={towns} selectedId={selectedId} onSelect={select}
          boss={{name: "Ayara, First of Locthwain"}} commander={{name:"Talrand, Sky Summoner"}} />
        : <PackReveal pack={{ id: "pack" + number, title: boss ? "Spoils of the siege" : "Defender’s pack", cards, boss,
            theme: number ? towns[(number - 1) % towns.length].role : undefined }}
            onContinue={() => next(n=>n+1)} onEditDeck={() => edit(true)} />)}
      <output data-log="">{number} / {deck ? "edit" : "map"} / {selectedId}</output>
      <button type="button" onClick={() => toggle(v=>!v)}>Toggle route</button>
    </div>
  </div>;
}

export function mount(view: "chart" | "pack" | "boss" | "entry") {
  document.getElementById("root")?.setAttribute("hidden","");
  const target = document.createElement("div");
  document.body.appendChild(target);
  createRoot(target).render(<StrictMode><Surface view={view} /></StrictMode>);
}
