import { createContext, useContext, useState, type ReactNode } from "react";
import type { Guest } from "../api";
import { ProfileBanner } from "./ProfileBanner";
import { ProfileEditor } from "./ProfileEditor";

const ProfileContext = createContext<{ guest: Guest; edit: () => void } | null>(null);

export function useProfileEditor() {
  const profile = useContext(ProfileContext);
  if (!profile) throw new Error("Profile controls require the current lobby account");
  return profile;
}

export function LobbyProfile({ headingId }: { headingId?: string }) {
  const { guest, edit } = useProfileEditor();
  return <ProfileBanner name={guest.display_name} avatar={guest.avatar_url} banner={guest.banner_url}
    headingId={headingId} edit={edit} />;
}

export function ProfileHost({ guest, meridian, onChange, children }: {
  guest: Guest; meridian: boolean; onChange: (guest: Guest) => void; children: ReactNode;
}) {
  const [editing, setEditing] = useState(false);
  return <ProfileContext.Provider value={{ guest, edit: () => setEditing(true) }}>
    {children}
    {editing && <ProfileEditor guest={guest} meridian={meridian} onClose={() => setEditing(false)}
      onSave={profile => {
        if (profile.guest_id !== guest.guest_id) return;
        onChange({ ...guest, display_name: profile.display_name, avatar_url: profile.avatar_url, banner_url: profile.banner_url });
        setEditing(false);
      }} />}
  </ProfileContext.Provider>;
}
