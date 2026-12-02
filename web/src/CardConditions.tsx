import type { JsonValue } from "./generated/protocol";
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

type BattlefieldAbilityBadge = { keyword: string; glyph: string; label: string };

function abilityGlyph(keyword: string): string | undefined {
  const qualified = /^(hexproof|protection) from (white|blue|black|red|green)$/.exec(keyword);
  if (qualified) return `${qualified[1]}-${qualified[2]}`;
  if (keyword.startsWith("hexproof from ")) return "hexproof";
  if (keyword.startsWith("protection from ")) return "protection";
  const stem = keyword.replace(/^(annihilator|toxic) [0-9]+$/, "$1");
  const counter = Object.hasOwn(keywordCounters, stem) ? keywordCounters[stem] : undefined;
  const slug = stem.replaceAll(" ", "-");
  return counter?.glyph ?? (battlefieldKeywordGlyphs.has(slug) ? slug : undefined);
}

export function battlefieldAbilities(value: JsonValue | undefined): BattlefieldAbilityBadge[] {
  if (!Array.isArray(value)) return [];
  const keywords = new Set(value.filter((entry): entry is string => typeof entry === "string")
    .map((entry) => entry.trim().toLowerCase()));
  return [...keywords].sort().flatMap((keyword) => {
    const glyph = abilityGlyph(keyword);
    const label = keyword.charAt(0).toUpperCase() + keyword.slice(1);
    return glyph ? [{ keyword, glyph, label }] : [];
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

export function CardConditions({ stats, damage, tapped, counters, temporaryStats, compact }: {
  stats: string;
  damage: JsonValue | undefined;
  tapped: boolean;
  counters: Record<string, JsonValue>;
  temporaryStats: Record<string, JsonValue>;
  compact: boolean;
}) {
  const markedDamage = typeof damage === "number" && Number.isInteger(damage) && damage > 0 ? damage : 0;
  const temporary = [signedChange(temporaryStats.p, "power"), signedChange(temporaryStats.q, "toughness")]
    .filter(Boolean).join(", ");
  const activeCounters = Object.entries(counters)
    .filter((counter): counter is [string, number] => typeof counter[1] === "number" && Number.isInteger(counter[1]) && counter[1] > 0);
  if (!stats && !markedDamage && !tapped && !activeCounters.length && !temporary) return null;

  return <section className="card-inspector-conditions" data-compact={compact || undefined} aria-label="Card condition">
    {(stats || markedDamage > 0 || tapped) && <div className="card-inspector-condition-summary">
      {stats && <strong>Current {stats}</strong>}
      {markedDamage > 0 && <span className="card-inspector-marked-damage" title="Marked damage is normally removed during cleanup.">
        {markedDamage} damage marked
      </span>}
      {tapped && <span>Tapped</span>}
    </div>}
    {temporary && <span className="card-inspector-temporary-stats">Temporary {temporary}</span>}
    {activeCounters.length > 0 && <>
      <strong className="card-inspector-counter-heading">Counters</strong>
      <ul className="card-inspector-counters" aria-label="Counters">
        {activeCounters.map(([name, count]) => {
          const info = counterInfo(name);
          return <li className="card-inspector-counter" key={name} data-counter-name={name}>
            <span className="card-inspector-counter-count">{count} ×</span>
            <span className="card-inspector-counter-content">
              <span className="card-inspector-counter-name">
                {info?.glyph && <i className={`ms ms-ability-${info.glyph}`} aria-hidden="true" />}
                <strong>{name}</strong>
              </span>
              {info?.detail && !compact && <span className="card-inspector-counter-detail">{info.detail}</span>}
            </span>
          </li>;
        })}
      </ul>
    </>}
  </section>;
}
