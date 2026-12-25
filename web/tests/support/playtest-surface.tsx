import { createRoot } from "react-dom/client";
import { useRef, useState } from "react";
import { PlayerBoard, attachedBattlefieldCards } from "../../src/PlayerBoard.tsx";
import { CardTile, GameCardImageWarmup } from "../../src/CardSurface.tsx";
import { ContextualDecision } from "../../src/ContextualDecision.tsx";
import { TurnStatus } from "../../src/TurnStatus.tsx";
import { PriorityControls } from "../../src/PriorityControls.tsx";
import { PriorityActionMenu } from "../../src/PriorityActionMenu.tsx";
import { AdaptiveDecisionSurface } from "../../src/AdaptiveDecisionSurface.tsx";
import { StackPanel } from "../../src/StackPanel.tsx";
import { MatchArtworkProvider } from "../../src/MatchArtwork.tsx";
import { DEFAULT_TABLE_PREFERENCES } from "../../src/tablePreferences.ts";
import { useTablePriority } from "../../src/useTablePriority.ts";
import { ZoneBrowser, ZonePiles } from "../../src/TableZones.tsx";
import type { LegalAction } from "../../src/generated/protocol.ts";
import type { ProjectedView } from "../../src/protocol.ts";

const orderAction: LegalAction = {
  id: "order", action: "order",
  form: { v: 1, submit_label: "Confirm order", fields: [{
    name: "triggers", control: "refs", ordered: true, minimum: 2, maximum: 2,
    default: ["S1", "S2"], options: [
      { value: "S1", label: "Draw a card" },
      { value: "S2", label: "Create a token" },
    ],
  }] },
};
const decision = {
  kind: "trigger.order", actor: "C", id: "decision", legal_actions: [orderAction],
  ctx: { preview_cards: [
    { id: "S1", n: "First source", cid: "first" },
    { id: "S2", n: "Second source", cid: "second" },
  ] },
};
const view = {
  principal: "pilot:C", state: { players: {} },
  decision, definitions: {
    first: { cid: "first", n: "First source", o: "Draw a card.", t: "Creature" },
    second: { cid: "second", n: "Second source", o: "Create a token.", t: "Artifact" },
  },
} as unknown as ProjectedView;

const attackAction: LegalAction = {
  id: "attack", action: "attack", form: { v: 1, submit_label: "Confirm attackers", fields: [{
    name: "attackers", control: "assignment_map", rows: Array.from({ length: 30_004 }, (_, index) => ({
      value: `token-${index}`, options: [{ value: index < 30_000 ? "A" : "B" }],
    })),
  }] },
};
type Mode = "trigger" | "graveyard" | "combat" | "bulk" | "board" | "priority" | "costs" | "entry-type" | "stack-stop" | "fetch-auto-pass" | "manual-land-pass" | "match-artwork-preload" | "search-layout" | "commander-hold" | "private-library" | "stack-targets";

function MatchArtworkCache() {
  const [zone, setZone] = useState("hand");
  const [tapped, setTapped] = useState(false);
  const card = { id: "A425", n: "Preloaded card", cid: "000001a8", o: "Destroy target creature." };
  const permanent = { ...card, tap: tapped ? 1 : 0, ctr: { charge: 2 } };
  const spell = { ...card, id: "S425", ctl: "A", kind: "spell" };
  const revealed = { ...card, id: "B425" };
  const match = { ...view, principal: "pilot:A", viewRevision: ["hand", "stack", "battlefield", "graveyard", "revealed"].indexOf(zone) * 2 + Number(tapped),
    state: { players: { A: { hand: zone === "hand" ? [card] : [], bf: zone === "battlefield" ? [permanent] : [],
      gy: zone === "graveyard" ? [card] : [] }, B: { known_hand: zone === "revealed" ? [revealed] : [] } },
      stack: zone === "stack" ? [spell] : [] } };
  return <MatchArtworkProvider gameId={"a".repeat(32)} view={match}>
    <button type="button" onClick={() => setZone("stack")}>Move card to stack</button>
    <button type="button" onClick={() => setZone("battlefield")}>Move card to battlefield</button>
    <button type="button" onClick={() => setTapped(true)}>Tap permanent</button>
    <button type="button" onClick={() => setZone("graveyard")}>Move card to graveyard</button>
    <button type="button" onClick={() => setZone("revealed")}>Move card to revealed hand</button>
    <div key={zone} data-testid={`${zone}-artwork`}>
      <CardTile value={zone === "stack" ? spell : zone === "battlefield" ? permanent : zone === "revealed" ? revealed : card} view={match}
        onInspect={() => undefined} />
    </div>
  </MatchArtworkProvider>;
}

