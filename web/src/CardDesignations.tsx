import { list, record } from "./choices";
import type { JsonValue } from "./generated/protocol";
import { ManaText } from "./ManaText";

function names(value: JsonValue | undefined) {
  return list(value).filter((entry): entry is string => typeof entry === "string" && !!entry.trim());
}

type Row = Record<string, JsonValue>;

export function heldDrawLabel(card: Row) {
  if (!card.fd || card.n !== "?" || (card.held_during !== "cast" && card.held_during !== "activate")) return "";
  const reason = card.held_during === "cast" ? "casting" : "activation";
  const slot = card.owner_visible_slot === true ? "Your draw" : "Draw";
  return slot + " held during " + reason + (card.reveal_deferred === true ? " · Reveal deferred" : "");
}

// Each immutable projection gets a separate index. Keep no prior row, card
// name or timestamp in the label, and never reorder the underlying zones.
const maskedRanks = new WeakMap<Row, Map<string, string>>();

function maskedStamp(card: Row) {
  if (!card.fd || typeof card.id !== "string") return;
  const kind = card.foretold === true ? "Foretold" : card.fd_entry_order !== undefined
    ? "Entered face down" : "Cast face down";
  const stamp = kind === "Foretold" ? card.foretell_order
    : kind === "Entered face down" ? card.fd_entry_order : card.fd_cast_order;
  if (typeof stamp !== "number" || !Number.isSafeInteger(stamp)) return;
  return { kind, stamp, key: JSON.stringify([kind, card.id, stamp]) };
}

function indexMaskedOrder(state: Row) {
  const ranks = new Map<string, string>();
  function index(rows: JsonValue[], zone: string) {
    const peers = rows.flatMap(value => {
      const row = maskedStamp(record(value));
      return row?.kind === zone ? [row] : [];
    }).sort((a, b) => a.stamp - b.stamp);
    if (peers.length < 2) return;
    peers.forEach((row, i) => {
      if (peers[i - 1]?.stamp === row.stamp || peers[i + 1]?.stamp === row.stamp) return;
      ranks.set(row.key, zone + " · " + (i + 1) + " of " + peers.length);
    });
  }
  const players = Object.values(record(state.players)).map(record);
  index(players.flatMap(player => list(player.bf)), "Entered face down");
  index(players.flatMap(player => list(player.ex)), "Foretold");
  index(list(state.stack), "Cast face down");
  maskedRanks.set(state, ranks);
  return ranks;
}

export function maskedOrder(card: Row, state?: Row) {
  const row = maskedStamp(card);
  if (!state || !row) return "";
  return (maskedRanks.get(state) ?? indexMaskedOrder(state)).get(row.key) ?? "";
}

// Use the projected instance alone. In particular, never look up a hidden
// card's printed foretell cost or resolve a pairing via historical objects.
export function cardDesignations(card: Row, state?: Row) {
  const held = heldDrawLabel(card);
  if (held) return [held];
  const facts: string[] = [];
  if (card.foretold === true && typeof card.foretell_cost === "string" && card.foretell_cost) {
    facts.push("Foretell " + card.foretell_cost);
  }
  if (card.fd) {
    const order = maskedOrder(card, state);
    if (order) facts.push(order);
    // Read only the face-down mask. Even an owner-visible printed identity
    // does not supply characteristics for the current face-down object.
    const methods = new Map([
      ["cloak", "Cloaked"], ["manifest", "Manifested"], ["effect", "Turned face down"],
      ["morph", "Morph"], ["megamorph", "Megamorph"], ["disguise", "Disguise"],
    ]);
    const method = typeof card.fd_method === "string" && methods.get(card.fd_method);
    if (method) {
      facts.push(method);
      const base = record(card.fd_base);
      if (typeof base.power === "number" && typeof base.toughness === "number")
        facts.push("Base " + base.power + "/" + base.toughness);
      facts.push(...names(base.abilities));
    }
    if (card.fd_attacked_last_turn === true) facts.push("Attacked last turn");
    return facts;
  }
  if (card.n === "?") return facts;
  if (state && card.cmd && typeof card.cmd_id === "string" && card.cmd_id) {
    // The same printed card can be a different player's commander. Never
    // join the legacy Oracle prefix or a display name to a physical card.
    const damage = Object.entries(record(state.players)).flatMap(([seat, raw]) =>
      list(record(raw).cmd_dmg).map(record).flatMap(row =>
        row.cid === card.cmd_id && typeof row.owner === "string" &&
          typeof row.amount === "number" && row.amount > 0 ? ["Seat " + seat + " · " + row.amount] : []));
    if (damage.length) facts.push("Commander damage dealt · " + damage.join(", "));
  }
  if (typeof card.saddle_payments_this_turn === "number" && Number.isSafeInteger(card.saddle_payments_this_turn)
      && card.saddle_payments_this_turn > 0) facts.push("Saddle payments this turn · " + card.saddle_payments_this_turn);
  const stickers = list(card.stickers);
  if (stickers.length) facts.push("Stickers · " + stickers.length);
  for (const marker of list(card.printed_markers).map(record)) {
    if (marker.kind === "ability") facts.push(...names(marker.abilities).map(text => "Sticker · " + text));
    if (marker.kind === "stats" && typeof marker.power === "number" && typeof marker.toughness === "number")
      facts.push("Sticker · " + marker.power + "/" + marker.toughness);
  }

  const doors = record(card.room_doors);
  const unlocked = names(doors.unlocked);
  const locked = names(doors.locked);
  if (unlocked.length) facts.push("Unlocked · " + unlocked.join(", "));
  if (locked.length) facts.push("Locked · " + locked.join(", "));
  if (typeof card.paired_with === "string" && card.paired_with) facts.push("Paired with " + card.paired_with);
  if (typeof card.chosen_name === "string" && card.chosen_name.trim()) facts.push("Named · " + card.chosen_name);
  if (!card.phased_out && (card.chosen_faction === "Khans" || card.chosen_faction === "Dragons")) {
    facts.push("Chosen faction · " + card.chosen_faction);
  }
  if (typeof card.chosen_number === "number" && Number.isInteger(card.chosen_number)
    && card.chosen_number >= 1 && card.chosen_number <= 10) facts.push("Chosen number " + card.chosen_number);
  if (typeof card.class_level === "number" && Number.isSafeInteger(card.class_level) && card.class_level > 0) {
    facts.push("Class level " + card.class_level);
  }
  if (card.solved === true) facts.push("Solved");
  if (typeof card.monstrous === "number" && Number.isSafeInteger(card.monstrous) && card.monstrous >= 0) {
    facts.push("Monstrous " + card.monstrous);
  }
  if (card.suspected === true) facts.push("Suspected");
  if (card.renowned === true) facts.push("Renowned");
  if (card.harnessed === true) facts.push("Harnessed");
  if (card.saddled === true) facts.push("Saddled");
  if (card.prepared === true) facts.push("Prepared");
  if (card.unearthed === true) facts.push("Unearthed");
  const goaders = names(card.goad);
  if (goaders.length) facts.push("Goaded by " + goaders.map(seat => "Seat " + seat).join(", "));
  if (typeof card.regen === "number" && Number.isSafeInteger(card.regen) && card.regen > 0) {
    facts.push(card.regen + (card.regen === 1 ? " regeneration shield" : " regeneration shields"));
  }
  return facts;
}

