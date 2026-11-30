import { useId, useState } from "react";
import type { RoomRuleZero as Checklist } from "./api";
import "./room-rule-zero.css";

const emptyChecklist: Checklist = { bracket: null, proxy_policy: null, house_rules: "", expected_minutes: null };

type Draft = { bracket: string; rules: string };

function editingDraft(value?: Checklist): Draft {
  return {
    bracket: value?.bracket?.toString() ?? "",
    rules: value?.house_rules ?? "",
  };
}

export function RoomRules({ value, disabled, onSave }: {
  value?: Checklist;
  disabled: boolean;
  onSave?: (next: Checklist) => Promise<void>;
}) {
  const heading = useId();
  const [draft, setDraft] = useState<Draft | null>(null);
  const [problem, setProblem] = useState("");
  const [notice, setNotice] = useState("");

  async function save(next: Checklist) {
    if (!onSave) return;
    setProblem("");
    setNotice("");
    try {
      await onSave(next);
      setDraft(null);
      setNotice(next.bracket !== null || next.house_rules ? "Room rules saved." : "Room rules cleared.");
    } catch (error) {
      setProblem(error instanceof Error ? error.message : "Couldn’t save room rules.");
    }
  }

  if (!value && !onSave) return null;
  return <section className="panel room-rule-zero" aria-labelledby={heading}>
    <header className="rule-zero-heading">
      <h2 id={heading}>Room rules</h2>
      {onSave && !draft && <button type="button" className="quiet-button" disabled={disabled} onClick={() => {
        setProblem("");
        setNotice("");
        setDraft(editingDraft(value));
      }}>Edit room rules</button>}
    </header>
    {value && !draft && <dl className="rule-zero-summary">
      {value.bracket !== null && <div><dt>Commander bracket</dt><dd>{value.bracket}</dd></div>}
      {value.house_rules && <div className="rule-zero-notes"><dt>House rules</dt><dd>{value.house_rules}</dd></div>}
    </dl>}
    {onSave && draft && <form className="rule-zero-form" onSubmit={(event) => {
      event.preventDefault();
      if (!disabled) void save({
        bracket: draft.bracket ? Number(draft.bracket) : null,
        proxy_policy: null,
        house_rules: draft.rules.trim(),
        expected_minutes: null,
      });
    }}>
      <fieldset disabled={disabled}>
        <label>Commander bracket
          <select value={draft.bracket} onChange={(event) => setDraft({ ...draft, bracket: event.target.value })}>
            <option value="">Not set</option>
            {[1, 2, 3, 4, 5].map((bracket) => <option key={bracket} value={bracket}>{bracket}</option>)}
          </select>
        </label>
        <label className="rule-zero-notes">House rules
          <textarea rows={2} maxLength={500} value={draft.rules}
            placeholder="For example, no mass land destruction or extra turns"
            onChange={(event) => setDraft({ ...draft, rules: event.target.value })} />
        </label>
      </fieldset>
      <div className="community-table-actions">
        <button type="submit" className="secondary-button" disabled={disabled}>Save room rules</button>
        <button type="button" className="quiet-button" disabled={disabled} onClick={() => {
          setDraft(null);
          setProblem("");
        }}>Cancel</button>
        {value && <button type="button" className="quiet-button" disabled={disabled}
          onClick={() => void save(emptyChecklist)}>Clear room rules</button>}
      </div>
    </form>}
    {notice && <p role="status">{notice}</p>}
    {problem && <p role="alert">{problem}</p>}
  </section>;
}
