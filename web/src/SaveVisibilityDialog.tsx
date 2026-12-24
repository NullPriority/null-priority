import { useId, useLayoutEffect, useRef } from "react";
import "./save-visibility.css";

export function SaveVisibilityDialog({ kind, onSave, onCancel, onSkip }: {
  kind: "deck" | "template";
  onSave: (isPublic: boolean) => void;
  onCancel: () => void;
  onSkip?: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const heading = useId();
  const description = useId();
  useLayoutEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    dialog.querySelector("h2")?.focus();
    return () => dialog.close();
  }, []);
  return <dialog ref={ref} className="save-visibility" aria-labelledby={heading} aria-describedby={description}
    onCancel={(event) => { event.preventDefault(); event.stopPropagation(); onCancel(); }}>
    <h2 id={heading} tabIndex={-1}>Who can see this {kind}?</h2>
    <div id={description}>
      <p>{kind === "deck"
        ? "Anyone can find a public deck in Discover, see its selected artwork and copy the list. Making it private later won’t remove existing copies or revoke sharing links."
        : "Anyone can see your display name, sample card and full recipe, including written directions. Other creators can use it on their decks. Making it private later won’t undo earlier uses."}</p>
      <p>Save privately to keep this {kind} out of public listings.</p>
      {onSkip && <p>You can also use this deck at the table without adding it to your library.</p>}
    </div>
    <div className="save-visibility-actions">
      <button type="button" onClick={() => onSave(true)}>Save as public</button>
      <button type="button" className="secondary-button" onClick={() => onSave(false)}>Save as private</button>
      {onSkip && <button type="button" className="secondary-button" onClick={onSkip}>Use without saving</button>}
      <button type="button" className="secondary-button" onClick={onCancel}>Cancel</button>
    </div>
  </dialog>;
}
