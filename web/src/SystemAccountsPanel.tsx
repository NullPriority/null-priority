import { type FormEvent, useEffect, useState } from "react";
import { request } from "./api";

type SystemAccount = { id: string; display_name: string; system_account: boolean };
type SystemAccounts = { can_manage: true; accounts: SystemAccount[] } | { can_manage: false };
const endpoint = "/api/v1/me/system-accounts";

export function SystemAccountsPanel({ onChange }: { onChange: () => void }) {
  const [accounts, setAccounts] = useState<SystemAccounts>();
  const [input, setInput] = useState("");
  const [search, setSearch] = useState({ query: "" });
  const [saving, setSaving] = useState<string>();
  const [problem, setProblem] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    setProblem("");
    const query = new URLSearchParams({ query: search.query });
    void request<SystemAccounts>(endpoint + "?" + query, { signal: controller.signal }).then((rows) => {
      if (!controller.signal.aborted) setAccounts(rows);
    }).catch((error: unknown) => {
      if (!controller.signal.aborted) setProblem(error instanceof Error ? error.message : "Couldn’t load system accounts.");
    });
    return () => controller.abort();
  }, [search]);

  function find(event: FormEvent) {
    event.preventDefault();
    setSearch({ query: input.trim() });
  }

  async function mark(account: SystemAccount, system: boolean) {
    setSaving(account.id);
    setProblem("");
    try {
      const result = await request<{ system_account: boolean }>(endpoint + "/" + account.id, {
        method: "PUT", body: JSON.stringify({ system_account: system }),
      });
      setAccounts((current) => current?.can_manage ? {
        can_manage: true,
        accounts: current.accounts.flatMap((item) => {
          if (item.id !== account.id) return [item];
          if (!search.query && !result.system_account) return [];
          return [{ ...item, system_account: result.system_account }];
        }),
      } : current);
      onChange();
    } catch (error) {
      setProblem(error instanceof Error ? error.message : "Couldn’t save the account.");
    } finally {
      setSaving(undefined);
    }
  }

  if (!accounts?.can_manage) return null;
  return <details className="system-accounts">
    <summary>Manage system accounts</summary>
    <p>System accounts can use tables and shared links. They’re hidden from player discovery and the online invite list.</p>
    <form className="system-account-search" onSubmit={find}>
      <label>Search accounts by name
        <input type="search" value={input} maxLength={40} onChange={(event) => setInput(event.target.value)} />
      </label>
      <button type="submit" className="secondary-button">Search accounts</button>
    </form>
    {problem && <p role="alert">{problem}</p>}
    {accounts.accounts.length === 0 && <p>{search.query ? "No matching accounts." : "No manually managed system accounts."}</p>}
    <ul className="profile-people">
      {accounts.accounts.map((account) => <li key={account.id}>
        <label className="profile-visibility">
          <input type="checkbox" checked={account.system_account} disabled={Boolean(saving)}
            aria-label={"System account for " + account.display_name}
            onChange={(event) => void mark(account, event.target.checked)} />
          {account.display_name}
        </label>
        {saving === account.id && <small role="status">Saving…</small>}
      </li>)}
    </ul>
  </details>;
}
