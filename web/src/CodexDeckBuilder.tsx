import { useEffect, useRef, useState } from "react";
import { api, type DeckBracket, type DeckBuildProposal } from "./api";

export function CodexDeckBuilder({ bracket, disabled, draftHasCards, onUse }: {
  bracket: DeckBracket | null; disabled: boolean; draftHasCards: boolean;
  onUse: (proposal: DeckBuildProposal) => void;
}) {
  const [commander, setCommander] = useState("");
  const [brief, setBrief] = useState("");
  const [proposal, setProposal] = useState<DeckBuildProposal>();
  const [omitted, setOmitted] = useState<Set<number>>(new Set());
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const [confirmReplace, setConfirmReplace] = useState(false);
  const request = useRef<AbortController | null>(null);

  useEffect(() => () => request.current?.abort(), []);

  async function build() {
    if (disabled || busy || !commander.trim() || !brief.trim()) return;
    const controller = new AbortController();
    request.current = controller;
    setBusy(true);
    setProblem("");
    setProposal(undefined);
    setConfirmReplace(false);
    try {
      const result = await api.buildCommanderDeck({ commander: commander.trim(), brief: brief.trim(), bracket }, controller.signal);
      if (controller.signal.aborted) return;
      setOmitted(new Set());
      setProposal(result);
    } catch (error) {
      if (!controller.signal.aborted) setProblem(error instanceof Error ? error.message : "Could not build a deck.");
    } finally {
      if (!controller.signal.aborted) setBusy(false);
      request.current = null;
    }
  }

  const entries = proposal?.deck.entries.filter((_, index) => !omitted.has(index));
  const count = entries?.reduce((quantity, entry) => quantity + entry.quantity, 0) ?? 0;

  function useDraft() {
    if (!proposal || !entries) return;
    if (draftHasCards && !confirmReplace) { setConfirmReplace(true); return; }
    onUse({ ...proposal, deck: { ...proposal.deck, entries } });
    setProposal(undefined);
    setConfirmReplace(false);
  }

  return <section className="deck-builder" aria-label="Build a Commander deck">
    <h4>Build a Commander deck</h4>
    <div className="deck-builder-fields">
      <label>Commander<input value={commander} disabled={busy || disabled} maxLength={200}
        onChange={(event) => { setCommander(event.target.value); setProposal(undefined); }} placeholder="Veyran, Voice of Duality" /></label>
      <label>What should the deck do?<textarea rows={2} value={brief} disabled={busy || disabled} maxLength={2000}
        onChange={(event) => { setBrief(event.target.value); setProposal(undefined); }} placeholder="Game plan, power target, and cards or play patterns to avoid" /></label>
    </div>
    <button type="button" className="secondary-button" disabled={disabled || busy || !commander.trim() || !brief.trim()}
      onClick={() => void build()}>{busy ? "Building Commander deck…" : "Generate deck proposal"}</button>
    {busy && <p role="status">Codex is building and checking a complete list.</p>}
    {problem && <p role="alert">{problem}</p>}
    {proposal && <section className="deck-builder-proposal" aria-label="Proposed Commander deck">
      <header><h5>{proposal.deck.name}</h5><strong>{count} / 100 cards selected</strong></header>
      <p>{proposal.plan}</p>
      <p>{proposal.deck_tags.map((tag) => tag.replace(/^archetype:/, "")).join(" · ")}</p>
      <details>
        <summary>Review individual cards</summary>
        <ul>{proposal.deck.entries.map((entry, index) => <li key={entry.name}>
          <label><input type="checkbox" checked={!omitted.has(index)} disabled={entry.board === "commander"}
            onChange={(event) => {
              const checked = event.currentTarget.checked;
              setOmitted((prior) => {
                const next = new Set(prior);
                if (checked) next.delete(index);
                else next.add(index);
                return next;
              });
            }} /> {entry.quantity} × {entry.name}
            <small>{entry.board === "commander" ? "Commander" : entry.tags.map((tag) => tag.replace(/^role:/, "")).join(" · ")}</small>
          </label>
        </li>)}</ul>
      </details>
      {count !== 100 && <p role="status">The selected draft will need more cards before play.</p>}
      {confirmReplace && <p role="status">Replace the cards currently in this unsaved draft?</p>}
      <div className="deck-workspace-tools">
        <button type="button" disabled={disabled} onClick={useDraft}>{confirmReplace ? "Replace draft with selected cards" : "Use selected cards in draft"}</button>
        <button type="button" className="link-button" onClick={() => {
          setProposal(undefined); setConfirmReplace(false);
        }}>Discard proposal</button>
      </div>
    </section>}
  </section>;
}
