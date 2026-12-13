import { useRef } from "react";
import { CardConditions, CurrentCardKeywords, effectiveCardKeywords, InspectionRules, printedKeywordBaseline } from "../../CardConditions";
import { CardArtworkThumbnail } from "../../CardSurface";
import { meridianCardBackImage } from "../../tabletop/cardBack";
import { ManaText } from "../../ManaText";
import { list, record } from "../../choices";
import type { ProjectedView } from "../../protocol";
import type { JsonValue } from "../../generated/protocol";
import { relatedCardDetails, type RelatedCard, type RelatedCardKind } from "./relatedCards";
import { visibleCardRules } from "./visibleCardRules";
import styles from "./relatedCardViewer.module.css";

const labels: Record<RelatedCardKind, string> = {
  host: "Host", equipment: "Equipped", aura: "Enchanted", attachment: "Attached", exile: "Linked exile",
};

export function RelatedCardViewer({ cards, selected, view, grouped, showArt = true }: {
  cards: readonly RelatedCard[];
  selected: string;
  view: ProjectedView;
  grouped: boolean;
  showArt?: boolean;
}) {
  const reader = useRef<HTMLElement>(null);
  const strip = useRef<HTMLDivElement>(null);
  const entries = useRef(new Map<string, HTMLLIElement>());
  const rows = cards.map(({ card, kind }) => {
    const row = record(card);
    return { card, kind, row, id: String(row.id ?? ""), detail: relatedCardDetails(card, view) };
  });

  function jumpTo(id: string) {
    const container = reader.current;
    const entry = entries.current.get(id);
    if (!container || !entry) return;
    container.scrollTop += entry.getBoundingClientRect().top - container.getBoundingClientRect().top
      - (strip.current?.offsetHeight ?? 0);
  }

  return <section ref={reader} className={styles.reader} tabIndex={0} aria-label={grouped ? "Related cards" : "Face-down card details"}
    data-testid="related-card-viewer">
    {grouped && <div ref={strip} className={styles.strip} role="group" aria-label="Jump to related cards">
      {rows.map(({ card, id, detail, kind }) => <button key={id} type="button" className={styles.shortcut}
        aria-label={"Jump to " + (detail.knownName ?? detail.name)} aria-current={id === selected || undefined}
        title={labels[kind] + " · " + (detail.knownName ?? detail.name)} onClick={() => jumpTo(id)}>
        {showArt ? <Thumbnail card={card} faceDown={detail.faceDown} view={view} />
          : <span className={styles.shortcutLabel}>{detail.knownName ?? detail.name}</span>}
      </button>)}
    </div>}
    <ol>
      {rows.map(({ card, kind, row, id, detail }) => {
        const definition = typeof row.cid === "string" ? view.definitions[row.cid] : undefined;
        const face = record(list(definition?.faces)[Number(row.face ?? 0)]);
        const { printed, display } = visibleCardRules(row, definition);
        return <li key={id} ref={node => { if (node) entries.current.set(id, node); else entries.current.delete(id); }}
          className={styles.row} data-related-kind={kind} data-current={id === selected || undefined}>
          {!grouped && showArt && <Thumbnail card={card} faceDown={detail.faceDown} view={view} />}
          <div className={styles.details}>
            {grouped && <span className={styles.relationship}>{labels[kind]}</span>}
            <div className={styles.heading}>
              <strong>{detail.name}</strong>
              {detail.mana && <ManaText text={detail.mana} />}
              {detail.stats && <span>{detail.stats}</span>}
            </div>
            {detail.type && <small>{detail.type}</small>}
            {detail.faceDown && (detail.knownName
              ? <small>Known to you <strong>{detail.knownName}</strong></small>
              : <small>Identity hidden</small>)}
            <CurrentCardKeywords value={effectiveCardKeywords(row, face.k ?? definition?.k)} printed={printedKeywordBaseline(row, definition)} />
            <CardConditions stats="" sick={row.summoning_sick === 1} damage={row.dmg} tapped={Boolean(row.tap)} counters={record(row.ctr)}
              temporaryStats={record(row.temp_pt)} statDetails={display.stats} compact={true} />
            {!detail.faceDown && (detail.oracle || display.text_mode) && <InspectionRules display={display}
              oracle={detail.oracle || printed} printed={printed} loyalty={/\bPlaneswalker\b/.test(detail.type)} />}
          </div>
        </li>;
      })}
    </ol>
  </section>;
}


function Thumbnail({ card, faceDown, view }: { card: JsonValue; faceDown: boolean; view: ProjectedView }) {
  return <div className={styles.thumbnail} aria-hidden="true">
    {faceDown ? <img src={meridianCardBackImage()} alt="" />
      : <CardArtworkThumbnail value={card} view={view} size="small" />}
  </div>;
}
