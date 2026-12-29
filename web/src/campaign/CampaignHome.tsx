import { Icon } from "./CampaignIcons";
import "./home.css";

export function CampaignHome({ welcome = false }: { welcome?: boolean }) {
  return <a href="#/campaign" className="campaign-invitation" aria-label="Commander Campaign">
    <span className="campaign-invitation-copy">
      <small>Solo adventure</small>
      <strong>Commander Campaign</strong>
      {!welcome && <span>Defend the frontier and rebuild your deck with the cards you earn.</span>}
    </span>
    <span className="campaign-invitation-link"><span>Play{!welcome && <span> or continue</span>}</span> <Icon name="arrow" size={17} /></span>
  </a>;
}
