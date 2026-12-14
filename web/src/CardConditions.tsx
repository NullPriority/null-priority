import { enamel } from "./tabletop/keywordColor";
import {useState} from "react";
import type { JsonValue } from "./generated/protocol";
import { statGroups, type InspectionView } from "./table/inspection/ruleChanges";
import { ChangeText, RuleChanges } from "./table/inspection/MergedRules";
import { DefenseIcon, LoyaltyIcon, ManaText, OracleText } from "./ManaText";
import { projectedKeywords } from "./tablePresentation";
import { list, record } from "./choices";
import "./card-conditions.css";

type CounterInfo = { detail: string; glyph?: string };

// Use the ordinary keyword-counter names in quorune/keyword_counters.py.
// Mana Font has no ordinary Shadow glyph, so that row uses its text label.
const keywordCounters: Record<string, CounterInfo> = {
  flying: { glyph: "flying", detail: "Can be blocked only by creatures with flying or reach." },
  "first strike": { glyph: "first-strike", detail: "Deals combat damage in the first-strike damage step." },
  "double strike": { glyph: "double-strike", detail: "Can deal combat damage in both combat damage steps." },
  deathtouch: { glyph: "deathtouch", detail: "Any damage this deals to a creature counts as lethal." },
  decayed: { glyph: "decayed", detail: "Can't block. Sacrifice it at end of combat if it attacked." },
  exalted: { glyph: "exalted", detail: "When a creature you control attacks alone, it gets +1/+1 until end of turn." },
  haste: { glyph: "haste", detail: "Can attack and use its own tap or untap abilities as soon as you control it." },
  hexproof: { glyph: "hexproof", detail: "Opponents can't target this with their spells or abilities." },
  indestructible: { glyph: "indestructible", detail: "Cannot be destroyed, including by lethal damage." },
  lifelink: { glyph: "lifelink", detail: "Its controller gains life equal to the damage this deals." },
  menace: { glyph: "menace", detail: "Requires at least two creatures to block it." },
  reach: { glyph: "reach", detail: "Can block creatures with flying." },
  shadow: { detail: "Can block and be blocked only by creatures with shadow." },
  trample: { glyph: "trample", detail: "After assigning lethal damage to blockers, may assign excess to the defender." },
  vigilance: { glyph: "vigilance", detail: "Attacking doesn't cause it to tap." },
};

// The projected keyword list can also include ability words and keyword actions.
// Only map keywords with a dedicated glyph and a use on the battlefield.
const battlefieldKeywordGlyphs = new Set([
  "annihilator", "battle-cry", "changeling", "defender", "evolve", "fear",
  "forestwalk", "infect", "intimidate", "islandwalk", "mentor", "mountainwalk",
  "plainswalk", "protection", "prowess", "shroud", "skulk", "swampwalk", "toxic",
  "training", "undying", "ward",
]);

export type BattlefieldAbilityBadge = { keyword: string; glyph?: string; label: string };

function abilityGlyph(keyword: string): string | undefined {
  const qualified = /^(hexproof|protection) from (white|blue|black|red|green)$/.exec(keyword);
  if (qualified) return `${qualified[1]}-${qualified[2]}`;
  if (keyword.startsWith("hexproof from ")) return "hexproof";
  if (keyword.startsWith("protection from ")) return "protection";
  const stem = keyword.replace(/^(annihilator|toxic) [0-9]+$/, "$1").replace(/^ward(?:\s|—).+$/, "ward");
  const counter = Object.hasOwn(keywordCounters, stem) ? keywordCounters[stem] : undefined;
  const slug = stem.replaceAll(" ", "-");
  return counter?.glyph ?? (battlefieldKeywordGlyphs.has(slug) ? slug : undefined);
}

export function battlefieldAbilities(value: JsonValue | undefined, includeTextBadges = false): BattlefieldAbilityBadge[] {
  if (!Array.isArray(value)) return [];
  const keywords = new Set(value.filter((entry): entry is string => typeof entry === "string")
    .map((entry) => entry.trim().toLowerCase()));
  return [...keywords].sort().flatMap((keyword) => {
    const glyph = abilityGlyph(keyword);
    const label = keyword.charAt(0).toUpperCase() + keyword.slice(1);
    return glyph || (includeTextBadges && Object.hasOwn(keywordCounters, keyword)) ? [{ keyword, glyph, label }] : [];
  });
}