function ManualLandPass() {
  const [played, setPlayed] = useState(false);
  const [passes, setPasses] = useState(0);
  const landReceipt = useRef({ action: "play-land", receipt: "accepted" });
  const pass = { id: "pass", action: "pass" };
  const fetch = { id: "activate:vista:ab1", action: "activate", label: "Prismatic Vista",
    cost_summary: { tap: 1, life: 1, sac_self: 1 } };
  const priority = useTablePriority({
    gameId: "manual-land-pass", active: true, online: true, blocked: !played,
    preferences: { ...DEFAULT_TABLE_PREFERENCES, autoPass: true },
    lastMove: played ? landReceipt.current : undefined,
    view: { ...view, principal: "pilot:A", viewRevision: played ? 2 : 1,
      decision: { ...view.decision!, actor: "A", kind: "priority", id: played ? "after-land" : "before-land",
        legal_actions: played ? [pass, fetch] : [pass] },
      state: { turn: { seq: 5, phase: "precombat_main", active: "A" } } },
    act: () => { setPasses((value) => value + 1); return true; },
  });
  return <div className="game-shell">
    <output aria-label="Automatic passes">{passes}</output>
    <button type="button" onClick={() => setPlayed(true)}>Play Vista manually</button>
    <PriorityControls priority={priority} preferences={DEFAULT_TABLE_PREFERENCES} activations={played ? [fetch] : []}
      onToggleStop={() => undefined} onChange={() => undefined} />
  </div>;
}

function OptionalActivation() {
  const [turn, setTurn] = useState(1);
  const [passes, setPasses] = useState(0);
  const action: LegalAction = {
    id: "activate:A71:ab1", action: "activate", label: "Emry, Lurker of the Loch · Cast target artifact from your graveyard",
    form: { v: 1, submit_label: "Activate", fields: [{ name: "target", control: "ref",
      options: [{ value: turn > 2 ? "new-target" : "original-target" }] }] },
  };
  const pass = { id: "pass", action: "pass" };
  const priority = useTablePriority({
    gameId: "repeatable-activation", active: true, online: true, blocked: false, preferences: DEFAULT_TABLE_PREFERENCES,
    view: { ...view, principal: "pilot:A", viewRevision: turn,
      decision: { ...view.decision!, actor: "A", kind: "priority", id: String(turn), legal_actions: [pass, action] },
      state: { turn: { seq: turn, phase: "precombat_main", active: "A" } } },
    act: () => { setPasses((count) => count + 1); return true; },
  });
  return <>
    <output aria-label="Automatic passes">{passes}</output>
    <button type="button" onClick={() => setTurn((value) => value + 1)}>Next priority window</button>
    <PriorityControls priority={priority} preferences={DEFAULT_TABLE_PREFERENCES} activations={[action]}
      onToggleStop={() => undefined} onChange={() => undefined} />
  </>;
}