export function CardDesignations({ facts }: { facts: string[] }) {
  if (!facts.length) return null;
  return <ul className="card-designations" aria-label="Current designations">
    {facts.map((fact, index) => <li key={index}><ManaText text={fact} /></li>)}
  </ul>;
}

// A preview can outlive its underlying zone row. Never recover a physical
// card from a definition, the stack log or an old inspection snapshot.
function livePrint(card: Row, state: Row, merged: boolean) {
  if (typeof card.id !== "string" || typeof card.cid !== "string" || !card.cid
    || typeof card.n !== "string" || !card.n || card.n === "?" || card.phased_out) return;
  const matches = (value: JsonValue) => {
    const current = record(value);
    return current.id === card.id && current.cid === card.cid && current.n === card.n
      && !!current.fd === !!card.fd && !current.phased_out && current.face === card.face
      && current.fd_entry_order === card.fd_entry_order && current.fd_cast_order === card.fd_cast_order
      && current.foretell_order === card.foretell_order;
  };
  const zones = merged ? ["bf"] : ["bf", "gy", "ex", "cmd", "hand", "known_hand", "known_top"];
  for (const player of Object.values(record(state.players))) {
    for (const zone of zones) {
      const match = list(record(player)[zone]).find(matches);
      if (match) return record(match);
    }
  }
  if (!merged) return record(list(state.stack).find(matches));
}

function physicalSides(card: Row) {
  const sides = list(card.printed_sides).map(record);
  if (sides.length === 2 && sides.every(side => typeof side.name === "string" && side.name
    && typeof side.type_line === "string" && side.type_line)) {
    return sides.map((side, index) => {
      const stats = typeof side.power === "string" && typeof side.toughness === "string"
        ? side.power + "/" + side.toughness : "";
      return <details key={index}>
        <summary>{index ? "Back" : "Front"} · {String(side.name)}</summary>
        {typeof side.mana_cost === "string" && side.mana_cost && <ManaText text={side.mana_cost} />}
        <p>{String(side.type_line)}{stats && " · " + stats}
          {typeof side.loyalty === "string" && " · Loyalty " + side.loyalty}
          {typeof side.defense === "string" && " · Defense " + side.defense}</p>
        {typeof side.oracle_text === "string" && side.oracle_text && <p><ManaText text={side.oracle_text} /></p>}
      </details>;
    });
  }
  const indices = list(card.printed_side_indices);
  if (indices.length === 2 && indices[0] === 0 && indices[1] === 1) {
    return <p>Front and back · Printed text unavailable</p>;
  }
  return null;
}

export function PrintedSides({ card, state, hasFaceSwitcher }: {
  card: Row; state?: Row; hasFaceSwitcher: boolean;
}) {
  const merged = Array.isArray(card.component_printed_sides);
  if (!state || (!merged && (hasFaceSwitcher || card.tok || !(card.printed_sides || card.printed_side_indices)))) return null;
  const carrier = livePrint(card, state, merged);
  if (!carrier) return null;
  const rows = merged ? list(carrier.component_printed_sides).map(record) : [carrier];
  const sides = rows.map(physicalSides);
  if (!sides.some(Boolean)) return null;
  return <details className="inspector-printed-sides">
    <summary>{merged ? "Merged components · " + sides.length : "Printed sides"}</summary>
    {merged ? <ol>{sides.map((side, index) => <li key={index}>
      {side ?? "No printed sides supplied"}
    </li>)}</ol> : sides}
  </details>;
}
