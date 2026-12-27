import { type FormEvent, useEffect, useState } from "react";
import { api, errorMessage, type Friendship, type ProfileActivity, type ProfileCommunity, type ProfileSummary } from "./api";
import { ProfileActivityView } from "./ProfileActivity";
import "./profile-workflow.css";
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

function FriendshipControls({ friendship, disabled, change }: {
  friendship: Friendship;
  disabled: boolean;
  change: (accept: boolean) => void;
}) {
  const label = friendship.status === "received" ? "Decline request" :
    friendship.status === "sent" ? "Withdraw request" : "Remove friend";
  return <>
    {friendship.status === "sent" && <small>Request sent</small>}
    {friendship.status === "received" && <button type="button" aria-label="Accept request"
      disabled={disabled} onClick={() => change(true)}>Accept</button>}
    <button type="button" className="secondary-button" aria-label={label} disabled={disabled} onClick={() => change(false)}>
      {friendship.status === "received" ? "Decline" : label}
    </button>
  </>;
}

export function PrivateProfileCommunity() {
  const [community, setCommunity] = useState<OwnProfileCommunity>();
  const [attempt, setAttempt] = useState(0);
  const [pending, setPending] = useState<"visibility" | "friend">();
  const saving = Boolean(pending);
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
    setPending("visibility");
    setProblem("");
    try {
      const { profile } = await api.setProfileVisibility(visible);
      setCommunity((current) => current && { ...current, profile });
    } catch {
      setProblem("Couldn’t save your profile visibility.");
    } finally {
      setPending(undefined);
    }
  }

  async function updateFriend(friendship: Friendship, accept: boolean) {
    setPending("friend");
    setProblem("");
    try {
      const { friendship: next } = await (accept ? api.acceptFriend(friendship.id) : api.removeFriend(friendship.id, friendship.status));
      setCommunity((current) => current && {
        ...current,
        friends: current.friends?.flatMap((friend) => friend.id === friendship.id
          ? (next ? [{ ...friend, ...next }] : []) : [friend]),
      });
    } catch (caught) {
      setProblem(errorMessage(caught, "Could not update this friendship."));
    } finally {
      setPending(undefined);
    }
  }

  const friends = community?.friends ?? [];
  const requests = friends.filter(friend => friend.status === "received");
  const connections = friends.filter(friend => friend.status !== "received");
  const friendList = (rows: typeof friends) => <ul className="profile-people">
    {rows.map(friend => <li key={friend.id}>
      {friend.profile_id ? <a href={profileLink(friend.profile_id)}>{friend.display_name}</a> : <span>{friend.display_name}</span>}
      <FriendshipControls friendship={friend} disabled={saving} change={accept => void updateFriend(friend, accept)} />
    </li>)}
  </ul>;
  return <section className="profile-community" aria-labelledby="profile-community-title">
    <div className="profile-audience">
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
          : community.profile.public
            ? "Players can see your name, level and recorded activity. Your recent games list stays off your public profile."
            : "Your profile stays out of search. Other players can still see your name at the table."}</p>
        {pending === "visibility" && <p role="status">Saving visibility…</p>}
        {community.profile.public && community.profile.id && <a href={profileLink(community.profile.id)}>View your public profile</a>}
      </>}
    </div>
    {community && <div className="profile-network">
      {pending === "friend" && <p role="status">Updating friends…</p>}
      {!community.profile.system_account && <>
        {requests.length > 0 && <section aria-labelledby="requests-title">
          <h3 id="requests-title">Friend requests · {requests.length}</h3>
          {friendList(requests)}
        </section>}
        <section aria-labelledby="friends-title">
          <h3 id="friends-title">Friends</h3>
          {connections.length ? friendList(connections) : <p>Send a request from a player’s public profile.</p>}
        </section>
      </>}
      <section aria-labelledby="following-title">
        <h3 id="following-title">Following</h3>
        {community.following.length ? <ProfileList profiles={community.following} /> :
          <p>Follow a profile to save it here. No friend request needed.</p>}
      </section>
    </div>}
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

  return <section className="panel player-directory" aria-label="Discover players">
    <form role="search" onSubmit={submit}>
      <label>Display name
        <input type="search" placeholder="Search public profiles" maxLength={40} value={input} onChange={(event) => setInput(event.target.value)} />
      </label>
      <button type="submit" className="secondary-button">Search profiles</button>
      {search.query && <button type="button" className="quiet-button" onClick={() => {
        setInput("");
        setSearch({ query: "" });
      }}>Clear search</button>}
    </form>
    {profiles && profiles.length > 0 && <p role="status">{profiles.length} public {profiles.length === 1 ? "profile" : "profiles"}
      {search.query && " matching “" + search.query + "”"}</p>}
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
    setData(undefined);
    setProblem("");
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
    if (!data || data.profile.id !== id || saving) return;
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

  async function changeFriend(accept?: boolean) {
    if (!data || data.profile.id !== id || saving) return;
    setSaving(true);
    setProblem("");
    try {
      const current = data.profile.friendship;
      const { friendship } = await (!current ? api.requestFriend(id)
        : accept ? api.acceptFriend(current.id) : api.removeFriend(current.id, current.status));
      setData((prior) => prior?.profile.id === id ? { ...prior, profile: { ...prior.profile, friendship } } : prior);
    } catch (caught) {
      setProblem(errorMessage(caught, "Could not update this friendship."));
    } finally {
      setSaving(false);
    }
  }

  return <section className="panel player-profile" aria-labelledby="public-profile-title">
    <a className="public-profile-back" href="#/profiles">Back to player search</a>
    <div className="public-profile-header">
      <h2 id="public-profile-title">{data?.profile.display_name ?? "Public profile"}</h2>
      {data && !data.profile.mine && <>
        <button type="button" className="secondary-button" disabled={saving}
          onClick={() => void toggleFollow()}>{data.profile.following ? "Unfollow" : "Follow"}</button>
        {data.profile.friendship
          ? <FriendshipControls friendship={data.profile.friendship} disabled={saving} change={(accept) => void changeFriend(accept)} />
          : <button type="button" className="secondary-button" disabled={saving} onClick={() => void changeFriend()}>Add friend</button>}
      </>}
    </div>
    {problem && <p role="alert">{problem}</p>}
    {!data && !problem && <p role="status">Loading public profile…</p>}
    {data && !data.profile.mine && !data.profile.friendship &&
      <p className="profile-follow-help">Follow to save this profile, or send a friend request to connect.</p>}
    {data && <ProfileActivityView activity={data.activity} />}
  </section>;
}