function StackStop({ fetch, commander = false }: { fetch: boolean; commander?: boolean }) {
  const [stage, setStage] = useState(fetch ? 1 : 0);
  const [passes, setPasses] = useState(0);
  const [response, setResponse] = useState(fetch);
  const [seat, setSeat] = useState("A");
  const pass: LegalAction = { id: "pass", action: "pass" };
  const mana: LegalAction = { id: "mana", action: "activate", mana_ability: true, cost_summary: { exile_self: 1 } };
  const spell: LegalAction = { id: "spell", action: "cast" };
  const offers = fetch ? [pass, mana, ...(response ? [spell] : [])] : [pass];
  const pending = stage === 2;
  const stack = stage === 1 || pending ? [{ id: "S1", ctl: seat, kind: commander ? "spell" : "activated_ability", fetch_search: fetch }] : [];
  const phase = fetch ? "precombat_main" : "beginning";
  const preferences = { ...DEFAULT_TABLE_PREFERENCES, holdNewStack: !fetch && !commander, autoPass: fetch || commander };
  const priority = useTablePriority({
    gameId: "stack-stop", active: true, online: true, blocked: false, preferences,
    view: { ...view, principal: "pilot:A", viewRevision: stage * 4 + (seat === "A" ? 0 : 2) + Number(response),
      decision: { ...view.decision!, actor: "A", kind: pending ? "search.fetch" : "priority",
        id: String(stage), legal_actions: pending ? [] : offers },
      state: { turn: { seq: 1, phase, step: "upkeep", active: "A" }, stack } },
    act: () => { setPasses((count) => count + 1); return true; },
  });
  return <div className="game-shell">
    <output aria-label="Automatic passes">{passes}</output>
    <button type="button" onClick={() => setStage((value) => value + 1)}>Next window</button>
    {commander && <button type="button" onClick={priority.acknowledgeCommittedCast}>Confirm cast receipt</button>}
    {fetch && <>
      <button type="button" onClick={() => setResponse(false)}>Remove spell response</button>
      <button type="button" onClick={() => setSeat("B")}>Opponent fetch</button>
    </>}
    <PriorityActionMenu actions={pending ? [] : offers} window={{ activeSeat: "A", ownSeat: "A", phase, stackDepth: stack.length }}
      disabled={false} manualMana={false} showMana={false} onToggleMana={() => undefined}
      onFirstMain={priority.canAdvanceAtPriority ? priority.advanceToFirstMain : undefined} onChoose={() => undefined} />
    <PriorityControls priority={priority} preferences={preferences} activations={[]}
      onToggleStop={() => undefined} onChange={() => undefined} />
  </div>;
}

function SearchLayout() {
  const cards = Array.from({ length: 6 }, (_, index) => ({
    id: "fetch-" + index, cid: (12345678 + index).toString(16).padStart(8, "0"),
    n: ["Blue study", "Alpine land", "Aerial scholar", "Blue answer", "Bog", "Copper clock"][index],
    t: ["Instant", "Land", "Creature", "Instant", "Land", "Artifact"][index],
    colors: [["U"], [], ["U", "W"], ["U"], [], []][index],
    mv: [1, 0, 3, 4, 0, 2][index],
    printing: { set_code: "tst", collector_number: String(index + 1), language: "en", finish: "nonfoil" },
  }));
  const action: LegalAction = { id: "choose", action: "choose", form: { v: 1, fields: [{
    name: "search_card", control: "ref", options: cards.map((card) => ({ value: card.id })),
  }] } };
  const searchView = {
    ...view, decision: { ...view.decision!, kind: "search.fetch", legal_actions: [action], ctx: { preview_cards: cards } },
  };
  return <div className="game-shell"><AdaptiveDecisionSurface decisionKey="search" mode="choice" label="Search">
    {(presentation) => <div className="decision-panel"><ContextualDecision action={action} view={searchView}
      disabled={false} submitting={false} autoPass={false} presentation={presentation} labelFor={(ref) => ref}
      onSubmit={() => undefined} /></div>}
  </AdaptiveDecisionSurface></div>;
}

