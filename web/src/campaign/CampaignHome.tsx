import { Icon } from "./CampaignIcons";
import "./home.css";

export function CampaignHome({ welcome = false, showCampaign }: { welcome?: boolean; showCampaign: boolean }) {
  if (!showCampaign) return <a href="#/duel" className="campaign-invitation duel-invitation" aria-label="Play a bot">
    <span className="campaign-invitation-copy">
      <small>1v1 Commander</small>
      <strong>Playtest your deck</strong>
      {!welcome && <span>Import a deck or choose one from Discover. Face a bot at your own pace.</span>}
    </span>
    <span className="campaign-invitation-link">Play a bot <Icon name="arrow" size={17} /></span>
  </a>;
  return <a href="#/campaign" className="campaign-invitation" aria-label="Commander Campaign">
    <span className="campaign-invitation-copy">
      <small>Solo adventure</small>
      <strong>Commander Campaign</strong>
      {!welcome && <span>Defend the frontier and rebuild your deck with the cards you earn.</span>}
    </span>
    <span className="campaign-invitation-link"><span>Play{!welcome && <span> or continue</span>}</span> <Icon name="arrow" size={17} /></span>
  </a>;
}
