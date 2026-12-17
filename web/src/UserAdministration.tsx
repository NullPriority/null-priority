import { lazy, Suspense, type ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { request, type Guest } from "./api";
import { type AdministrationSection } from "./lobbyRoutes";
import "./userAdministration.css";
import "./admin-workflow.css";
import type { PlayerView } from "./AdminPlayers";
import { AdminPlayerStats } from "./AdminPlayerStats";

type Permission = { key: string; label: string; match_scope: boolean };
type Role = { role_id: string; name: string; permissions: string[] };
type Account = { guest_id: string; display_name: string; discord_linked: boolean; bootstrap: boolean };
type Grant = { role_id: string; game_id: string | null };
type Access = { permissions: string[]; has_match_roles: boolean };
type Directory = { permissions: Permission[]; accounts: Account[]; roles: Role[] };
type Match = { game_id: string; status: string };
type MatchDetail = { game: Match; permissions: string[] };
type Notice = { kind: "success" | "error"; text: string };
type AccountAction = "revoke-sessions" | "delete";

const ArtworkTemplateManagement = lazy(() => import("./ArtworkTemplateManagement"));
const AdminAnalytics = lazy(() => import("./AdminAnalytics"));
const AdminDashboard = lazy(() => import("./AdminDashboard"));
const GamePerformancePanel = lazy(() => import("./GamePerformance"));
const artworkControl = "artwork.manage_templates";
const admin = "/api/v1/admin";
const accessPath = "/api/v1/me/permissions";
const blankRole: Role = { role_id: "new", name: "", permissions: [] };
const matchControls = ["match.pause", "match.resume", "match.abandon"];
const accountControls = ["account.read", "account.credentials", "account.delete", "admin.manage_roles"];
const sectionLabels: Record<AdministrationSection, string> = {
  accounts: "Accounts", roles: "Roles", permissions: "Permissions", matches: "Matches", artwork: "Artwork templates",
  performance: "Game performance", dashboard: "Dashboard", analytics: "Analytics", tokens: "Token usage",
};

const destinations: { name: string; pages: AdministrationSection[] }[] = [
  { name: "Overview", pages: ["dashboard", "analytics", "tokens"] },
  { name: "People", pages: ["accounts", "roles", "permissions"] },
  { name: "Games", pages: ["matches", "performance"] },
  { name: "Artwork", pages: ["artwork"] },
];

function AdministrationNav({ sections, selected }: { sections: AdministrationSection[]; selected?: AdministrationSection }) {
  const available = destinations.map(group => ({
    name: group.name,
    pages: group.pages.filter(page => sections.includes(page)),
  })).filter(group => group.pages.length > 0);
  const active = available.find(group => selected && group.pages.includes(selected));
  return <>
    <nav className="admin-nav admin-categories" aria-label="Administration">
      {available.map(group => {
        const only = group.pages.length === 1;
        return <a key={group.name} href={"#/admin/" + group.pages[0]}
          aria-current={active === group ? (only ? "page" : "location") : undefined}>
          {only ? sectionLabels[group.pages[0]] : group.name}
        </a>;
      })}
    </nav>
    {active && active.pages.length > 1 && <nav className="admin-nav admin-context" aria-label={active.name}>
      {active.pages.map(item => <a key={item} href={"#/admin/" + item}
        aria-current={selected === item ? "page" : undefined}>{sectionLabels[item]}</a>)}
    </nav>}
  </>;
}

function send<T>(path: string, method: string, body?: unknown) {
  return request<T>(path, { method, ...(body === undefined ? {} : { body: JSON.stringify(body) }) });
}

function errorText(error: unknown) {
  return error instanceof Error ? error.message : String(error);
}

export function hasAdministrationAccess(value: Access | null | undefined): value is Access {
  return !!value && (value.has_match_roles || [...accountControls, ...matchControls, artworkControl]
    .some(key => value.permissions.includes(key)));
}

export function useAdministrationAccess(guestId: string) {
  const [result, setResult] = useState<{ guestId: string; access: Access | null }>();
  const pending = useRef<AbortController>(null);
  const refresh = useCallback(() => {
    pending.current?.abort();
    const controller = new AbortController();
    pending.current = controller;
    void request<Access>(accessPath, { signal: controller.signal, cache: "no-store" })
      .then(access => {
        if (!controller.signal.aborted) setResult({ guestId, access });
      }, () => {
        if (!controller.signal.aborted) setResult({ guestId, access: null });
      });
  }, [guestId]);

  useEffect(() => {
    refresh();
    window.addEventListener("focus", refresh);
    return () => {
      pending.current?.abort();
      window.removeEventListener("focus", refresh);
    };
  }, [refresh]);

  return { access: result?.guestId === guestId ? result.access : undefined, refresh };
}

export function AdministrationPage({ guest, access, section, profile, refreshAccess }: {
  guest: Guest; access: Access | null | undefined; section?: AdministrationSection; profile?: string; refreshAccess: () => void;
}) {
  const sections: AdministrationSection[] = [];
  if (hasAdministrationAccess(access)) {
    const can = (key: string) => access.permissions.includes(key);
    if (can("admin.manage_roles") && can("account.read")) sections.push("dashboard", "analytics", "tokens");
    if (accountControls.some(can)) sections.push("accounts");
    if (can("admin.manage_roles")) sections.push("roles", "permissions");
    if (access.has_match_roles || matchControls.some(can)) sections.push("matches");
    if (can(artworkControl)) sections.push("artwork");
    if (can("admin.manage_roles") && can("match.performance")) sections.push("performance");
  }
  const selected = section ?? sections[0];
  const heading = useRef<HTMLHeadingElement>(null);
  const playerView = useRef<PlayerView | undefined>(undefined);
  const [visitedAccounts, setVisitedAccounts] = useState(false);
  const [roleRevision, setRoleRevision] = useState(0);

  useEffect(() => {
    heading.current?.focus({ preventScroll: true });
    window.scrollTo({ top: 0, behavior: "instant" });
  }, []);

  useEffect(() => {
    if (selected === "accounts" && access?.permissions.some(key => accountControls.includes(key))) {
      setVisitedAccounts(true);
    }
  }, [selected, access]);

  return <main className="admin-page" aria-labelledby="admin-title">
    <header className="admin-masthead">
      <div className="admin-topline">
        <a className="admin-back" href="#"><span aria-hidden="true">←</span> Back to lobby</a>
        <span className="admin-operator"><span>Signed in as</span> <strong>{guest.display_name}</strong></span>
      </div>
      <h1 id="admin-title" tabIndex={-1} ref={heading}>Administration</h1>
    </header>
    {access === undefined ? <p className="admin-page-state" role="status">Checking administration access…</p>
      : !hasAdministrationAccess(access) ? <p className="admin-page-state" role="status">
        You don’t have access to administration.
      </p> : <>
        <AdministrationNav sections={sections} selected={selected} />
        {sections.includes("accounts") && (selected === "accounts" || visitedAccounts) &&
          <div hidden={selected !== "accounts"}>
            <AccountsPanel key={profile ?? "all"} profile={profile} guestId={guest.guest_id} access={access} refreshAccess={refreshAccess}
              active={selected === "accounts"} roleRevision={roleRevision} />
          </div>}
        {selected && !sections.includes(selected) ? <p className="admin-page-state" role="status">
          You don’t have access to {sectionLabels[selected].toLowerCase()}.
        </p> : selected === "analytics" ? <Suspense fallback={<p role="status">Loading analytics…</p>}>
          <AdminAnalytics key={guest.guest_id} operator={guest.guest_id} />
        </Suspense> : selected === "dashboard" || selected === "tokens" ? <Suspense fallback={<p role="status">Loading dashboard…</p>}>
          <AdminDashboard playerView={playerView} key={guest.guest_id} tokens={selected === "tokens"} />
        </Suspense> : selected === "roles" ? <RolesPanel access={access} refreshAccess={refreshAccess}
          onRoleChange={() => setRoleRevision(revision => revision + 1)} />
          : selected === "permissions" ? <PermissionsPanel />
          : selected === "matches" ? <MatchesPanel />
          : selected === "artwork" ? <Suspense fallback={<p role="status">Loading template management…</p>}>
            <ArtworkTemplateManagement />
          </Suspense> : selected === "performance" ? <Suspense fallback={<p role="status">Loading game performance…</p>}>
            <GamePerformancePanel key={guest.guest_id} />
          </Suspense> : null}
      </>}
  </main>;
}

function useAdminAction() {
  const active = useRef(false);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<Notice>();
  async function run(action: () => Promise<void>) {
    if (active.current) return;
    active.current = true;
    setBusy(true);
    setNotice(undefined);
    try {
      await action();
    } catch (error) {
      setNotice({ kind: "error", text: errorText(error) });
    } finally {
      active.current = false;
      setBusy(false);
    }
  }
  return { busy, notice, setNotice, run };
}

function Feedback({ notice }: { notice: Notice | undefined }) {
  return notice && <p className={"admin-notice admin-notice-" + notice.kind}
    role={notice.kind === "error" ? "alert" : "status"}>{notice.text}</p>;
}

function Confirmation({ label, danger = false, busy, onConfirm, onCancel, children }: {
  label: string; danger?: boolean; busy: boolean; onConfirm: () => void; onCancel: () => void; children: ReactNode;
}) {
  const cancel = useRef<HTMLButtonElement>(null);
  useEffect(() => { cancel.current?.focus(); }, []);
  return <div className={"admin-confirm" + (danger ? " admin-confirm-danger" : "")}>
    {children}
    <div className="admin-actions">
      <button type="button" className={danger ? "admin-danger-fill" : "admin-warning-fill"} disabled={busy}
        onClick={onConfirm}>{label}</button>
      <button type="button" className="secondary-button" ref={cancel} onClick={onCancel}>Cancel</button>
    </div>
  </div>;
}

function SelectionHint({ title, children }: { title: string; children: ReactNode }) {
  return <div className="admin-selection-hint">
    <h2>{title}</h2><p>{children}</p>
  </div>;
}

function getDirectory(query = "", signal?: AbortSignal, profile?: string) {
  const params = new URLSearchParams({ query });
  if (profile) params.set("profile", profile);
  return request<Directory>(admin + "?" + params, { signal, cache: "no-store" });
}

function useDirectory(roleRevision = 0, profile?: string) {
  const [directory, setDirectory] = useState<Directory>();
  const [directoryError, setDirectoryError] = useState("");
  const submittedQuery = useRef("");
  useEffect(() => {
    const controller = new AbortController();
    void getDirectory(submittedQuery.current, controller.signal, profile).then(value => {
      if (!controller.signal.aborted) {
        setDirectory(value);
        setDirectoryError("");
      }
    }, error => {
      if (!controller.signal.aborted) setDirectoryError(errorText(error));
    });
    return () => controller.abort();
  }, [roleRevision, profile]);
  return { directory, setDirectory, directoryError, setDirectoryError, submittedQuery };
}

function AccountsPanel({ guestId, access, refreshAccess, active, roleRevision, profile }: {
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
  const assignableRoles = allRoles.filter(role => manageable(role) &&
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
          {currentGrants === undefined ? busy && <p className="admin-muted" role="status">Loading grants…</p>
            : currentGrants.length === 0 ? <p className="admin-muted">No roles assigned.</p>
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

function RolesPanel({ access, refreshAccess, onRoleChange }: {
  access: Access; refreshAccess: () => void; onRoleChange: () => void;
}) {
  const { directory, setDirectory, directoryError } = useDirectory();
  const [role, setRole] = useState<Role>(blankRole);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const deleteTrigger = useRef<HTMLButtonElement>(null);
  const editorHeading = useRef<HTMLHeadingElement>(null);
  const { busy, notice, setNotice, run } = useAdminAction();
  const can = (permission: string) => access.permissions.includes(permission);
  const stored = directory?.roles.find(item => item.role_id === role.role_id);
  const editable = (stored?.permissions ?? []).every(can);

  function selectRole(next: Role) {
    setRole(next);
    setConfirmDelete(false);
    setNotice(undefined);
    requestAnimationFrame(() => editorHeading.current?.focus());
  }

  return <div className="admin-workspace">
    <section className="admin-panel" aria-labelledby="role-directory-title">
      <div className="admin-panel-heading">
        <h2 id="role-directory-title">Role directory</h2>
        <button type="button" className="secondary-button" disabled={busy || !directory}
          onClick={() => selectRole(blankRole)}>New role</button>
      </div>
      {directoryError ? <p className="admin-list-state" role="alert">{directoryError}</p>
        : !directory ? <p className="admin-list-state" role="status">Loading roles…</p>
        : directory.roles.length === 0 ? <p className="admin-list-state">No roles created.</p>
        : <ul className="admin-list">
          {directory.roles.map(item => <li key={item.role_id}>
            <button type="button" className="admin-row" disabled={busy} aria-pressed={item.role_id === role.role_id}
              onClick={() => selectRole(item)}>
              <span className="admin-row-text"><strong>{item.name}</strong>
                <span className="admin-muted">{item.permissions.length} {item.permissions.length === 1 ? "permission" : "permissions"}</span></span>
            </button>
          </li>)}
        </ul>}
    </section>
    {directory && <section className="admin-panel admin-detail" aria-labelledby="role-editor-title">
      <header className="admin-selection-heading">
        <h2 id="role-editor-title" tabIndex={-1} ref={editorHeading}>{stored ? "Edit role" : "Create a role"}</h2>
      </header>
      <form className="admin-detail-section admin-role-form" onSubmit={event => {
        event.preventDefault();
        if (!editable) return;
        void run(async () => {
          const name = role.name.trim();
          const saved = await send<{ role_id: string }>(admin + "/roles/" + encodeURIComponent(role.role_id), "PUT", {
            name, permissions: role.permissions,
          });
          setRole({ ...role, name, role_id: saved.role_id });
          refreshAccess();
          onRoleChange();
          setDirectory(await getDirectory());
          setNotice({ kind: "success", text: "Role saved." });
        });
      }}>
        {!editable && <p className="admin-muted">This role includes permissions you can’t manage.</p>}
        <label>Role name<input required maxLength={60} value={role.name} disabled={!editable || busy}
          onChange={event => setRole({ ...role, name: event.target.value })} /></label>
        <fieldset>
          <legend>Permissions</legend>
          {directory.permissions.map(permission => <label key={permission.key} className="admin-permission-check">
            <input type="checkbox" disabled={busy || !editable || !can(permission.key)}
              checked={role.permissions.includes(permission.key)} onChange={event => setRole({
                ...role, permissions: event.target.checked
                  ? [...role.permissions, permission.key] : role.permissions.filter(key => key !== permission.key),
              })} />
            <span>{permission.label}</span>
            {permission.match_scope && <small>Match scope available</small>}
          </label>)}
        </fieldset>
        <button type="submit" disabled={busy || confirmDelete || !editable || !role.name.trim() || !role.permissions.every(can)}>Save role</button>
        <Feedback notice={notice} />
      </form>
      {stored && editable && <div className="admin-detail-section admin-role-delete">
        {confirmDelete ? <Confirmation label="Confirm role deletion" danger busy={busy}
          onCancel={() => {
            setConfirmDelete(false);
            requestAnimationFrame(() => deleteTrigger.current?.focus());
          }} onConfirm={() => {
            setConfirmDelete(false);
            void run(async () => {
              await send(admin + "/roles/" + encodeURIComponent(stored.role_id), "DELETE");
              setRole(blankRole);
              refreshAccess();
              onRoleChange();
              setDirectory(await getDirectory());
              setNotice({ kind: "success", text: "Role deleted." });
            });
          }}>
          <p><strong>Delete {stored.name}?</strong></p>
          <p>This removes the role and revokes every grant that uses it.</p>
        </Confirmation> : <button type="button" ref={deleteTrigger} className="admin-danger" disabled={busy}
          onClick={() => { setNotice(undefined); setConfirmDelete(true); }}>Delete role</button>}
      </div>}
    </section>}
  </div>;
}

function PermissionsPanel() {
  const { directory, directoryError } = useDirectory();
  return <section className="admin-panel" aria-labelledby="permission-catalog-title">
    <div className="admin-panel-heading"><h2 id="permission-catalog-title">Permission catalog</h2></div>
    {directoryError ? <p className="admin-list-state" role="alert">{directoryError}</p>
      : !directory ? <p className="admin-list-state" role="status">Loading permissions…</p>
      : <table className="admin-permissions">
        <thead><tr><th scope="col">Permission</th><th scope="col">Grant scope</th></tr></thead>
        <tbody>{directory.permissions.map(permission => <tr key={permission.key}>
          <th scope="row"><strong>{permission.label}</strong><code>{permission.key}</code></th>
          <td>{permission.match_scope ? "System-wide or one match" : "System-wide"}</td>
        </tr>)}</tbody>
      </table>}
  </section>;
}

function MatchStatus({ status }: { status: string }) {
  const label = status === "aborted" ? "Abandoned" : status.charAt(0).toUpperCase() + status.slice(1);
  return <span className={"admin-badge admin-match-" + status}>{label}</span>;
}

function MatchesPanel() {
  const [matchId, setMatchId] = useState("");
  const [detail, setDetail] = useState<MatchDetail>();
  const [matches, setMatches] = useState<Match[]>();
  const [listError, setListError] = useState("");
  const [confirmAbandon, setConfirmAbandon] = useState(false);
  const [pendingMessage, setPendingMessage] = useState("");
  const matchHeading = useRef<HTMLHeadingElement>(null);
  const abandonTrigger = useRef<HTMLButtonElement>(null);
  const { busy, notice, setNotice, run } = useAdminAction();
  const match = detail?.game;
  const selectedId = match?.game_id;
  const can = (key: string) => detail?.permissions.includes(key);
  const canPause = match?.status === "active" && can("match.pause");
  const canResume = match?.status === "paused" && can("match.resume");
  const canAbandon = (match?.status === "active" || match?.status === "paused") && can("match.abandon");

  useEffect(() => {
    const controller = new AbortController();
    void request<{ games: Match[] }>(admin + "/matches", { signal: controller.signal, cache: "no-store" })
      .then(result => setMatches(result.games), error => {
        if (!controller.signal.aborted) setListError(errorText(error));
      });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (selectedId) matchHeading.current?.focus();
  }, [selectedId]);

  function findMatch(id: string) {
    if (!id || busy) return;
    setDetail(undefined);
    setConfirmAbandon(false);
    setPendingMessage("Looking up match…");
    void run(async () => {
      setDetail(await request<MatchDetail>(admin + "/matches/" + encodeURIComponent(id), { cache: "no-store" }));
    });
  }

  function controlMatch(action: "stop" | "resume" | "abandon") {
    if (!detail) return;
    setConfirmAbandon(false);
    setPendingMessage(action === "stop" ? "Pausing match…" : action === "resume" ? "Resuming match…" : "Abandoning match…");
    void run(async () => {
      const result = await send<{ game: Match }>("/api/v1/games/" + encodeURIComponent(detail.game.game_id) + "/" + action,
        "POST", action === "stop" ? { reason: "Match paused by a moderator" } : action === "resume" ? {} : undefined);
      setDetail({ ...detail, game: result.game });
      setMatches(prior => action === "abandon"
        ? prior?.filter(game => game.game_id !== result.game.game_id)
        : prior?.map(game => game.game_id === result.game.game_id ? result.game : game));
      setNotice({ kind: "success", text: action === "stop" ? "Match paused." : action === "resume" ? "Match resumed." : "Match abandoned." });
    });
  }

  return <div className="admin-workspace">
    <section className="admin-panel" aria-labelledby="match-directory-title">
      <div className="admin-panel-heading"><h2 id="match-directory-title">Active and paused matches</h2></div>
      <form className="admin-search" onSubmit={event => { event.preventDefault(); findMatch(matchId.trim()); }}>
        <label>Match ID<input required value={matchId} maxLength={80} autoComplete="off"
          onChange={event => setMatchId(event.target.value)} /></label>
        <button type="submit" className="secondary-button" disabled={busy}>Find match</button>
      </form>
      {listError ? <p className="admin-list-state" role="alert">{listError}</p>
        : !matches ? <p className="admin-list-state" role="status">Loading matches…</p>
        : matches.length === 0 ? <p className="admin-list-state">No active or paused matches available.</p>
        : <ul className="admin-list">
          {matches.map(game => <li key={game.game_id}>
            <button type="button" className="admin-row" disabled={busy} aria-pressed={game.game_id === selectedId}
              onClick={() => findMatch(game.game_id)}>
              <code>{game.game_id}</code><MatchStatus status={game.status} />
            </button>
          </li>)}
        </ul>}
    </section>
    <section className="admin-panel admin-detail" aria-label="Match details">
      {!match ? <>{busy ? <p className="admin-list-state" role="status">{pendingMessage}</p> : <>
        <Feedback notice={notice} />
        <SelectionHint title="Select a match">Choose a recent match or look it up by ID.</SelectionHint>
      </>}</> : <>
        <header className="admin-selection-heading">
          <div><h2 tabIndex={-1} ref={matchHeading}>Match details</h2><p><span>Match ID</span> <code>{match.game_id}</code></p></div>
          <MatchStatus status={match.status} />
        </header>
        <section className="admin-detail-section" aria-labelledby="match-controls-title">
          <h3 id="match-controls-title">Match controls</h3>
          {confirmAbandon && canAbandon ? <Confirmation label="Confirm abandonment" danger busy={busy}
            onCancel={() => {
              setConfirmAbandon(false);
              requestAnimationFrame(() => abandonTrigger.current?.focus());
            }} onConfirm={() => controlMatch("abandon")}>
            <p><strong>Abandon this match?</strong></p>
            <p>The match ends and stays in history without a win, loss, or draw.</p>
          </Confirmation> : canPause || canResume || canAbandon ? <div className="admin-actions">
            {canPause && <button type="button" disabled={busy} onClick={() => controlMatch("stop")}>Pause match</button>}
            {canResume && <button type="button" disabled={busy} onClick={() => controlMatch("resume")}>Resume match</button>}
            {canAbandon && <button type="button" ref={abandonTrigger} className="admin-danger" disabled={busy}
              onClick={() => { setNotice(undefined); setConfirmAbandon(true); }}>Abandon match</button>}
          </div> : <p className="admin-muted">No controls available for this match.</p>}
          {busy && <p className="admin-operation admin-muted" role="status">{pendingMessage}</p>}
          <Feedback notice={notice} />
        </section>
      </>}
    </section>
  </div>;
}