function PrivateLibrary() {
  const [known, setKnown] = useState(true);
  const top = { id: "known-land", n: "Privately known land", cid: "01234567" };
  const player = { lib_n: 38, known_top: known ? [top] : [],
    bf: [{ id: "concealed-card", n: "?", cid: "87654321", fd: true }] };
  const lookAction: LegalAction = { id: "choose", action: "choose", form: { v: 1, fields: [{
    name: "choice", control: "select", default: "continue", options: [{ value: "continue" }],
  }] } };
  const lookView = {
    ...view, state: { players: { B: player } },
    decision: { ...view.decision!, kind: "semantic.choice", legal_actions: [lookAction],
      ctx: { operation: "inspect_target_library", objects: [{ id: top.id, name: top.n }] } },
  };
  return <div className="game-shell">
    <GameCardImageWarmup view={lookView} />
    <ZonePiles seat="B" player={player} view={lookView} hidden={false} highlightedTargets={[]} onOpen={() => undefined} />
    {known && <ContextualDecision action={lookAction} view={lookView} disabled={false} submitting={false}
      autoPass={false} labelFor={(ref) => ref} onSubmit={() => undefined} />}
    <button type="button" onClick={() => setKnown(false)}>Shuffle library</button>
  </div>;
}

function Surface({ mode }: { mode: Mode }) {
  const dialog = useRef<HTMLElement>(null);
  if (mode === "priority") return <OptionalActivation />;
  if (mode === "manual-land-pass") return <ManualLandPass />;
  if (mode === "match-artwork-preload") return <MatchArtworkCache />;
  if (mode === "stack-stop" || mode === "fetch-auto-pass") return <StackStop fetch={mode === "fetch-auto-pass"} />;
  if (mode === "search-layout") return <SearchLayout />;
  if (mode === "commander-hold") return <StackStop fetch={false} commander />;
  if (mode === "private-library") return <PrivateLibrary />;
  if (mode === "stack-targets") {
    const stack = [
      { id: "top", ctl: "A", n: "Targeting ability", kind: "activated_ability", targets: ["forest-2", "B", "below"] },
      { id: "below", ctl: "B", n: "Lower spell", kind: "spell" },
    ];
    const stackView = { ...view, state: { stack, players: {
      C: { bf: [{ id: "forest-1", n: "Forest" }, { id: "forest-2", n: "Forest" }] },
    } } };
    return <div className="game-shell"><StackPanel view={stackView} stack={stack} targets={[]}
      positions={new Map([["top", 1], ["below", 2]])}
      labelFor={(ref) => ref === "below" ? "Lower spell · Stack #2" : "Unavailable target"}
      onFocusItem={() => undefined} onInspect={() => undefined} /></div>;
  }
  if (mode === "entry-type") {
    const action: LegalAction = { id: "choose", action: "choose", form: { v: 1, fields: [{
      name: "replacement", control: "select", required: true,
      options: [{ value: "A87:brushwagg", label: "A87: choose creature type brushwagg" },
        { value: "A87:elf", label: "A87: choose creature type elf" }],
    }] } };
    const choiceView = {
      ...view, decision: { ...view.decision!, kind: "replacement.order", legal_actions: [action],
        ctx: { prompt: "Choose a creature type.", entry_creature_types: {
          "A87:brushwagg": { label: "Brushwagg", preferred: false },
          "A87:elf": { label: "Elf", preferred: true },
        } } },
    };
    return <div className="game-shell"><ContextualDecision action={action} view={choiceView}
      disabled={false} submitting={false} labelFor={(ref) => ref}
      onSubmit={(_action, choices) => { document.body.dataset.chosenType = String(choices.replacement); }} /></div>;
  }
  if (mode === "bulk") return <ContextualDecision action={attackAction} view={{
    ...view, state: { players: { A: { life: 40 }, B: { life: 40 } } },
    decision: { ...view.decision!, kind: "combat.attackers", legal_actions: [attackAction] },
  }} disabled={false} submitting={false} labelFor={(ref) => ref} onSubmit={(_action, choices) => {
    document.body.dataset.assigned = String(Object.keys(choices.attackers ?? {}).length);
  }} />;
  if (mode === "board" || mode === "costs") {
    const commander = { id: "C06", n: "Progenitus", m: "{W}{W}{U}{U}{B}{B}{R}{R}{G}{G}",
      cmd: 1, cmd_tax: 4, p: 10, q: 10 };
    const cast: LegalAction = { id: "cast:C07", action: "cast", card: "C07",
      cost_options: [{ id: "normal", requirements: { W: 2, U: 2, B: 2, R: 2, G: 2 } }] };
    const player = mode === "costs" ? { cmd: [commander], bf: [] } : { bf: [
      { id: "C01", n: "Forest", cid: "forest" },
      { id: "C02", n: "Snow-Covered Forest", cid: "snow" },
      { id: "C03", n: "Island", cid: "island" },
      { id: "C04", n: "Forest", cid: "forest" },
      { id: "C05", n: "Creature with counters", cid: "growth", t: "Creature", p: 5, q: 6,
        ctr: { "+1/+1": 3, shield: 1 }, dmg: 2, k: ["Shroud", "Flying"] },
      { id: "C08", n: "Saga with lore", t: "Enchantment Land — Saga", ctr: { lore: 2 } },
      { id: "C09", n: "The One Ring", t: "Legendary Artifact", tap: 1, ctr: { burden: 2 } },
      ...[["T1", "Deathtouch"], ["T2", "Lifelink"], ["T3", "Lifelink"]].map(([id, keyword]) => ({
        id, cid: "wurm", n: "Wurm", t: "Token Artifact Creature — Wurm", p: 3, q: 3, tok: 1, k: [keyword],
      })),
    ] };
    const definitions = Object.fromEntries([["forest", "G"], ["snow", "G"], ["island", "U"]]
      .map(([cid, mana]) => [cid, { cid, t: "Land", produced_mana: [mana] }]));
    return <div className="game-shell"><section className="boards-grid one-opponent" data-no-opponents>
      <PlayerBoard seat="C" player={player} active priority mine hidden={false}
      view={{ ...view, definitions }} labelFor={(ref) => ref} cardActions={[]}
      attachments={attachedBattlefieldCards({ C: player })}
      onCardIntent={() => undefined} onManaIntent={() => undefined} onInspectCard={() => undefined}
      onOpenInspector={() => undefined} highlightedTargets={[]} selectedCardRef="" onOpenZone={() => undefined}
      dropEnabled={false} onCardDrop={() => undefined} onCardDrag={() => undefined}
      getDraggedCard={() => ""} dragRelease={0} /></section>
      {mode === "costs" && <section className="hand-panel" style={{ width: 106, height: 148 }}>
        <div className="hand-scroll"><div className="hand-cards">
          <CardTile value={{ ...commander, id: "C07" }} view={view} actions={[cast]} onIntent={() => undefined} />
        </div></div>
      </section>}
    </div>;
  }
  if (mode === "trigger") return <ContextualDecision action={orderAction} view={view}
    disabled={false} submitting={false} labelFor={(ref) => ref}
    onSubmit={(_action, choices) => { document.body.dataset.submittedOrder = JSON.stringify(choices.triggers); }} />;
  if (mode === "combat") return <TurnStatus value={{
    turnSequence: 17, personalTurn: 4, phase: "combat", step: "combat_damage", activeSeat: "C",
    prioritySeat: "C", firstStrikeStep: true, combatDamageStep: 1, lifecycleStatus: "active",
  }} compact={false} priorityStops={[]} />;
  const cards = Array.from({ length: 96 }, (_, index) => ({ id: `card-${index}`, n: `Graveyard card ${index + 1}` }));
  return <ZoneBrowser opened={{ seat: "C", zone: "gy" }} player={{ gy: cards }}
    dialogRef={dialog} view={view} selection={null} selectedCardRef="" actionDisabled
    actionsForCard={() => []} onIntent={() => undefined} onClose={() => undefined} />;
}

export function mountPlaytestSurface(mode: Mode) {
  const node = document.createElement("div");
  document.body.appendChild(node);
  document.getElementById("root")?.setAttribute("hidden", "");
  createRoot(node).render(<Surface mode={mode} />);
}
