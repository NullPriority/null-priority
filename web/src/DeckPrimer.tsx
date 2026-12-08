import { lazy, Suspense, useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import type { DeckPrimerVisibility, SavedDeckPrimer } from "./api";
import { cardReferenceMarkdown, remarkCardReferences } from "./primerCardMarkdown";
import "./deck-primer.css";

export const blankPrimer: SavedDeckPrimer = { markdown: "", visibility: "public" };

function PrimerLoadFailure() {
  return <p role="alert">Could not load the deck primer. Reload the page to try again.</p>;
}

const Markdown = lazy(() => import("react-markdown").then(
  ({ default: Renderer }) => ({ default: Renderer }),
  () => ({ default: PrimerLoadFailure }),
));

export function DeckPrimerReader({ markdown }: { markdown: string }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const title = useId();
  const [expanded, setExpanded] = useState(false);

  return <>
    <div className="deck-primer-reader-actions">
      <button type="button" className="secondary-button" onClick={() => {
        dialog.current?.showModal();
        setExpanded(true);
      }}>Expand primer</button>
    </div>
    <Suspense fallback={<p role="status">Loading deck primer…</p>}>
      <PrimerContent markdown={markdown} />
    </Suspense>
    <dialog ref={dialog} className="deck-primer-dialog" aria-labelledby={title} onClose={() => setExpanded(false)}>
      {expanded && <>
        <header><h2 id={title}>Read primer</h2>
          <button type="button" className="secondary-button" autoFocus onClick={() => dialog.current?.close()}>Close</button>
        </header>
        <Suspense fallback={<p role="status">Loading deck primer…</p>}>
          <PrimerContent markdown={markdown} />
        </Suspense>
      </>}
    </dialog>
  </>;
}

function PrimerContent({ markdown }: { markdown: string }) {
  const content = useRef<HTMLDivElement>(null);
  const scroll = useRef<HTMLDivElement>(null);
  const [headings, setHeadings] = useState<HTMLElement[]>([]);

  useLayoutEffect(() => {
    const elements = Array.from(content.current?.querySelectorAll<HTMLElement>("h1,h2,h3,h4,h5,h6") ?? []);
    for (const element of elements) element.tabIndex = -1;
    setHeadings(elements);
  }, [markdown]);

  function openHeading(heading: HTMLElement) {
    const container = scroll.current;
    if (!container) return;
    container.scrollTop += heading.getBoundingClientRect().top - container.getBoundingClientRect().top - 12;
    heading.focus({ preventScroll: true });
  }

  return <div className="deck-primer-reader">
    {headings.length > 0 && <nav aria-label="Primer contents" className="deck-primer-contents">
      <strong>Contents</strong>
      <ul>{headings.map((heading, index) => <li key={index}>
        <button type="button" className="link-button" onClick={() => openHeading(heading)}>{heading.textContent}</button>
      </li>)}</ul>
    </nav>}
    <div ref={scroll} className="deck-primer-scroll" tabIndex={0} role="region" aria-label="Primer text">
      <div ref={content}><Markdown skipHtml disallowedElements={["img"]} remarkPlugins={[remarkCardReferences]} components={cardReferenceMarkdown}>{markdown}</Markdown></div>
    </div>
  </div>;
}

export function DeckPrimerEditor({ deckId, publicDraft, value, saved, editingOnMount, generated, dirty, saving, locked,
  archived, unknown, onChange, onSave }: {
  deckId?: string; publicDraft: boolean;
  value: SavedDeckPrimer; saved: SavedDeckPrimer; editingOnMount: boolean; generated: number;
  dirty: boolean; saving: boolean; locked: boolean; archived: boolean; unknown: boolean;
  onChange: (value: SavedDeckPrimer) => void; onSave: () => void;
}) {
  const title = useId();
  const [editing, setEditing] = useState(editingOnMount);
  const [preview, setPreview] = useState(false);
  const textarea = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    if (!generated) return;
    setEditing(true);
    setPreview(false);
  }, [generated]);

  useEffect(() => {
    if (editing && !preview) textarea.current?.focus({ preventScroll: true });
  }, [editing, preview]);

  return <section className="deck-primer-panel deck-primer-workspace" aria-labelledby={title}>
    <header>
      <h3 id={title}>Deck primer</h3>
      {!archived && <button type="button" className="secondary-button" disabled={locked}
        onClick={() => { setEditing(!editing); setPreview(false); }}>{editing ? "Read primer" : "Edit primer"}</button>}
    </header>
    {editing ? <div className="deck-primer-editor">
      <label>Primer visibility
        <select value={value.visibility} disabled={locked}
          onChange={(event) => onChange({ ...value, visibility: event.target.value as DeckPrimerVisibility })}>
          <option value="public">Public</option>
          <option value="private">Private</option>
          <option value="followers">Followers only</option>
        </select>
      </label>
      <p>{publicDraft ? "Controls access from Discover and during a game." : "Only you can read this primer while the deck is private."}</p>
      <div className="deck-workspace-tools">
        <button type="button" className="secondary-button" aria-pressed={preview}
          onClick={() => setPreview(!preview)}>{preview ? "Edit Markdown" : "Preview primer"}</button>
        <button type="button" disabled={!deckId || locked || !dirty} onClick={onSave}>
          {saving ? "Saving primer…" : "Save primer"}
        </button>
      </div>
      {preview ? value.markdown.trim() ? <DeckPrimerReader markdown={value.markdown} /> : <p>No primer text yet.</p>
        : <label>Primer Markdown
          <textarea ref={textarea} disabled={locked} rows={9} maxLength={64_000} value={value.markdown}
            onChange={(event) => onChange({ ...value, markdown: event.target.value })} />
        </label>}
    </div> : saved.markdown ? <DeckPrimerReader markdown={saved.markdown} />
      : <p>{unknown ? "Primer history is unavailable for this revision." : "No primer text yet."}</p>}
  </section>;
}
