import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import Markdown from "react-markdown";
import { api, type DeckPrimerVisibility, type SavedDeckPrimer } from "./api";
import "./deck-primer.css";

const blankPrimer: SavedDeckPrimer = { markdown: "", visibility: "public" };

export function DeckPrimerReader({ markdown }: { markdown: string }) {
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
      <div ref={content}><Markdown skipHtml disallowedElements={["img"]}>{markdown}</Markdown></div>
    </div>
  </div>;
}

export function DeckPrimerEditor({ deckId, publicDraft, generated, onDirty }: {
  deckId?: string;
  publicDraft: boolean;
  generated?: { markdown: string };
  onDirty: (dirty: boolean) => void;
}) {
  const title = useId();
  const [markdown, setMarkdown] = useState("");
  const [visibility, setVisibility] = useState<DeckPrimerVisibility>("public");
  const [saved, setSaved] = useState(blankPrimer);
  const [loading, setLoading] = useState(Boolean(deckId));
  const [readingFailed, setReadingFailed] = useState(false);
  const [retry, setRetry] = useState(0);
  const [saving, setSaving] = useState(false);
  const [preview, setPreview] = useState(false);
  const [status, setStatus] = useState("");
  const [problem, setProblem] = useState("");
  const disclosure = useRef<HTMLDetailsElement>(null);
  const savedValue = useRef(blankPrimer);
  const dirty = markdown !== saved.markdown || visibility !== saved.visibility;

  useEffect(() => {
    if (!deckId) return;
    const controller = new AbortController();
    setLoading(true);
    setReadingFailed(false);
    void api.deckPrimer(deckId, controller.signal).then((result) => {
      if (controller.signal.aborted) return;
      const previous = savedValue.current;
      savedValue.current = result;
      setMarkdown((current) => current === previous.markdown ? result.markdown : current);
      setVisibility((current) => current === previous.visibility ? result.visibility : current);
      setSaved(result);
    }).catch((caught) => {
      if (controller.signal.aborted) return;
      setReadingFailed(true);
      setProblem(caught instanceof Error ? caught.message : "Could not load the saved primer.");
    }).finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [deckId, retry]);

  useEffect(() => {
    if (!generated) return;
    if (disclosure.current) disclosure.current.open = true;
    setMarkdown(generated.markdown);
    setPreview(false);
    setStatus("Codex draft loaded. Edit it here and save when ready.");
  }, [generated]);

  useEffect(() => { onDirty(dirty); }, [dirty, onDirty]);

  async function save() {
    if (!deckId || saving || loading || readingFailed) return;
    setSaving(true);
    setStatus("");
    setProblem("");
    try {
      const result = await api.saveDeckPrimer(deckId, { markdown, visibility });
      savedValue.current = result;
      setMarkdown(result.markdown);
      setVisibility(result.visibility);
      setSaved(result);
      setStatus(result.markdown ? "Primer saved." : "Primer cleared.");
    } catch (caught) {
      setProblem(caught instanceof Error ? caught.message : "Could not save the primer.");
    } finally {
      setSaving(false);
    }
  }

  return <details ref={disclosure} className="deck-primer-panel">
    <summary id={title}>Deck primer</summary>
    <section aria-labelledby={title}>
      <label>Primer visibility
        <select value={visibility} disabled={saving || loading}
          onChange={(event) => setVisibility(event.target.value as DeckPrimerVisibility)}>
          <option value="public">Public</option>
          <option value="private">Private</option>
          <option value="followers">Followers only</option>
        </select>
      </label>
      <p>{publicDraft ? "This setting controls who can read the primer from Discover and during a game."
        : "Only you can read the primer while this deck is private."}</p>
      <div className="deck-workspace-tools">
        <button type="button" className="secondary-button" aria-pressed={!preview} onClick={() => setPreview(false)}>Edit Markdown</button>
        <button type="button" className="secondary-button" aria-pressed={preview} onClick={() => setPreview(true)}>Preview primer</button>
      </div>
      {preview ? markdown.trim() ? <DeckPrimerReader markdown={markdown} /> : <p>No primer text yet.</p>
        : <label>Primer Markdown
          <textarea disabled={saving || loading} rows={9} maxLength={24000} value={markdown}
            onChange={(event) => setMarkdown(event.target.value)} />
        </label>}
      <div className="deck-workspace-tools">
        <button type="button" disabled={!deckId || loading || readingFailed || saving || !dirty}
          onClick={() => void save()}>{saving ? "Saving primer…" : "Save primer"}</button>
        {!deckId && markdown.trim() && <small>Save your deck draft to attach the primer.</small>}
        {readingFailed && <button type="button" className="secondary-button"
          onClick={() => { setProblem(""); setRetry((count) => count + 1); }}>Retry loading primer</button>}
      </div>
      {loading && <p role="status">Loading primer…</p>}
      {status && <p role="status">{status}</p>}
      {problem && <p role="alert" className="deck-workspace-error">{problem}</p>}
    </section>
  </details>;
}
