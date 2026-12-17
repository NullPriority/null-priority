import { useEffect, useId, useRef, useState } from "react";
import "./artwork-batch-review.css";

type Props = {
  title: string;
  scope: string;
  items: string[];
  detail: string;
  action: string;
  acknowledge?: string;
  disabled?: boolean;
  onCancel: () => void;
  onConfirm: () => void;
};

/** Review the actual operation, including cards outside a filtered view. */
export function ArtworkBatchReview({ title, scope, items, detail, action, acknowledge, disabled, onCancel, onConfirm }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const id = useId();
  const [accepted, setAccepted] = useState(false);
  useEffect(() => {
    const element = dialog.current!;
    element.showModal();
    return () => element.close();
  }, []);
  return <dialog ref={dialog} className="artwork-batch-review" aria-labelledby={id}
    onCancel={event => { event.preventDefault(); onCancel(); }}>
    <h3 id={id}>{title}</h3>
    <strong>{scope} · {items.length}</strong>
    <p>{detail}</p>
    <ul tabIndex={0} aria-label="Included in this action">
      {items.map((name, i) => <li key={i}>{name}</li>)}
    </ul>
    {acknowledge && <label><input type="checkbox" checked={accepted}
      onChange={e => setAccepted(e.currentTarget.checked)} />{acknowledge}</label>}
    <div>
      <button type="button" className="secondary-button" onClick={onCancel} autoFocus>Cancel</button>
      <button type="button" disabled={disabled || !items.length || Boolean(acknowledge && !accepted)}
        onClick={onConfirm}>{action}</button>
    </div>
  </dialog>;
}
