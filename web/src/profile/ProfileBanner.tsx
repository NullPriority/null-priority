import { useProfileImage, type ProfileImage } from "./profileImage";
import "./profile-banner.css";

type Props = {
  name: string;
  avatar?: ProfileImage;
  banner?: ProfileImage;
  headingId?: string;
  edit?: () => void;
};

export function ProfileBanner({ name, avatar, banner, headingId, edit }: Props) {
  const portrait = useProfileImage(avatar, "avatar");
  const cover = useProfileImage(banner, "banner");
  const initials = name.trim().split(/\s+/u).slice(0, 2).map(word => [...word][0]).join("").toUpperCase();
  return <div className="profile-banner" data-testid={edit ? "lobby-profile" : "profile-preview"}>
    {cover && <img data-testid="profile-banner-image" alt="" className="profile-banner-image" src={cover} />}
    <span className="profile-portrait" aria-hidden="true">
      {portrait ? <img data-testid="profile-avatar-image" src={portrait} alt="" /> : initials || "?"}
    </span>
    <div className="profile-banner-copy">
      <span>{edit ? "Your profile" : "Lobby preview"}</span>
      <h2 id={headingId} data-testid="profile-display-name">{name || "Display name"}</h2>
      {(portrait === null || cover === null) && <small role="status">An image couldn’t load.</small>}
    </div>
    {edit && <button className="profile-edit-button" type="button" aria-haspopup="dialog"
      data-testid="edit-profile" onClick={edit}>Edit profile</button>}
  </div>;
}
