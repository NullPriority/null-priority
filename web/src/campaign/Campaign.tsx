import { useState, type RefObject } from "react";
import type { Guest } from "../api";
import { useTableArrival } from "../tabletop/useTableArrival";
import { useMeridianDeviceOptions } from "../tabletop/renderingOptions";
import { rendererForPath, tableRendererMode } from "../tabletop/tabletopRoute";
import { worldSetting } from "../tabletop/scene/worlds";
import type { LobbyNavigationGuard } from "../lobbyRoutes";
import mark from "../../../docs/design/tabletop-ui-v2/null-mark.svg";
import { CampaignEntry } from "./CampaignEntry";
import { CampaignPlayer } from "./CampaignPlayer";
import { Icon } from "./CampaignIcons";
import { Chapter } from "./Chapter";
import { FieldGuide } from "./FieldGuide";
import { useCampaign } from "./useCampaign";
import type { Apply } from "./types";
import "./campaign.css";

type Props = {
  guest: Guest | null; onGuest?: (player: Guest) => void;
  onGame: (id: string) => void; onExit: () => void;
  navigationGuard?: RefObject<LobbyNavigationGuard | null>;
};

// Only the selected public map is known before the match exists.
function DuelWarmup({ guest, environment }: { guest: Guest; environment?: string }) {
  const { scene } = useMeridianDeviceOptions(guest.guest_id, false);
  const mode = tableRendererMode(import.meta.env.VITE_TABLETOP_ENABLED, import.meta.env.VITE_TABLETOP_DUAL_RENDERER);
  const map = worldSetting(environment);
  useTableArrival(rendererForPath(location.pathname, mode) === "tabletop", scene,
    map === "random" || map === "quiet" ? undefined : map);
  return null;
}

export default function Campaign({ guest, onGuest, onGame, onExit, navigationGuard }: Props) {
  const { save, catalog, retained, apply, problem, refresh, pending, busy } = useCampaign(guest, onGuest);
  const [guide, setGuide] = useState(false);
  const [replacing, setReplacing] = useState(false);
  const [dirty, setDirty] = useState(false);
  const state = save?.state;
  const [environment, setEnvironment] = useState<string>();
  const change: Apply = async (action, name) => {
    if (state && action.op === "commit") {
      setEnvironment([...state.choices, state.practice, state.boss].find(choice => choice.id === action.choice_id)?.environment);
    }
    const next = await apply(action, name);
    if (next && action.op === "new") setReplacing(false);
    if (next?.game_id && next.status === "playing" && (action.op === "commit" || action.op === "resume")) {
      onGame(next.game_id);
    }
    return next;
  };
  const allowLeave = () => !dirty || window.confirm("Discard unsaved deck changes?");
  return <main className="ember-march" data-testid="commander-campaign">
    {guest && busy && (pending === "commit" || pending === "resume") &&
      <DuelWarmup guest={guest} environment={pending === "resume" ? state?.active?.environment : environment} />}
    <header className="em-top"><div className="em-wrap">
      <button type="button" className="em-brand" disabled={busy && pending !== "load"}
        aria-label="Back to Null Priority" onClick={() => { if (allowLeave()) onExit(); }}>
        <Icon name="back" size={16} /><img src={mark} alt="" /> <span>Null Priority</span>
      </button>
      <div className="em-tools">
        {state && <>
          {guest && <CampaignPlayer guest={guest} />}
          <span className="em-gold"><Icon name="coin" size={18} /> {state.gold} gold</span>
        </>}
        <button className="em-quiet" type="button" aria-label="Campaign guide" disabled={!catalog}
          onClick={() => setGuide(true)}><Icon name="book" size={17} /><span>Guide</span></button>
      </div>
    </div></header>
    <div className="em-wrap em-main">
      {problem && <div className="em-problem em-row" role="alert"><span>{problem}</span>
        <button type="button" className="em-quiet" disabled={busy}
          onClick={() => { if (allowLeave()) void refresh(); }}>Refresh save</button></div>}
      {busy && <div role="status" className="em-saving">{pending === "load" ? "Opening the frontier…"
        : pending === "commit" || pending === "resume" ? "Preparing your duel…" : "Saving your progress…"}</div>}
      {save && catalog && (state && !replacing
        ? <Chapter key={save.campaign_id} catalog={retained && state.content_version === retained.version ? retained : catalog} state={state} save={save} apply={change} busy={busy}
            dirty={dirty} setDirty={setDirty} allowLeave={allowLeave} navigationGuard={navigationGuard} onGame={onGame} />
        : <CampaignEntry catalog={catalog} guest={guest} apply={change} busy={busy} replacing={replacing}
            onBack={replacing ? () => setReplacing(false) : undefined} />)}
      {guide && catalog && <FieldGuide catalog={catalog} guest={guest}
        onClose={() => setGuide(false)} onRestart={state && !state.active && !replacing && !busy ? () => {
          if (!allowLeave()) return;
          setGuide(false);
          setReplacing(true);
        } : undefined} />}
    </div>
  </main>;
}
