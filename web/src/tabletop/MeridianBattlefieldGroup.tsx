import { useLayoutEffect, useRef, useState, type FormEvent } from "react";
import { QuantityField } from "../QuantityField";
import type { CardPlacement, SceneCard } from "./scene/boardLayout";
import styles from "./meridianFrame.module.css";

export type GroupManaAction = Readonly<{
  id: string;
  label: string;
  refs: readonly string[];
  submit: (refs: readonly string[]) => boolean;
}>;

export function MeridianBattlefieldGroup({ row, mana, inspect, activate, close }: {
  row: CardPlacement;
  mana: readonly GroupManaAction[];
  inspect?: (ref: string, anchor: HTMLButtonElement, entered: boolean) => void;
  activate?: (row: CardPlacement, member: SceneCard) => void;
  close: () => void;
}) {
  const members = row.stack ?? [];
  const [copy, setCopy] = useState<{ id?: string; ordinal: string }>({ id: members[0]?.id, ordinal: "1" });
  const [ability, setAbility] = useState(mana[0]?.id);
  const [quantity, setQuantity] = useState("1");
  const [choosing, setChoosing] = useState(false);
  const copyId = copy.id;
  const memberIndex = members.findIndex(card => card.id === copyId);
  const member = members[memberIndex];
  const memberMissing = copyId !== undefined && !member;
  const memberButton = useRef<HTMLButtonElement>(null);
  useLayoutEffect(() => {
    if (memberMissing && memberButton.current && copyId) inspect?.(copyId, memberButton.current, false);
  }, [copyId, memberMissing, inspect]);
  const action = ability === undefined ? mana[0] : mana.find(option => option.id === ability);
  const count = Number(quantity);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (action && Number.isInteger(count) && count >= 1 && count <= action.refs.length
        && action.submit(action.refs.slice(0, count))) close();
  }

  return <section className={styles.groupControls}>
    {mana.length > 0 && <form onSubmit={submit}>
      {(mana.length > 1 || !action) && <label>Mana ability
        <select value={action?.id ?? ""} onChange={event => { setAbility(event.target.value); setQuantity("1"); }}>
          {!action && <option value="" disabled>Choose a mana ability</option>}
          {mana.map(option => <option key={option.id} value={option.id}>{option.label}</option>)}
        </select>
      </label>}
      {action && <>
        <QuantityField label="Tap for mana" accessibleName="Tap for mana" meridian min={1} max={action.refs.length}
          value={quantity} inputProps={{ required: true }} onValue={next => { setAbility(action.id); setQuantity(next); }} />
        <button type="button" onClick={() => { setAbility(action.id); setQuantity(String(action.refs.length)); }}>
          All {action.refs.length}
        </button>
        <button type="submit" disabled={!Number.isInteger(count) || count < 1 || count > action.refs.length}>Tap {count > 0 ? count : ""}</button>
      </>}
    </form>}
    <button type="button" aria-expanded={choosing} aria-disabled={!members.length || undefined}
      onClick={() => { if (members.length) setChoosing(!choosing); }}>Choose a copy</button>
    {!members.length && (!choosing || !memberMissing) && <p role="status">This group is no longer on the battlefield.</p>}
    {choosing && <div className={styles.groupMember}>
      {members.length > 0 && <QuantityField label="Copy" accessibleName={`Copy of ${members.length}`} suffix={`of ${members.length}`}
        meridian min={1} max={members.length} value={member ? String(memberIndex + 1) : memberMissing ? "" : copy.ordinal}
        onValue={ordinal => setCopy({ id: members[Number(ordinal) - 1]?.id, ordinal })} />}
      {copyId !== undefined && <button ref={memberButton} type="button" aria-disabled={memberMissing || undefined}
        onFocus={event => member && inspect?.(member.id, event.currentTarget, true)}
        onBlur={event => inspect?.(copyId, event.currentTarget, false)}
        onMouseEnter={event => member && inspect?.(member.id, event.currentTarget, true)}
        onMouseLeave={event => inspect?.(copyId, event.currentTarget, false)}
        onClick={() => {
          if (!member) return;
          close();
          activate?.(row, member);
        }}>{member?.name ?? "Copy unavailable"}</button>}
      {memberMissing && <small role="status">This copy is no longer in the group.</small>}
    </div>}
  </section>;
}
