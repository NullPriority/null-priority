import { type FormEvent, useEffect, useState } from "react";
import { api, type ProfileActivity, type ProfileCommunity, type ProfileSummary } from "./api";
import { ProfileActivityView } from "./ProfileActivity";
import { SystemAccountsPanel } from "./SystemAccountsPanel";

type OwnProfileCommunity = ProfileCommunity & { profile: { system_account?: boolean } };

function profileLink(id: string): string {
  return "#/profiles/" + encodeURIComponent(id);
}

function ProfileList({ profiles }: { profiles: ProfileSummary[] }) {
  return <ul className="profile-people">{profiles.map((profile) => <li key={profile.id}>
    <a href={profileLink(profile.id)}>{profile.display_name}</a>
    {profile.following && <small>Following</small>}
  </li>)}</ul>;
}

export function PrivateProfileCommunity() {
  const [community, setCommunity] = useState<OwnProfileCommunity>();
  const [attempt, setAttempt] = useState(0);
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    setProblem("");
    void api.profileCommunity(controller.signal).then((result) => {
      if (!controller.signal.aborted) setCommunity(result);
    }).catch(() => {
      if (!controller.signal.aborted) setProblem("Couldn’t load your profile visibility.");
    });
    return () => controller.abort();
  }, [attempt]);

  async function changeVisibility(visible: boolean) {
    setSaving(true);
    setProblem("");
    try {
      const { profile } = await api.setProfileVisibility(visible);
      setCommunity((current) => current && { ...current, profile });
    } catch {
      setProblem("Couldn’t save your profile visibility.");
    } finally {
      setSaving(false);
    }
  }

  return <section aria-labelledby="profile-community-title">
    <h3 id="profile-community-title">Profile visibility</h3>
    {problem && <p role="alert">{problem}</p>}
    {!community && !problem && <p role="status">Loading profile visibility…</p>}
    {!community && problem && <button type="button" className="secondary-button" onClick={() => setAttempt((value) => value + 1)}>
      Retry loading profile visibility
    </button>}
    {community && <>
      <label className="profile-visibility">
        <input type="checkbox" checked={community.profile.public}
          disabled={saving || community.profile.system_account} aria-describedby="profile-visibility-note"
          onChange={(event) => void changeVisibility(event.target.checked)} />
        Make my profile discoverable
      </label>
      <p id="profile-visibility-note">{community.profile.system_account
        ? "This system account is hidden from the player directory."
        : "Profiles are discoverable by default. When public, your display name, recorded activity, and level are visible to other players."}</p>
      {saving && <p role="status">Saving profile visibility…</p>}
      {community.profile.public && community.profile.id && <a href={profileLink(community.profile.id)}>View your public profile</a>}
      <h3>Following</h3>
      {community.following.length ? <ProfileList profiles={community.following} /> : <p>You don’t follow anyone yet.</p>}
    </>}
  </section>;
}

export function ProfileDirectory() {
  const [input, setInput] = useState("");
  const [search, setSearch] = useState({ query: "" });
  const [profiles, setProfiles] = useState<ProfileSummary[]>();
  const [problem, setProblem] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    setProfiles(undefined);
    setProblem("");
    void api.discoverProfiles(search.query, controller.signal).then((result) => {
      if (!controller.signal.aborted) setProfiles(result.profiles);
    }).catch(() => {
      if (!controller.signal.aborted) setProblem("Couldn’t find public profiles. Try searching again.");
    });
    return () => controller.abort();
  }, [search]);

  function submit(event: FormEvent) {
    event.preventDefault();
    setSearch({ query: input.trim() });
  }

  return <section className="panel player-directory" aria-labelledby="profile-directory-title">
    <h2 id="profile-directory-title">Discover players</h2>
    <form onSubmit={submit}>
      <label>Display name
        <input type="search" maxLength={40} value={input} onChange={(event) => setInput(event.target.value)} />
      </label>
      <button type="submit" className="secondary-button">Search profiles</button>
    </form>
    {problem && <p role="alert">{problem}</p>}
    {!profiles && !problem && <p role="status">Finding public profiles…</p>}
    {profiles?.length === 0 && <p>No public profiles found.</p>}
    {profiles && profiles.length > 0 && <ProfileList profiles={profiles} />}
    <SystemAccountsPanel onChange={() => setSearch((current) => ({ ...current }))} />
  </section>;
}

export function PublicPlayerProfile({ id }: { id: string }) {
  const [data, setData] = useState<{ profile: ProfileSummary; activity: ProfileActivity }>();
  const [problem, setProblem] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    void api.publicProfile(id, controller.signal).then(async (result) => {
      const own = result.profile.mine === undefined
        ? await api.profileCommunity(controller.signal).catch(() => undefined)
        : undefined;
      const mine = result.profile.mine ?? (!own || own.profile.id === id);
      if (!controller.signal.aborted) setData({ ...result, profile: { ...result.profile, mine } });
    }).catch(() => {
      if (!controller.signal.aborted) setProblem("This public profile is unavailable.");
    });
    return () => controller.abort();
  }, [id]);

  async function toggleFollow() {
    if (!data || saving) return;
    setSaving(true);
    setProblem("");
    try {
      const { following } = await api.followProfile(id, !data.profile.following);
      setData((current) => current && { ...current, profile: { ...current.profile, following } });
    } catch {
      setProblem("Couldn’t update who you follow.");
    } finally {
      setSaving(false);
    }
  }

  return <section className="panel player-profile" aria-labelledby="public-profile-title">
    <a className="public-profile-back" href="#/profiles">Back to discover players</a>
    <div className="public-profile-header">
      <h2 id="public-profile-title">{data?.profile.display_name ?? "Public profile"}</h2>
      {data && !data.profile.mine && <button type="button" className="secondary-button" disabled={saving}
        onClick={() => void toggleFollow()}>{data.profile.following ? "Unfollow" : "Follow"}</button>}
    </div>
    {problem && <p role="alert">{problem}</p>}
    {!data && !problem && <p role="status">Loading public profile…</p>}
    {data && <ProfileActivityView activity={data.activity} />}
  </section>;
}
