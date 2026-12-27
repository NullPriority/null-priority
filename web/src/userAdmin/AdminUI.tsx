import { type ReactNode, useEffect, useRef, useState } from "react";
import { type AdministrationSection } from "../lobbyRoutes";
import { type Directory, type Notice, destinations, errorText, getDirectory, sectionLabels } from "./types.ts";

export function AdministrationNav({ sections, selected }: { sections: AdministrationSection[]; selected?: AdministrationSection }) {
  const available = destinations.map(group => ({
    name: group.name,
    pages: group.pages.filter(page => sections.includes(page)),
  })).filter(group => group.pages.length > 0);
  const active = available.find(group => selected && group.pages.includes(selected));
  return <>
    <nav className="admin-nav admin-categories" aria-label="Administration">
      {available.map(group => {
        const only = group.pages.length === 1 && group.pages[0] !== "matches";
        return <a key={group.name} href={"#/admin/" + group.pages[0]}
          aria-current={active === group ? (only ? "page" : "location") : undefined}>
          {only ? sectionLabels[group.pages[0]] : group.name}
        </a>;
      })}
    </nav>
    {active && (active.pages.length > 1 || selected === "matches") && <nav className="admin-nav admin-context" aria-label={active.name}>
      {active.pages.map(item => <a key={item} href={"#/admin/" + item}
        aria-current={selected === item ? "page" : undefined}>{sectionLabels[item]}</a>)}
    </nav>}
  </>;
}

export function useAdminAction() {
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

export function Feedback({ notice }: { notice: Notice | undefined }) {
  return notice && <p className={"admin-notice admin-notice-" + notice.kind}
    role={notice.kind === "error" ? "alert" : "status"}>{notice.text}</p>;
}

export function Confirmation({ label, danger = false, busy, onConfirm, onCancel, children }: {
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

export function SelectionHint({ title, children }: { title: string; children: ReactNode }) {
  return <div className="admin-selection-hint">
    <h2>{title}</h2><p>{children}</p>
  </div>;
}

export function useDirectory(roleRevision = 0, profile?: string) {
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
