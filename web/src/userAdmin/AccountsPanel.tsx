import { useEffect, useRef, useState } from "react";
import { request } from "../api";
import { AdminPlayerStats } from "../AdminPlayerStats";
import { Confirmation, Feedback, SelectionHint, useAdminAction, useDirectory } from "./AdminUI";
import { type Access, type Account, type AccountAction, type Grant, type Role, admin, getDirectory, send } from "./types.ts";

export function AccountsPanel({ guestId, access, refreshAccess, active, roleRevision, profile }: {
  profile?: string;
  guestId: string; access: Access; refreshAccess: () => void; active: boolean; roleRevision: number;
}) {
  const { directory, setDirectory, directoryError, setDirectoryError, submittedQuery } = useDirectory(roleRevision, profile);
  const [query, setQuery] = useState("");
  const [account, setAccount] = useState<Account>();
  const [grants, setGrants] = useState<Grant[]>();
  const [grantRole, setGrantRole] = useState("");
  const [grantScope, setGrantScope] = useState<"system" | "match">("system");
  const [gameId, setGameId] = useState("");
  const [confirmation, setConfirmation] = useState<AccountAction>();
  const [feedbackSection, setFeedbackSection] = useState<"search" | "grants" | "security">();
  const detail = useRef<HTMLHeadingElement>(null);
  const searchField = useRef<HTMLInputElement>(null);
  const revokeTrigger = useRef<HTMLButtonElement>(null);
  const deleteTrigger = useRef<HTMLButtonElement>(null);
  const { busy, notice, setNotice, run } = useAdminAction();
  const can = (key: string) => access.permissions.includes(key);
  const manageRoles = can("admin.manage_roles");
  const allRoles = directory?.roles ?? [];
  const currentGrants = grants?.filter(grant => allRoles.some(role => role.role_id === grant.role_id));
  const matchPermission = (key: string) => directory?.permissions.some(item => item.key === key && item.match_scope);
  const manageable = (role: Role) => role.permissions.every(can);
  const assignableRoles = allRoles.filter(role => !role.implicit && manageable(role) &&
    (grantScope === "system" || role.permissions.some(matchPermission)));
  const selectedRole = assignableRoles.find(role => role.role_id === grantRole);
  const scope = grantScope === "match" ? gameId.trim() : null;
  const showRevoke = can("account.credentials") && (!account?.bootstrap || guestId === account.guest_id);
  const showDelete = can("account.delete") && !account?.bootstrap;

  useEffect(() => {
    if (account) detail.current?.focus();
  }, [account]);

  useEffect(() => {
    if (!active) setConfirmation(undefined);
  }, [active]);

  async function search(value: string) {
    const next = await getDirectory(value);
    setDirectory(next);
    setDirectoryError("");
    submittedQuery.current = value;
    if (account && !next.accounts.some(row => row.guest_id === account.guest_id)) {
      setAccount(undefined);
      setConfirmation(undefined);
    }
  }

  async function refreshGrants(id: string) {
    const result = await request<{ grants: Grant[] }>(admin + "/accounts/" + encodeURIComponent(id) + "/grants", { cache: "no-store" });
    setGrants(result.grants);
  }

  function selectAccount(row: Account) {
    setAccount(row);
    setGrants(undefined);
    setGrantRole("");
    setGrantScope("system");
    setGameId("");
    setConfirmation(undefined);
    setFeedbackSection("grants");
    setNotice(undefined);
    if (manageRoles) void run(() => refreshGrants(row.guest_id));
  }

  const selectedInitial = useRef(false);
  useEffect(() => {
    if (!profile || !active || !directory || selectedInitial.current) return;
    selectedInitial.current = true;
    if (directory.accounts.length === 1) selectAccount(directory.accounts[0]);
  }, [active, profile, directory]);

  function changeGrant(roleId: string, matchId: string | null, enabled: boolean) {
    if (!account) return;
    setFeedbackSection("grants");
    void run(async () => {
      await send(admin + "/grants", "PUT", { guest_id: account.guest_id, role_id: roleId, game_id: matchId, enabled });
      refreshAccess();
      await refreshGrants(account.guest_id);
      setNotice({ kind: "success", text: enabled ? "Role granted." : "Role revoked." });
    });
  }

  function changeAccount(action: AccountAction) {
    if (!account) return;
    setConfirmation(undefined);
    setFeedbackSection("security");
    void run(async () => {
      await send(admin + "/accounts/" + encodeURIComponent(account.guest_id) + "/" + action, "POST");
      refreshAccess();
      if (action === "delete") {
        setAccount(undefined);
        setDirectory(prior => prior && ({ ...prior, accounts: prior.accounts.filter(row => row.guest_id !== account.guest_id) }));
        await search(submittedQuery.current);
      }
      setNotice({ kind: "success", text: action === "delete" ? "Account deleted." : "Sessions revoked." });
    });
  }

  return <div className={"admin-workspace" + (account ? " admin-has-selection" : "")}>
    <section className="admin-panel admin-directory" aria-labelledby="account-directory-title">
      <div className="admin-panel-heading">
        <h2 id="account-directory-title">Account directory</h2>
        {profile && <a href="#/admin/dashboard">← Back to players</a>}
        {directory && <span className="admin-count" role="status">{directory.accounts.length} {directory.accounts.length === 60
          ? "shown" : directory.accounts.length === 1 ? "result" : "results"}</span>}
      </div>
      <form className="admin-search" onSubmit={event => {
        event.preventDefault();
        setFeedbackSection("search");
        void run(() => search(query.trim()));
      }}>
        <label>Find an account<input ref={searchField} value={query} maxLength={80} autoComplete="off"
          placeholder="Name or account ID" onChange={event => setQuery(event.target.value)} /></label>
        <button type="submit" className="secondary-button" disabled={busy || !directory && !directoryError}>Search</button>
      </form>
      {feedbackSection === "search" && <Feedback notice={notice} />}
      {directoryError ? <p className="admin-list-state" role="alert">{directoryError}</p>
        : !directory ? <p className="admin-list-state" role="status">Loading accounts…</p>
        : directory.accounts.length === 0 ? <p className="admin-list-state">No accounts found.</p>
        : <ul className="admin-list">
          {directory.accounts.map(row => <li key={row.guest_id}>
            <button type="button" className="admin-row" disabled={busy} aria-pressed={account?.guest_id === row.guest_id}
              onClick={() => selectAccount(row)}>
              <span className="admin-row-text"><strong>{row.display_name}</strong><code>{row.guest_id}</code></span>
              <span className="admin-badge">{row.discord_linked ? "Discord" : "Guest"}</span>
            </button>
          </li>)}
        </ul>}
    </section>
    <section className="admin-panel admin-detail" aria-label="Account details">
      {!account ? <>{feedbackSection !== "search" && <Feedback notice={notice} />}
        <SelectionHint title="Select an account">Use the account ID to distinguish accounts with the same name.</SelectionHint>
      </> : <>
        <header className="admin-selection-heading">
          <div>
            <h2 tabIndex={-1} ref={detail}>{account.display_name}</h2>
            <p><span>Account ID</span> <code>{account.guest_id}</code></p>
          </div>
          <div className="admin-badges">
            <span className="admin-badge">{account.discord_linked ? "Discord sign-in" : "Guest session"}</span>
            {account.bootstrap && <span className="admin-badge admin-badge-protected">Bootstrap administrator</span>}
          </div>
        </header>
        {active && manageRoles && can("account.read") && <AdminPlayerStats key={account.guest_id} id={account.guest_id} />}
        <div className="admin-change-selection">
          <button type="button" className="secondary-button" disabled={busy} onClick={() => {
            setAccount(undefined);
            setConfirmation(undefined);
            setNotice(undefined);
            requestAnimationFrame(() => searchField.current?.focus());
          }}>Back to account directory</button>
        </div>
        {manageRoles && <section className="admin-detail-section" aria-labelledby="grants-title">
          <h3 id="grants-title">Role grants</h3>
          {allRoles.some(role => role.implicit) && <p className="admin-muted">Basic applies automatically to every player, including guests.</p>}
          {currentGrants === undefined ? busy && <p className="admin-muted" role="status">Loading grants…</p>
            : currentGrants.length === 0 ? <p className="admin-muted">No additional roles assigned.</p>
            : <ul className="admin-grants">
              {currentGrants.map(grant => {
                const role = allRoles.find(item => item.role_id === grant.role_id);
                return <li key={grant.role_id + "/" + grant.game_id}>
                  <div className="admin-row-text"><strong>{role?.name ?? grant.role_id}</strong>
                    {grant.game_id ? <span className="admin-scope">Match <code>{grant.game_id}</code></span>
                      : <span className="admin-scope">System-wide</span>}</div>
                  {role && manageable(role) && <button type="button" className="admin-revoke" disabled={busy}
                    aria-label={"Revoke " + role.name + (grant.game_id ? " for match " + grant.game_id : " system-wide")}
                    onClick={() => changeGrant(grant.role_id, grant.game_id, false)}>Revoke</button>}
                </li>;
              })}
            </ul>}
          <form className="admin-grant-form" onSubmit={event => {
            event.preventDefault();
            if (selectedRole && (grantScope === "system" || scope)) changeGrant(selectedRole.role_id, scope, true);
          }}>
            <h4>Grant a role</h4>
            <div className="admin-fields">
              <label htmlFor="admin-grant-scope">Grant scope<select id="admin-grant-scope" value={grantScope} disabled={busy} onChange={event => {
                const next = event.target.value === "match" ? "match" : "system";
                if (next === "match" && !selectedRole?.permissions.some(matchPermission)) setGrantRole("");
                setGrantScope(next);
              }}>
                <option value="system">System-wide</option><option value="match">One match</option>
              </select></label>
              <label htmlFor="admin-grant-role">Role<select id="admin-grant-role" required value={grantRole} disabled={busy}
                onChange={event => setGrantRole(event.target.value)}>
                <option value="">{assignableRoles.length ? "Choose a role" : "No assignable roles"}</option>
                {assignableRoles.map(role => <option key={role.role_id} value={role.role_id}>{role.name}</option>)}
              </select></label>
              {grantScope === "match" && <label className="admin-wide-field">Match ID<input value={gameId}
                maxLength={80} required disabled={busy} autoComplete="off" onChange={event => setGameId(event.target.value)} /></label>}
            </div>
            {grantScope === "match" && selectedRole?.permissions.some(key => !matchPermission(key)) &&
              <p className="admin-muted">Only this role’s match permissions apply.</p>}
            {selectedRole && <p className="admin-action-target">
              <strong>{selectedRole.name}</strong> for <strong>{account.display_name}</strong>
              {grantScope === "system" ? " · System-wide" : scope ? <> · Match <code>{scope}</code></> : " · Enter a match ID"}
            </p>}
            <button type="submit" disabled={busy || !selectedRole || grantScope === "match" && !scope}>Grant role</button>
          </form>
          {feedbackSection === "grants" && <Feedback notice={notice} />}
        </section>}
        {(showRevoke || showDelete || account.bootstrap) && <section className="admin-detail-section" aria-labelledby="security-title">
          <h3 id="security-title">Account security</h3>
          <p className="admin-action-target"><strong>{account.display_name}</strong> · All devices</p>
          {account.bootstrap && <p className="admin-muted">This bootstrap administrator account is protected.</p>}
          {confirmation ? <Confirmation label={confirmation === "delete" ? "Confirm account deletion" : "Confirm session revocation"}
            danger={confirmation === "delete"} busy={busy} onConfirm={() => changeAccount(confirmation)} onCancel={() => {
              const trigger = confirmation === "delete" ? deleteTrigger : revokeTrigger;
              setConfirmation(undefined);
              requestAnimationFrame(() => trigger.current?.focus());
            }}>
            <p><strong>{confirmation === "delete" ? "Delete" : "Sign out"} {account.display_name}?</strong></p>
            <p><code>{account.guest_id}</code></p>
            <p>{confirmation === "delete" ? "This removes private account data. Shared match history is retained."
              : account.discord_linked ? "All devices will be signed out. The user can sign in again with Discord."
              : "All devices will be signed out. This guest account cannot be recovered."}</p>
          </Confirmation> : <div className="admin-actions">
            {showRevoke && <button type="button" ref={revokeTrigger} className="secondary-button"
              disabled={busy} onClick={() => { setNotice(undefined); setConfirmation("revoke-sessions"); }}>Revoke all sessions</button>}
            {showDelete && <button type="button" ref={deleteTrigger} className="admin-danger"
              disabled={busy} onClick={() => { setNotice(undefined); setConfirmation("delete"); }}>Delete account</button>}
          </div>}
          {feedbackSection === "security" && <Feedback notice={notice} />}
        </section>}
      </>}
    </section>
  </div>;
}