export function BattlefieldAbilityBadges({ abilities, id }: { abilities: BattlefieldAbilityBadge[]; id: string }) {
  if (!abilities.length) return null;
  const labels = abilities.map(({ label }) => label);
  const maxBadges = abilities.length > 4 ? 3 : 4;
  return <>
    <span className="battlefield-ability-badges" aria-hidden="true">
      {abilities.slice(0, maxBadges).map(({ keyword, glyph, label }) => <span key={keyword} title={label}
        className="battlefield-ability-badge" data-ability={keyword}>
        <i className={`ms ms-ability-${glyph}`} />
      </span>)}
      {abilities.length > maxBadges && <span className="battlefield-ability-badge"
        title={labels.slice(maxBadges).join(", ")}>+{abilities.length - maxBadges}</span>}
    </span>
    <span hidden id={id}>{labels.join(", ")}</span>
  </>;
}

function keywordLabels(keywords: readonly string[]) {
  return keywords.map(keyword => keyword.charAt(0).toUpperCase() + keyword.slice(1)).join(" · ");
}

function PickerKeywords({ value }: { value: JsonValue }) {
  return <p className="token-current-abilities" aria-label="Current abilities">
    <ManaText text={keywordLabels(projectedKeywords(value))} />
  </p>;
}

export function printedKeywordBaseline(card: Record<string, JsonValue>, definition: Record<string, JsonValue> | undefined) {
  // Card-wide keywords on a multi-face definition do not certify either face.
  if (card.fd || card.tok || !definition || card.n !== definition.n || list(definition.faces).length) return undefined;
  return definition.k ?? [];
}

export function effectiveCardKeywords(card: Record<string, JsonValue>, printed?: JsonValue): JsonValue | undefined {
  return record(card.display_v1).keywords ?? card.k ?? (card.fd ? undefined : printed);
}

// In a compact picker omit only whole, unqualified lines that are already
// visible in the keyword summary. Never abbreviate changed text, costs,
// reminders or keyword parameters. Keep the full Oracle text one tap away.
function PickerRules({oracle,keywords}:{oracle:string;keywords:JsonValue}){
  const [complete,setComplete]=useState(false);
  const labels=new Set(projectedKeywords(keywords).map(label=>label.toLowerCase()));
  const paragraphs=oracle.split(/\r?\n| \/ /).map(line=>line.trim());
  const kept=paragraphs.filter(line=>!line.split(/,\s*/).every(part=>
    /^[a-z ]+$/i.test(part)&&labels.has(part.toLowerCase())));
  if(kept.length===paragraphs.length) return <OracleText text={oracle} loyalty={false}/>;
  return <>
    {(complete||kept.length>0)&&<OracleText text={complete?oracle:kept.join("\n")} loyalty={false}/>}
    <button type="button" className="link-button np-full-rules" aria-expanded={complete}
      onClick={()=>setComplete(!complete)}>{complete?"Condense keywords":"Full Oracle text"}</button>
  </>;
}

export function InspectionRules({ picker, ...props }: Parameters<typeof RuleChanges>[0] & { picker?: boolean }) {
  const { display, keywords, loyalty, oracle } = props;
  if (picker && !loyalty && !display.text_mode && !display.changes && Array.isArray(keywords) && keywords.length) {
    return <><PickerKeywords value={keywords} /><PickerRules oracle={oracle} keywords={keywords} /></>;
  }
  return <RuleChanges {...props} />;
}

export function projectedCounters(counters: Record<string, JsonValue>) {
  return Object.entries(counters).filter((counter): counter is [string, number] =>
    typeof counter[1] === "number" && Number.isInteger(counter[1]) && counter[1] > 0);
}

export function InspectorCardBadges({ keywords, counters, stats, damage }: {
  damage?: JsonValue;
  keywords: JsonValue | undefined; counters: Record<string, JsonValue>; stats: string;
}) {
  const badges = battlefieldAbilities(keywords, true);
  const markedDamage = typeof damage === "number" && damage > 0 ? damage : 0;
  const loyalty = typeof counters.loyalty === "number" ? counters.loyalty : undefined;
  const defense = typeof counters.defense === "number" ? counters.defense : undefined;
  const activeCounters = projectedCounters(counters).filter(([name]) => name !== "loyalty" && name !== "defense");
  const columnBreak = Math.max(3, Math.ceil(Math.min(12,badges.length) / 2));
  return <div className="inspector-card-badges" aria-hidden="true">
    {[badges.slice(0, columnBreak), badges.slice(columnBreak)].map((side, index) => side.length > 0 &&
      <div key={index} className={index === 0 ? "inspector-keywords-left" : "inspector-keywords-right"}>
        {side.slice(0, side.length > 6 ? 5 : 6).map(({ keyword, glyph, label }) => <span key={keyword} data-ability={keyword} title={label} style={{color:enamel(glyph || keyword)}}>
          {glyph ? <i className={`ms ms-ability-${glyph}`} /> : label}
        </span>)}
        {side.length > 6 && <span title={side.slice(5).map(({ label }) => label).join(", ")}>+{side.length - 5}</span>}
      </div>)}
    {(markedDamage > 0 || activeCounters.length > 0) && <div className="inspector-print-counters">
      {markedDamage > 0 && <b className="inspector-print-damage">{markedDamage} damage</b>}
      {activeCounters.slice(0, 3).map(([name, count]) => <b key={name} data-printed-counter={name}>{count} × {name}</b>)}
      {activeCounters.length > 3 && <b>+{activeCounters.length - 3}</b>}
    </div>}
    {defense !== undefined && <div className="inspector-print-defense" data-current-defense={defense}>
      <DefenseIcon value={defense} />
    </div>}
    {loyalty !== undefined && <div className="inspector-print-loyalty" data-current-loyalty={loyalty}>
      <LoyaltyIcon current value={loyalty} />
    </div>}
    {stats && <strong className="inspector-print-stats" data-beside-loyalty={loyalty !== undefined || undefined}>{stats}</strong>}
  </div>;
}

