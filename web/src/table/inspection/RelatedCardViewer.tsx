import { useRef, useState } from "react";
import { InspectorCardBadges, CardConditions, effectiveCardKeywords, InspectionRules, printedKeywordBaseline } from "../../CardConditions";
import { CardArtworkThumbnail } from "../../CardSurface";
import { meridianCardBackImage } from "../../tabletop/cardBack";
import { ManaText } from "../../ManaText";
import { list, record } from "../../choices";
import type { ProjectedView } from "../../protocol";
import type { JsonValue } from "../../generated/protocol";
import { relatedCardDetails, type RelatedCard, type RelatedCardKind } from "./relatedCards";
import { faceKeywords } from "./ruleChanges";
import { visibleCardRules } from "./visibleCardRules";
import styles from "./relatedCardViewer.module.css";

const labels: Record<RelatedCardKind, string> = {
  host: "Host", equipment: "Equipped", aura: "Enchanted", attachment: "Attached", exile: "Linked exile",
};

export function RelatedCardViewer({ controlsFor, cards, selected, view, grouped, onExpand, showArt = true }: {
  controlsFor?: (card: JsonValue | undefined) => import("./InlineActivation").ActivationControls | undefined;
  cards: readonly RelatedCard[];
  selected: string;
  onExpand?:(card:JsonValue)=>void;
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

  const [choice, choose] = useState("");
  const primary = rows.find(row => row.id === choice) ?? rows.find(row => row.kind === "host") ?? rows[0];
  const gallery = grouped && showArt && primary;
  const definition = typeof primary?.row.cid === "string" ? view.definitions[primary.row.cid] : undefined;
  const enlarge = primary && onExpand && !primary.detail.faceDown ? () => onExpand(primary.card) : undefined;
  function jumpTo(id: string) {
    choose(id);
    const container = reader.current;
    const entry = entries.current.get(id);
    if (!container || !entry) return;
    container.scrollTop += entry.getBoundingClientRect().top - container.getBoundingClientRect().top
      - (strip.current?.offsetHeight ?? 0);
  }

  return <section ref={reader} className={styles.reader} tabIndex={0} aria-label={grouped ? "Related cards" : "Face-down card details"}
    data-testid="related-card-viewer">
    {grouped && <div ref={strip} className={styles.strip} data-gallery={gallery ? "" : undefined}
      role="group" aria-label="Jump to related cards">
      {gallery && <button type="button" disabled={!enlarge} aria-label={"View " + primary.detail.name}
        className={styles.primary} data-primary-ref={primary.id} onClick={enlarge}>
        {primary.detail.faceDown ? <img src={meridianCardBackImage()} alt="" />
          : <CardArtworkThumbnail value={primary.card} view={view} size="normal" />}
        {!primary.detail.faceDown && primary.detail.stats && <InspectorCardBadges
          keywords={faceKeywords(primary.row, definition, effectiveCardKeywords(primary.row, definition?.k))}
          counters={record(primary.row.ctr)} stats={primary.detail.stats} damage={primary.row.dmg} />}
      </button>}
      <div className={styles.choices}>
      {rows.map(({ card, id, detail, kind }) => <button key={id} type="button" className={styles.shortcut}
        aria-label={"Jump to " + (detail.knownName ?? detail.name)} aria-current={id === primary?.id || undefined}
        title={labels[kind] + " · " + (detail.knownName ?? detail.name)} onClick={() => jumpTo(id)}>
        {showArt ? <Thumbnail card={card} faceDown={detail.faceDown} view={view} />
          : <span className={styles.shortcutLabel}>{detail.knownName ?? detail.name}</span>}
      </button>)}
      </div>
    </div>}
    <ol>
      {rows.map(({ card, kind, row, id, detail }) => {
        const definition = typeof row.cid === "string" ? view.definitions[row.cid] : undefined;
        const face = record(list(definition?.faces)[Number(row.face ?? 0)]);
        const { printed, display } = visibleCardRules(row, definition);
        return <li key={id} ref={node => { if (node) entries.current.set(id, node); else entries.current.delete(id); }}
          className={styles.row} data-related-kind={kind} data-current={id === (choice || selected) || undefined}>
          {!grouped && showArt && <Thumbnail card={card} faceDown={detail.faceDown} view={view} />}
          <div className={styles.details}>
            {grouped && <span className={styles.relationship}>{labels[kind]}</span>}
            <div className={styles.heading}>
              <strong>{detail.name}</strong>
              {detail.mana && <ManaText text={detail.mana} />}

            </div>
            {detail.type && <small>{detail.type}</small>}
            {detail.faceDown && (detail.knownName
              ? <small>Known to you <strong>{detail.knownName}</strong></small>
              : <small>Identity hidden</small>)}
            <CardConditions view={view} stats={detail.stats} sick={row.summoning_sick === 1} damage={row.dmg} damageSources={row.damage_sources} tapped={Boolean(row.tap)} counters={record(row.ctr)}
              temporaryStats={record(row.temp_pt)} statDetails={display.stats} compact={true} />
            {!detail.faceDown && <InspectionRules activations={controlsFor?.(card)} view={view} display={display}
              keywords={faceKeywords(row, definition, effectiveCardKeywords(row, face.k ?? definition?.k))} baseline={printedKeywordBaseline(row, definition)}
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
