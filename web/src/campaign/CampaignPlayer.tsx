import type { Guest } from "../api";
import { accountLabel } from "../account/auth";
import { useProfileImage } from "../profile/profileImage";

/** Use the same owner, display name, linked identity and authorized avatar as the lobby. */
export function CampaignPlayer({ guest }: { guest: Guest }) {
  const portrait = useProfileImage(guest.avatar_url, "avatar");
  const initials = guest.display_name.trim().split(/\s+/u).slice(0, 2).map(word => [...word][0]).join("").toUpperCase();
  const label = accountLabel(guest);
  return <span className="em-player" data-testid="campaign-player" title={guest.display_name + " · " + label}>
    <span className="em-portrait" aria-hidden="true">
      {portrait ? <img alt="" src={portrait} /> : initials || "?"}
    </span>
    <span><strong>{guest.display_name}</strong><small>{label}</small></span>
  </span>;
}