const standardCounterDetails: Record<string, string> = {
  lore: "On a Saga, adding lore triggers the chapter abilities it reaches.",
  loyalty: "On a planeswalker, tracks loyalty. At zero loyalty it goes to its owner's graveyard.",
  defense: "On a battle, tracks defense. Damage to it removes that many defense counters.",
  shield: "Damage removes one shield counter and is prevented if possible. A destroy effect removes one instead.",
  stun: "If this would untap, remove a stun counter instead.",
  finality: "If this would go to a graveyard from the battlefield, exile it instead.",
};

function counterInfo(name: string): CounterInfo | undefined {
  if (Object.hasOwn(keywordCounters, name)) return keywordCounters[name];
  if (Object.hasOwn(standardCounterDetails, name)) return { detail: standardCounterDetails[name] };
  const stats = /^([+-]\d+)\/([+-]\d+)$/.exec(name);
  if (!stats) return;
  const power = Number(stats[1]);
  const toughness = Number(stats[2]);
  const changes = (power === toughness ? [statAdjustment(power, "power and toughness")] :
    [statAdjustment(power, "power"), statAdjustment(toughness, "toughness")]).filter(Boolean);
  if (changes.length) return { detail: `Each counter ${changes.join(" and ")}.` };
}

function statAdjustment(value: number, stat: string): string | undefined {
  if (value === 0) return;
  return `${value < 0 ? "decreases" : "increases"} ${stat} by ${Math.abs(value)}`;
}

function signedChange(value: JsonValue | undefined, stat: string): string | undefined {
  if (typeof value !== "number" || !Number.isInteger(value) || value === 0) return;
  return `${value < 0 ? "−" : "+"}${Math.abs(value)} ${stat}`;
}

function statReason(value: JsonValue) {
  const row = record(value);
  const change = [signedChange(row.p, "power"), signedChange(row.q, "toughness")].filter(Boolean).join(", ");
  const set = [typeof row.p === "number" ? `power to ${row.p}` : "", typeof row.q === "number" ? `toughness to ${row.q}` : ""]
    .filter(Boolean).join(" and ");
  const description = row.operation === "counters" ? `Counters: ${change}`
    : row.operation === "set_power" || row.operation === "set_toughness" || row.operation === "set_power_toughness"
      ? `Set ${set}`
      : row.operation === "switch_power_toughness" ? "Switched power and toughness"
        : row.operation === "set_power_toughness_to_mana_value" ? "Set power and toughness to mana value"
          : row.operation === "copy_values" ? "Copied characteristics" : change || "Power and toughness effect";
  const duration = row.duration === "until_end_of_turn" ? "until end of turn"
    : row.duration === "until_unattached" ? "while attached" : undefined;
  return [description, row.source && `from ${row.source}`, duration].filter(Boolean).join(" ");
}

