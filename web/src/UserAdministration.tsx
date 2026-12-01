import { useEffect, useRef, useState } from "react";
import { request } from "./api";
import "./userAdministration.css";

type Permission = { key: string; label: string; match_scope: boolean };
type Role = { role_id: string; name: string; permissions: string[] };
type Account = { guest_id: string; display_name: string; discord_linked: boolean; bootstrap: boolean };
type Grant = { role_id: string; game_id: string | null };
type Access = { permissions: string[]; has_match_roles: boolean };
type Directory = { permissions: Permission[]; accounts: Account[]; roles: Role[] };
type Game = { game_id: string; status: string };
const admin = "/api/v1/admin";
const accessPath = "/api/v1/me/permissions";
const blankRole: Role = { role_id: "new", name: "", permissions: [] };
const gameControls = ["match.pause", "match.resume", "match.abandon"];
const accountControls = ["account.read", "account.credentials", "account.delete"];
const send = <T,>(path: string, method: string, body?: unknown) => request<T>(path, {
  method, ...(body === undefined ? {} : { body: JSON.stringify(body) }),
});
const errorText = (error: unknown) => error instanceof Error ? error.message : String(error);

export function UserAdministration({ guestId }: { guestId: string }) {
  const [access, setAccess] = useState<Access>();
  const [open, setOpen] = useState(false);
  useEffect(() => {
    setAccess(undefined);
    setOpen(false);
    const controller = new AbortController();
    async function refresh() {
      try {
        const value = await request<Access>(accessPath, { signal: controller.signal, cache: "no-store" });
        if (!controller.signal.aborted) setAccess(value);
      } catch {
        if (!controller.signal.aborted) setAccess(undefined);
      }
    }
    void refresh();
    window.addEventListener("focus", refresh);
    return () => {
      controller.abort();
      window.removeEventListener("focus", refresh);
    };
  }, [guestId]);
  if (!access || !access.has_match_roles && ![...accountControls, ...gameControls, "admin.manage_roles"]
    .some(key => access.permissions.includes(key))) return null;
  return <>
    <button type="button" onClick={() => setOpen(true)}>Administration</button>
    {open && <AdministrationDialog access={access} guestId={guestId} close={() => setOpen(false)}
      refreshAccess={() => void request<Access>(accessPath, { cache: "no-store" }).then(setAccess, () => setAccess(undefined))} />}
  </>;
}

