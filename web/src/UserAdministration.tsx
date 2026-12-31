import { lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";
import { request, type Guest } from "./api";
import { type AdministrationSection } from "./lobbyRoutes";
import "./userAdministration.css";
import "./admin-workflow.css";
import type { PlayerView } from "./AdminPlayers";
import { AccountsPanel } from "./userAdmin/AccountsPanel";
import { AdministrationNav } from "./userAdmin/AdminUI";
import { MatchesPanel } from "./userAdmin/MatchesPanel";
import { PermissionsPanel, RolesPanel } from "./userAdmin/RolesAndPermissions";
import { type Access, accessPath, accountControls, artworkControl, matchControls, sectionLabels } from "./userAdmin/types.ts";

const ArtworkTemplateManagement = lazy(() => import("./ArtworkTemplateManagement"));
const AdminAnalytics = lazy(() => import("./AdminAnalytics"));
const AdminDashboard = lazy(() => import("./AdminDashboard"));
const AnimationLab = lazy(() => import("./userAdmin/animations/AnimationLab"));
const ConfigurationPanel = lazy(() => import("./userAdmin/ConfigurationPanel"));
const GamePerformancePanel = lazy(() => import("./GamePerformance"));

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
    if (can("admin.manage_roles") && can("account.read")) sections.push("dashboard", "analytics", "tokens", "animations");
    if (accountControls.some(can)) sections.push("accounts");
    if (can("admin.manage_roles")) sections.push("roles", "permissions");
    if (access.has_match_roles || matchControls.some(can) || (can("admin.manage_roles") && can("account.read"))) sections.push("matches");
    if (can(artworkControl)) sections.push("artwork");
    if (can("admin.manage_roles") && can("match.performance")) sections.push("performance");
    if (["admin.manage_roles", "account.read", "match.pause", "match.resume"].every(can)) sections.push("configuration");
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
        </p> : selected === "animations" ? <Suspense fallback={<p role="status">Loading animations…</p>}>
          <AnimationLab key={guest.guest_id} refreshAccess={refreshAccess} />
        </Suspense> : selected === "configuration" ? <Suspense fallback={<p role="status">Loading configuration…</p>}>
          <ConfigurationPanel key={guest.guest_id} refreshAccess={refreshAccess} />
        </Suspense> : selected === "analytics" ? <Suspense fallback={<p role="status">Loading analytics…</p>}>
          <AdminAnalytics key={guest.guest_id} operator={guest.guest_id} />
        </Suspense> : selected === "dashboard" || selected === "tokens" ? <Suspense fallback={<p role="status">Loading dashboard…</p>}>
          <AdminDashboard playerView={playerView} key={guest.guest_id} tokens={selected === "tokens"} />
        </Suspense> : selected === "roles" ? <RolesPanel access={access} refreshAccess={refreshAccess}
          onRoleChange={() => setRoleRevision(revision => revision + 1)} />
          : selected === "permissions" ? <PermissionsPanel />
          : selected === "matches" ? <MatchesPanel
            key={JSON.stringify([guest.guest_id, access.has_match_roles, [...access.permissions].sort()])}
            readBoard={access.permissions.includes("admin.manage_roles") && access.permissions.includes("account.read")} />
          : selected === "artwork" ? <Suspense fallback={<p role="status">Loading template management…</p>}>
            <ArtworkTemplateManagement />
          </Suspense> : selected === "performance" ? <Suspense fallback={<p role="status">Loading game performance…</p>}>
            <GamePerformancePanel key={guest.guest_id} />
          </Suspense> : null}
      </>}
  </main>;
}