export function CardConditions({ view, stats, damage, damageSources, tapped, sick, counters, temporaryStats, statDetails, compact }: {
  view: InspectionView;
  sick?: boolean;
  stats: string;
  damage: JsonValue | undefined;
  damageSources?: JsonValue;
  tapped: boolean;
  counters: Record<string, JsonValue>;
  temporaryStats: Record<string, JsonValue>;
  statDetails?: JsonValue;
  compact: boolean;
}) {
  const markedDamage = typeof damage === "number" && Number.isInteger(damage) && damage > 0 ? damage : 0;
  const temporary = [signedChange(temporaryStats.p, "power"), signedChange(temporaryStats.q, "toughness")]
    .filter(Boolean).join(", ");
  const activeCounters = projectedCounters(counters);
  const statData = record(statDetails);
  const base = list(statData.base);
  const printed = base.length === 2 && base.every(value => typeof value === "string" || typeof value === "number")
    ? "Printed " + base.join("/") : undefined;
  const groups = statGroups(list(statData.reasons));
  const additive = printed && groups.length > 0 && base.every(n => /^-?\d+$/.test(String(n))) &&
    groups.every(group => group.amount) && ["p", "q"].map((key, index) =>
      groups.reduce((total, {reason, count}) => total + Number(reason[key]) * count, Number(base[index]))
    ).join("/") === stats;
  const reasons = additive ? groups : groups.filter(({ reason }) =>
    reason.operation !== "counters" || !reason.counter || !counters[String(reason.counter)]);
  if (!stats && !markedDamage && !tapped && !sick && !activeCounters.length && !temporary && !statDetails) return null;

  const separateCounters = additive ? activeCounters.filter(([name]) =>
    !groups.some(({reason}) => reason.operation === "counters" && reason.counter === name)) : activeCounters;
  const modifiers = statDetails ? <span className="card-inspector-stat-details" aria-label="Power and toughness changes">
      {reasons.length > 0 ? <span className="stat-deltas">{reasons.map(({reason, amount, count}, index) => {
        const label = (count > 1 ? count + " × " : "") + statReason(reason);
        return <ChangeText key={index} view={view} reason={reason} label={label} stat>
          {count > 1 && <small>{count} × </small>}{amount || (reason.operation === "set_power_toughness" ? "Base " + reason.p + "/" + reason.q : statReason({...reason,source:null,duration:null}))}
        </ChangeText>;
      })}</span>
        : !groups.length && <small>The effect source is unavailable.</small>}
    </span> : temporary && <span className="card-inspector-temporary-stats">Temporary {temporary}</span>;
  return <section className="card-inspector-conditions" data-compact={compact || undefined} aria-label="Card condition">
    {(stats || markedDamage > 0 || tapped || sick) && <div className="card-inspector-condition-summary">
      {additive && <><span className="stat-base">{base.join("/")}</span>{modifiers}<span>=</span></>}
      {stats && <strong title={printed} data-current-stats={stats}><span className="stat-accessible">Current </span>{stats}</strong>}
      {stats && !additive && modifiers}
      {markedDamage > 0 && <span className="card-inspector-marked-damage">
        {list(damageSources).length ? list(damageSources).map((hit, i) => {
          const reason = record(hit);
          return <ChangeText key={i} reason={reason} view={view} label={String(reason.amount) + " damage from Seat " + reason.seat}>
            −{String(reason.amount)} {reason.combat ? "combat" : "damage"} · {String(reason.seat)}
          </ChangeText>;
        }) : <span title="Marked damage is normally removed during cleanup.">{markedDamage} damage marked</span>}
      </span>}
      {tapped && <span>Tapped</span>}
      {sick && <span data-condition="summoning-sickness" title="Normally can’t attack or use abilities with a tap or untap symbol in the cost until its controller’s next turn. Summoning sickness itself doesn’t prevent blocking.">
        Summoning sickness
      </span>}
    </div>}
    {!stats && modifiers}
    {separateCounters.length > 0 && <>
      <strong className="card-inspector-counter-heading">Counters</strong>
      <ul className="card-inspector-counters" aria-label="Counters">
        {separateCounters.map(([name, count]) => {
          const info = counterInfo(name);
          const sources = groups.filter(({reason}) => reason.operation === "counters" && reason.counter === name);
          if (sources.length && sources.reduce((sum, item) => sum + item.count, 0) === count)
            return <li key={name} data-counter-name={name} className="stat-deltas">
              {sources.map(({reason, amount, count}, i) => <ChangeText key={i} view={view} stat reason={reason}
                label={count + " × " + statReason(reason)}>{count > 1 && <small>{count} × </small>}{amount}</ChangeText>)}
            </li>;
          return <li className="card-inspector-counter" key={name} data-counter-name={name}>
            {name === "loyalty" ? <LoyaltyIcon value={count} current />
              : name === "defense" ? <DefenseIcon value={count} /> : <>
            <span className="card-inspector-counter-count">{count} ×</span>
            <span className="card-inspector-counter-content">
              <span className="card-inspector-counter-name">
                {info?.glyph && <i className={`ms ms-ability-${info.glyph}`} aria-hidden="true" />}
                <strong>{name}</strong>
              </span>
              {info?.detail && !compact && <span className="card-inspector-counter-detail">{info.detail}</span>}
            </span>
            </>}
          </li>;
        })}
      </ul>
    </>}
  </section>;
}