function AdministrationDialog({ access, guestId, close, refreshAccess }: {
  access: Access; guestId: string; close: () => void; refreshAccess: () => void;
}) {
  const can = (key: string) => access.permissions.includes(key);
  const roles = can("admin.manage_roles");
  const accounts = accountControls.some(can) || roles;
  const matches = gameControls.some(can) || access.has_match_roles;
  const [tab, setTab] = useState(accounts ? "Accounts" : "Matches");
  const [directory, setDirectory] = useState<Directory>();
  const [query, setQuery] = useState("");
  const [account, setAccount] = useState<Account>();
  const selectedAccount = useRef<string | undefined>(undefined);
  const [grants, setGrants] = useState<Grant[]>([]);
  const [grantRole, setGrantRole] = useState("");
  const [scope, setScope] = useState("");
  const [role, setRole] = useState<Role>(blankRole);
  const [matchId, setMatchId] = useState("");
  const [match, setMatch] = useState<Game>();
  const [games, setGames] = useState<Game[]>([]);
  const [matchKeys, setMatchKeys] = useState<string[]>([]);
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const [confirmation, setConfirmation] = useState<{
    text: string; label: string; action: () => Promise<void>;
  }>();

  const refresh = async () => setDirectory(await request<Directory>(admin + "?query=" + encodeURIComponent(query)));
  async function refreshGrants(id: string) {
    const { grants: next } = await request<{ grants: Grant[] }>(admin + "/accounts/" + id + "/grants");
    if (selectedAccount.current === id) setGrants(next);
  }
  async function run(action: () => Promise<void>) {
    setStatus("");
    setBusy(true);
    try { await action(); } catch (error) { setStatus(errorText(error)); }
    finally { setBusy(false); }
  }
  useEffect(() => {
    if (!accounts) return;
    void request<Directory>(admin).then(setDirectory, error => setStatus(errorText(error)));
  }, [accounts]);

  useEffect(() => {
    if (tab !== "Matches") return;
    void request<{ games: Game[] }>(admin + "/matches").then(result => setGames(result.games), error => setStatus(errorText(error)));
  }, [tab]);

  const permissions = directory?.permissions ?? [];
  const allRoles = directory?.roles ?? [];
  const selectedRole = allRoles.find(item => item.role_id === grantRole);
  const matchPermission = (key: string) => permissions.some(permission => permission.key === key && permission.match_scope);
  const assignableRoles = allRoles.filter(item => item.permissions.every(can) &&
    (!scope.trim() || item.permissions.some(matchPermission)));
  const changeGrant = (id: string, gameId: string | null, enabled: boolean) => run(async () => {
    if (!account) return;
    await send(admin + "/grants", "PUT", {
      guest_id: account.guest_id, role_id: id, game_id: gameId, enabled,
    });
    await refreshGrants(account.guest_id);
    refreshAccess();
    setStatus(enabled ? "Role granted." : "Role revoked.");
  });
  const inspectMatch = async (id: string) => {
    const detail = await request<{ game: Game; permissions: string[] }>(admin + "/matches/" + encodeURIComponent(id));
    setMatch(detail.game);
    setMatchKeys(detail.permissions);
  };
  const controlMatch = (path: string) => run(async () => {
    if (!match) return;
    const result = await send<{ game: Game }>("/api/v1/games/" + encodeURIComponent(match.game_id) + "/" + path, "POST",
      path === "stop" ? { reason: "Match paused by a moderator" } : path === "resume" ? {} : undefined);
    setMatch(result.game);
    setGames(prior => prior.map(game => game.game_id === result.game.game_id ? result.game : game));
    setStatus("Match status updated.");
  });

  return <dialog className="administration-dialog" ref={node => { if (node && !node.open) node.showModal(); }}
    onCancel={event => { event.preventDefault(); close(); }} aria-labelledby="admin-title">
    <header><h2 id="admin-title">Administration</h2><button type="button" onClick={close}>Close</button></header>
    <nav aria-label="Administration">
      {[...(accounts ? ["Accounts"] : []), ...(roles ? ["Roles", "Permissions"] : []), ...(matches ? ["Matches"] : [])]
        .map(item => <button key={item} type="button" aria-pressed={tab === item}
          onClick={() => { setStatus(""); setConfirmation(undefined); setTab(item); }}>{item}</button>)}
    </nav>
    {status && <p role="status">{status}</p>}
    {confirmation && <section aria-label="Confirm action" className="administration-confirm">
      <p>{confirmation.text}</p>
      <button disabled={busy} onClick={() => {
        const action = confirmation.action;
        setConfirmation(undefined);
        void run(action);
      }}>{confirmation.label}</button>
      <button onClick={() => setConfirmation(undefined)}>Cancel</button>
    </section>}
    {tab === "Accounts" && <section>
      <form onSubmit={event => { event.preventDefault(); void run(refresh); }}>
        <label>Find an account<input value={query} onChange={event => setQuery(event.target.value)} /></label>
        <button disabled={busy}>Search</button>
      </form>
      <div className="administration-results">
        {directory?.accounts.map(row => <button key={row.guest_id} disabled={busy}
          aria-pressed={row.guest_id === account?.guest_id} onClick={() => {
            selectedAccount.current = row.guest_id;
            setAccount(row); setGrants([]); setGrantRole(""); setScope(""); setConfirmation(undefined);
            if (roles) void run(() => refreshGrants(row.guest_id));
          }}>{row.display_name}</button>)}
      </div>
      {account && <div>
        <h3>{account.display_name}</h3>
        <p>{account.discord_linked ? "Discord sign-in" : "Guest session"}{account.bootstrap ? " · Bootstrap administrator" : ""}</p>
        <small>{account.guest_id}</small>
        {roles && <section>
          <h4>Role grants</h4>
          <ul>{grants.map(grant => <li key={grant.role_id + grant.game_id}>
            {allRoles.find(item => item.role_id === grant.role_id)?.name ?? grant.role_id}
            {" · "}{grant.game_id ?? "System-wide"}
            <button disabled={busy} onClick={() => void changeGrant(grant.role_id, grant.game_id, false)}>Revoke</button>
          </li>)}</ul>
          <form onSubmit={event => {
            event.preventDefault();
            if (assignableRoles.some(item => item.role_id === grantRole)) {
              void changeGrant(grantRole, scope.trim() || null, true);
            }
          }}>
            <label>Role<select required value={grantRole} onChange={event => setGrantRole(event.target.value)}>
              <option value="">Choose a role</option>
              {assignableRoles.map(item => <option key={item.role_id} value={item.role_id}>{item.name}</option>)}
            </select></label>
            <label>Match ID<input value={scope} placeholder="Leave blank for system-wide"
              onChange={event => setScope(event.target.value)} /></label>
            {scope.trim() && selectedRole?.permissions.some(key => !matchPermission(key)) &&
              <p>Only this role’s match permissions apply to a match grant.</p>}
            <button disabled={busy || !assignableRoles.some(item => item.role_id === grantRole)}>Grant role</button>
          </form>
        </section>}
        {(["revoke-sessions", "delete"] as const).filter(action =>
          can(action === "delete" ? "account.delete" : "account.credentials") &&
          (!account.bootstrap || action === "revoke-sessions" && guestId === account.guest_id)).map(action => {
          const label = action === "delete" ? "Delete account" : "Revoke all sessions";
          return <button key={action} disabled={busy} onClick={() => setConfirmation({
            label, text: action === "delete"
              ? `Delete ${account.display_name}'s account and private data? Shared match history will remain.`
              : `Sign ${account.display_name} out on all devices?${account.discord_linked
                ? " They can sign back in with Discord." : " This guest session cannot be recovered."}`,
            action: async () => {
              await send(admin + "/accounts/" + account.guest_id + "/" + action, "POST");
              setStatus(action === "delete" ? "Account deleted." : "Sessions revoked.");
              if (action === "delete") {
                selectedAccount.current = undefined;
                setAccount(undefined);
                await refresh();
              }
              refreshAccess();
            },
          })}>{label}</button>;
        })}
      </div>}
    </section>}
    {tab === "Roles" && <section>
      <div className="administration-results">
        <button onClick={() => setRole(blankRole)}>New role</button>
        {allRoles.map(item => <button key={item.role_id} aria-pressed={item.role_id === role.role_id}
          onClick={() => setRole(item)}>{item.name}</button>)}
      </div>
      <form onSubmit={event => { event.preventDefault(); void run(async () => {
        const next = await send<{ role_id: string }>(admin + "/roles/" + role.role_id, "PUT", {
          name: role.name, permissions: role.permissions,
        });
        setRole({ ...role, role_id: next.role_id });
        await refresh();
        refreshAccess();
        setStatus("Role saved.");
      }); }}>
        <label>Role name<input required maxLength={60} value={role.name}
          onChange={event => setRole({ ...role, name: event.target.value })} /></label>
        <fieldset><legend>Permissions</legend>
          {permissions.map(permission => <label key={permission.key}>
            <input type="checkbox" disabled={!can(permission.key)} checked={role.permissions.includes(permission.key)}
              onChange={event => setRole({ ...role, permissions: event.target.checked
                ? [...role.permissions, permission.key] : role.permissions.filter(key => key !== permission.key) })} />
            {permission.label}
          </label>)}
        </fieldset>
        <button disabled={busy || !role.permissions.every(can)}>Save role</button>
        {role.role_id !== "new" && role.permissions.every(can) && <button type="button" onClick={() => setConfirmation({
          label: "Delete role", text: `Delete ${role.name} and revoke all of its grants?`,
          action: async () => {
            await send(admin + "/roles/" + role.role_id, "DELETE");
            setRole(blankRole);
            await refresh();
            refreshAccess();
            setStatus("Role deleted.");
          },
        })}>Delete role</button>}
      </form>
    </section>}
    {tab === "Permissions" && <table><thead><tr><th>Permission</th><th>Grant scope</th></tr></thead>
      <tbody>{permissions.map(permission => <tr key={permission.key}>
        <td>{permission.label}</td><td>{permission.match_scope ? "System-wide or one match" : "System-wide"}</td>
      </tr>)}</tbody>
    </table>}
    {tab === "Matches" && <section>
      <form onSubmit={event => { event.preventDefault(); setMatch(undefined); void run(() => inspectMatch(matchId.trim())); }}>
        <label>Match ID<input required value={matchId} onChange={event => setMatchId(event.target.value)} /></label>
        <button disabled={busy}>Find match</button>
      </form>
      <div className="administration-results">
        {games.map(game => <button key={game.game_id} disabled={busy} onClick={() => {
          setMatchId(game.game_id); setMatch(undefined);
          void run(() => inspectMatch(game.game_id));
        }}>{game.game_id} · {game.status}</button>)}
      </div>
      {match && <div>
        <p>{match.game_id} · {match.status === "aborted" ? "Abandoned" : match.status}</p>
        {match.status === "active" && matchKeys.includes("match.pause") &&
          <button disabled={busy} onClick={() => void controlMatch("stop")}>Pause match</button>}
        {match.status === "paused" && matchKeys.includes("match.resume") &&
          <button disabled={busy} onClick={() => void controlMatch("resume")}>Resume match</button>}
        {["active", "paused"].includes(match.status) && matchKeys.includes("match.abandon") &&
          <button disabled={busy} onClick={() => setConfirmation({
            label: "Abandon match", text: "End this match and keep it in history without a win, loss, or draw?",
            action: async () => {
              const result = await send<{ game: Game }>("/api/v1/games/" + encodeURIComponent(match.game_id) + "/abandon", "POST");
              setMatch(result.game);
              setGames(prior => prior.filter(game => game.game_id !== result.game.game_id));
              setStatus("Match abandoned.");
            },
          })}>Abandon match</button>}
      </div>}
    </section>}
  </dialog>;
}
