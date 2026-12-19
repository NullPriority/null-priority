"""Physical sticker inventory, public access and placement transactions."""
from dataclasses import dataclass, replace
from enum import Enum
import random
from collections import Counter
from collections.abc import Mapping

from ..errors import GameRuleError
from .name_sticker_sheets import NAME_STICKER_SHEETS

ACCESS = "name_sticker_access"
PLACEMENTS = "name_sticker_placements"
CAPABILITY = "characteristic.name_sticker.constructed"


def _insert_key(sheet, ordinal):
    if type(ordinal) is not int or ordinal not in (1, 2, 3):
        raise ValueError("Invalid revealed insert ordinal")
    return sheet if ordinal == 1 else f"{sheet}~{ordinal}"


def _insert_identity(key):
    sheet, sep, suffix = key.partition("~")
    if sep and suffix not in ("2", "3"):
        raise ValueError("Noncanonical insert ID")
    return sheet, int(suffix) if sep else 1


@dataclass(frozen=True, slots=True)
class NameSticker:
    sheet: str
    slot: int
    insert: int = 1
    tickets = 0

    def __post_init__(self):
        _insert_key(self.sheet, self.insert)
        if (type(self.sheet) is not str or self.sheet not in NAME_STICKER_SHEETS
                or type(self.slot) is not int or not 0 <= self.slot < 3):
            raise ValueError("Name sticker does not identify a represented slot")

    @property
    def key(self):
        return f"{_insert_key(self.sheet, self.insert)}:{self.slot}"

    @property
    def text(self):
        return NAME_STICKER_SHEETS[self.sheet][1][self.slot]

    def letter_count(self, letters: str) -> int:
        """Count occurrences, even when the requested set repeats a letter."""
        if type(letters) is not str or not letters.isalpha():
            raise ValueError("A sticker letter query requires letters")
        wanted = set(letters.upper())
        return sum(character.upper() in wanted for character in self.text)

    @property
    def red_mana(self):
        return sum(self.letter_count(vowel) > 0 for vowel in "AEIOUY")

    @classmethod
    def parse(cls, key):
        if type(key) is not str:
            raise ValueError("Name sticker choice requires a slot ID")
        sheet, sep, slot = key.partition(":")
        if not sep or slot not in ("0", "1", "2"):
            raise ValueError("Name sticker choice requires a sheet and slot")
        sheet, insert = _insert_identity(sheet)
        return cls(sheet, int(slot), insert)


class MarkerKind(str, Enum):
    ART = "art"
    ABILITY = "ability"
    STATS = "stats"


# Printed slot numbers within a kind. Only include keyword grants that can
# already be evaluated. Never take a price or an effect from a saved choice.
# Source: the Unfinity sheets in source-name-sticker-cards.json.
# Pin all printed abilities, including slots this engine cannot execute.
# Never infer playability from a catalog match. Only the reviewed simple
# grants below can be turned into layer-six operations.
_GRANTS = frozenset(("Vigilance, reach", "Flying", "Haste", "Hexproof", "Indestructible"))
_ABILITIES = {
    "481c3bfe-2293-447d-aa03-3ea6ed9321aa": (
        (2, "Afflict 2 (Whenever this creature becomes blocked, defending player loses 2 life.)"),
        (3, "Flying"),
    ),
    "43f5ce56-6ad1-4a42-b1d7-26f1c7933693": (
        (2, "Whenever this creature attacks, scry 1."),
        (3, "Whenever this permanent leaves the battlefield, you may destroy target artifact or enchantment."),
    ),
    "6614c21f-080e-441c-9ebb-c7369c1f52e1": (
        (2, "Haste"),
        (5, "You may cast this card from your graveyard by paying 2 life in addition to paying its other costs."),
    ),
    "658252ed-7f52-4a31-834b-c39cee1d5e00": (
        (2, "Whenever you cast a spell, this creature gets +X/+X until end of turn, where X is the amount of generic mana in that spell's mana cost."),
        (3, "Hexproof"),
    ),
    "366e0a62-ff95-48d1-bc63-7995a393bc34": (
        (2, "Whenever this creature attacks, you gain 2 life."),
        (3, "Vigilance, reach"),
    ),
    "dde09abb-e3d3-4c76-b7e8-812949dd67f3": (
        (2, "Whenever this creature attacks, you get {TK}."),
        (3, "Undying (When this creature dies, if it had no +1/+1 counters on it, return it to the battlefield under its owner's control with a +1/+1 counter on it.)"),
    ),
    "065cdf8d-6874-4ab6-a08e-79bd88b245bd": (
        (2, "{T}: Draw a card, then discard a card."),
        (4, "Whenever this creature attacks, you gain 3 life and draw a card."),
    ),
    "6ad4d181-21ce-47f3-9c00-2aa8c307e7fe": (
        (2, "When this permanent dies, return target noncreature, nonland card from your graveyard to your hand."),
        (4, "Whenever this creature deals combat damage to a player, that player mills twice that many cards."),
    ),
    "eb1c4f0a-b993-4aa1-8b13-1695b5f63653": (
        (2, "{T}: Add {2}. Spend this mana only to cast creature spells."),
        (4, "At the beginning of combat on your turn, target noncreature artifact you control becomes a 4/4 artifact creature with flying until end of turn."),
    ),
    "4413cb03-d6e9-4e6c-b5fe-9240ca0ebd13": (
        (2, "Whenever this creature attacks, bolster 1. (Choose a creature with the least toughness among creatures you control and put a +1/+1 counter on it.)"),
        (4, "Indestructible"),
    ),
}
# (tickets, power, toughness) pairs in printed order.
_STATS = {
    "481c3bfe-2293-447d-aa03-3ea6ed9321aa": ((2, 1, 4), (5, 8, 6)),
    "43f5ce56-6ad1-4a42-b1d7-26f1c7933693": ((3, 4, 5), (4, 8, 4)),
    "6614c21f-080e-441c-9ebb-c7369c1f52e1": ((2, 1, 4), (3, 5, 3)),
    "658252ed-7f52-4a31-834b-c39cee1d5e00": ((2, 4, 2), (4, 6, 6)),
    "366e0a62-ff95-48d1-bc63-7995a393bc34": ((2, 2, 4), (5, 7, 7)),
    "dde09abb-e3d3-4c76-b7e8-812949dd67f3": ((2, 4, 2), (5, 6, 9)),
    "065cdf8d-6874-4ab6-a08e-79bd88b245bd": ((2, 1, 5), (3, 4, 4)),
    "6ad4d181-21ce-47f3-9c00-2aa8c307e7fe": ((2, 2, 3), (3, 7, 2)),
    "eb1c4f0a-b993-4aa1-8b13-1695b5f63653": ((2, 2, 4), (5, 8, 6)),
    "4413cb03-d6e9-4e6c-b5fe-9240ca0ebd13": ((2, 3, 2), (3, 5, 4)),
}


@dataclass(frozen=True, slots=True)
class Marker:
    sheet: str
    kind: MarkerKind
    slot: int
    insert: int = 1

    def __post_init__(self):
        _insert_key(self.sheet, self.insert)
        if (type(self.sheet) is not str or self.sheet not in NAME_STICKER_SHEETS
                or type(self.kind) is not MarkerKind or type(self.slot) is not int
                or self.slot not in _slots(self.sheet, self.kind)):
            raise ValueError("Unrepresented marker slot")

    @property
    def key(self):
        return f"{_insert_key(self.sheet, self.insert)}:{self.kind.value}:{self.slot}"

    @property
    def tickets(self):
        if self.kind is MarkerKind.STATS:
            return _STATS[self.sheet][self.slot][0]
        if self.kind is MarkerKind.ABILITY:
            return _ABILITIES[self.sheet][self.slot][0]
        return 0

    @property
    def stats(self):
        return _STATS[self.sheet][self.slot][1:] if self.kind is MarkerKind.STATS else None

    @property
    def keyword(self):
        return _ABILITIES[self.sheet][self.slot][1] if self.kind is MarkerKind.ABILITY else None

    @classmethod
    def parse(cls, key):
        if type(key) is not str:
            raise ValueError("Expected a marker ID")
        sheet, kind, slot = key.split(":")
        if slot not in ("0", "1"):
            raise ValueError("Unknown marker ordinal")
        sheet, insert = _insert_identity(sheet)
        return cls(sheet, MarkerKind(kind), int(slot), insert)


def _slots(sheet, kind):
    if kind is MarkerKind.STATS:
        return range(len(_STATS.get(sheet, ())))
    if kind is MarkerKind.ABILITY:
        return range(len(_ABILITIES.get(sheet, ())))
    # Only the first art position is represented.
    return (0,)


@dataclass(frozen=True, slots=True)
class MarkerPlacement:
    sticker: Marker
    timestamp: int

    def __post_init__(self):
        if type(self.sticker) is not Marker or type(self.timestamp) is not int or self.timestamp <= 0:
            raise ValueError("Expected a marker and its timestamp")

    def to_dict(self):
        return {"sticker": self.sticker.key, "timestamp": self.timestamp}


@dataclass(frozen=True, slots=True)
class NameStickerPlacement:
    sticker: NameSticker
    position: int
    timestamp: int

    def __post_init__(self):
        if (not isinstance(self.sticker, NameSticker) or type(self.position) is not int or self.position < 0
                or type(self.timestamp) is not int or self.timestamp <= 0):
            raise ValueError("Name sticker placement requires its original slot, position and timestamp")

    @classmethod
    def from_dict(cls, row):
        if not isinstance(row, Mapping) or set(row) != {"sticker", "position", "timestamp"}:
            raise ValueError("Name sticker placement has a closed value")
        return cls(NameSticker.parse(row["sticker"]), row["position"], row["timestamp"])

    def to_dict(self):
        return {"sticker": self.sticker.key, "position": self.position, "timestamp": self.timestamp}


def _check_printed_slots(card):
    """Only the cost prefix denotes payment. A grant may itself contain {TK}."""
    abilities = _ABILITIES.get(card.oracle_id, ())
    stats = _STATS.get(card.oracle_id, ())
    if not abilities and not stats:
        return  # A name-only insert has no represented ticketed slots.
    text = getattr(card, "oracle_text", None)
    if type(text) is not str or len(abilities) != 2 or len(stats) != 2:
        raise GameRuleError("Incomplete printed sticker sheet")
    expected = (*abilities, *((price, f"{power}/{toughness}") for price, power, toughness in stats))
    if text.splitlines() != ["{TK}" * price + " — " + body for price, body in expected]:
        raise GameRuleError("Printed sticker slot or ticket price changed")


def reject_game_insert(record):
    """Check the resolved physical record even for aliases and Limited decks."""
    type_line = " ".join(str(getattr(record, "type_line", None) or "").casefold().split())
    if (type_line == "stickers"
            or NAME_STICKER_SHEETS.get(getattr(record, "oracle_id", None)) is not None):
        raise GameRuleError("Sticker sheets register separately from the starting cards")


def registration(card_db, deck, *, seed, seat):
    entries = tuple(entry for entry in deck.entries if entry.board == "stickers")
    # The non-card restriction applies even when no sticker board was submitted.
    sheet_names = {" ".join(name.casefold().split()) for name, _ in NAME_STICKER_SHEETS.values()}
    if any(entry.board != "stickers" and " ".join(entry.name.casefold().split()) in sheet_names
           for entry in deck.entries):
        raise GameRuleError("Sticker sheets register separately and cannot be a game card")
    if not entries:
        return None
    sheets = []
    for entry in entries:
        if type(entry.quantity) is not int or entry.quantity != 1:
            raise GameRuleError("Every sticker sheet in a Constructed registration must be unique")
        try:
            card = card_db.lookup(entry.name, fuzzy=False)
        except KeyError as exc:
            raise GameRuleError("Sticker sheet is absent from the pinned card catalog") from exc
        review = NAME_STICKER_SHEETS.get(card.oracle_id)
        if card.type_line != "Stickers" or review is None or review[0] != card.name:
            raise GameRuleError("Sticker sheet has no represented name-sticker slots")
        _check_printed_slots(card)
        sheets.append(card.oracle_id)
    if len(sheets) < 10 or len(sheets) != len(set(sheets)):
        raise GameRuleError("Use zero sheets or at least ten distinct Constructed sticker sheets")
    registered = sorted(sheets)
    chosen = random.Random(f"{seed}|{seat}|constructed-stickers-v1").sample(registered, 3)
    return {"schema_version": 1, "registered": registered, "chosen": chosen}


def _limited_reveal(chosen, *, opened=None):
    # Number identical inserts in reveal order, never by private pack position.
    if (not isinstance(chosen, (tuple, list)) or len(chosen) > 3
            or any(type(sheet) is not str or sheet not in NAME_STICKER_SHEETS for sheet in chosen)):
        raise GameRuleError("Expected up to three represented inserts")
    if opened is not None and Counter(chosen) - Counter(opened):
        raise GameRuleError("Limited selection exceeds opened inserts")
    if not chosen:
        return None
    version = 2 if len(set(chosen)) == len(chosen) else 3
    return {"schema_version": version, "registered": list(chosen), "chosen": list(chosen)}


def limited_registration(*, opened, chosen):
    """Consume each opened insert at most once and retain only public data."""
    if not isinstance(opened, (list, tuple)) or any(
            type(sheet) is not str or sheet not in NAME_STICKER_SHEETS for sheet in opened):
        raise GameRuleError("Limited selection requires ordered sheet IDs")
    reveal = _limited_reveal(chosen, opened=opened)
    # Do not return a chosen ID that cannot produce a discrete physical inventory.
    if reveal:
        _revealed_inventory(reveal["chosen"])
    return reveal


def access(player, *, opened=None):
    """Validate retained public shape. Supply the private pool only at trusted setup/restore."""
    value = player.stats.get(ACCESS)
    if value is None:
        if opened is not None:
            try:
                limited_registration(opened=opened, chosen=())
            except GameRuleError as exc:
                raise ValueError("Invalid Limited access") from exc
        return None
    if (not isinstance(value, Mapping) or set(value) != {"schema_version", "registered", "chosen"}
            or type(value["schema_version"]) is not int or value["schema_version"] not in (1, 2, 3)):
        raise ValueError("Sticker setup has a closed schema")
    registered, picked = value["registered"], value["chosen"]
    if value["schema_version"] in (2, 3):
        if (not isinstance(registered, (tuple, list)) or not isinstance(picked, (tuple, list))
                or any(type(sheet) is not str for sheet in registered)
                or not picked or list(registered) != list(picked)):
            raise ValueError("Limited access retains only revealed sheets")
        try:
            reveal = (_limited_reveal(picked) if opened is None
                      else limited_registration(opened=opened, chosen=picked))
            if reveal["schema_version"] != value["schema_version"]:
                raise ValueError("Limited insert multiplicity changed")
            return reveal
        except GameRuleError as exc:
            raise ValueError("Invalid Limited access") from exc
    if opened is not None:
        raise ValueError("Constructed access cannot substitute for a Limited reveal")
    if (not isinstance(registered, (list, tuple)) or not isinstance(picked, (list, tuple))
            or any(type(sheet) is not str or sheet not in NAME_STICKER_SHEETS for sheet in (*registered, *picked))
            or len(registered) < 10 or list(registered) != sorted(set(registered))
            or len(picked) != 3 or len(set(picked)) != 3 or not set(picked) <= set(registered)):
        raise ValueError("Sticker setup lost its distinct submitted and chosen sheets")
    return {"schema_version": 1, "registered": list(registered), "chosen": list(picked)}


def revealed_sheets(player) -> dict[str, list[str]] | None:
    """The same public names are announced at setup and visible thereafter."""
    setup = access(player)
    if setup is None:
        return None
    return {
        key: [NAME_STICKER_SHEETS[sheet][0] for sheet in setup[key]]
        for key in ("registered", "chosen")
    }


def placements(card):
    from ..zone_transition_model import PUBLIC_ZONES

    raw = card.annotations.get(PLACEMENTS, ())
    if not isinstance(raw, (list, tuple)):
        raise ValueError("Sticker placements must be an ordered list")
    result = tuple(
        MarkerPlacement(Marker.parse(row["sticker"]), row["timestamp"])
        if isinstance(row, Mapping) and set(row) == {"sticker", "timestamp"}
        else NameStickerPlacement.from_dict(row)
        for row in raw
    )
    if len({row.sticker for row in result}) != len(result) or len({row.timestamp for row in result}) != len(result):
        raise ValueError("Stickers and their timestamps must be discrete")
    if result and card.zone not in PUBLIC_ZONES:
        raise ValueError("Stickers cannot remain on hidden objects")
    return tuple(sorted(result, key=lambda row: row.timestamp))


def _matching_placements(card, *, sticker=None, timestamp=None, visible_slots=None):
    """Match current physical markers, optionally binding a specific placement."""
    if timestamp is not None and (type(timestamp) is not int or timestamp <= 0):
        raise ValueError("Expected a positive placement timestamp")
    if visible_slots is not None:
        if not isinstance(visible_slots, (tuple, list, set, frozenset)) or any(
                type(key) is not str for key in visible_slots):
            raise ValueError("Expected discrete visible sticker IDs")
        visible_slots = frozenset(visible_slots)
    return tuple(row for row in placements(card)
                 if (sticker is None or row.sticker == sticker)
                 and (timestamp is None or row.timestamp == timestamp)
                 and (visible_slots is None or row.sticker.key in visible_slots))


def stickered(card, *, sticker=None, timestamp=None):
    return bool(_matching_placements(card, sticker=sticker, timestamp=timestamp))


def placement_view(card) -> list[dict]:
    """Show physical slots in placement order, without exposing the engine clock."""
    return [
        {"sticker": row.sticker.key, **(
            {"position": row.position} if isinstance(row, NameStickerPlacement) else {}
        )}
        for row in _matching_placements(card)
    ]



def sheet_slots(sheet, insert=1):
    return (
        *(NameSticker(sheet, slot, insert) for slot in range(3)),
        *(Marker(sheet, kind, slot, insert) for kind in MarkerKind for slot in _slots(sheet, kind)),
    )


def _revealed_inventory(sheets):
    slots = tuple(slot for index, sheet in enumerate(sheets)
                  for slot in sheet_slots(sheet, sheets[:index].count(sheet) + 1))
    if len({slot.key for slot in slots}) != len(slots):
        raise GameRuleError("Revealed inserts have ambiguous sticker identities")
    return slots


def _slot_inventory(state, seat):
    """Reconcile one owner's physical inventory for both moves and new placements."""
    sheet_access = access(state.players[seat])
    sheets = sheet_access["chosen"] if sheet_access is not None else ()
    available = _revealed_inventory(sheets)
    occupied = {}
    timestamps = set()
    sequence = getattr(state, "timestamp_sequence", None)
    for card in state.cards.values():
        if PLACEMENTS not in card.annotations:
            continue
        for row in placements(card):
            if sequence is not None:
                if type(sequence) is not int or sequence < 0 or row.timestamp > sequence:
                    raise GameRuleError("Sticker placement requires a current timestamp sequence")
                card_ts = getattr(card, "zone_timestamp", None)
                if card_ts is not None and (type(card_ts) is not int or sequence < card_ts):
                    raise GameRuleError("Sticker placement requires a current timestamp sequence")
            if card.owner != seat:
                continue
            if row.sticker in occupied or row.sticker not in available:
                raise ValueError("A physical sticker must occupy at most one object and belong to a chosen sheet")
            if row.timestamp in timestamps:
                raise ValueError("Separate sticker placements share a timestamp")
            timestamps.add(row.timestamp)
            occupied[row.sticker] = (card, row)
    return tuple(slot for slot in available if slot not in occupied), occupied


def unused_slots(state, seat):
    return _slot_inventory(state, seat)[0]


def _affordable_slots(state, owner, available):
    from ..counter_state import player_counter_snapshot

    tickets = player_counter_snapshot(state.players[owner]).get("ticket", 0)
    return tuple(slot for slot in available if slot.tickets <= tickets)


def placement_choices(state, owner, card):
    """Slots the owner could pay for on this object. Moves use a prior placement instead."""
    if card is None or not _eligible(card, owner, card.logical_object_id) or state.cards.get(card.object_id) is not card:
        return ()
    return _affordable_slots(state, owner, unused_slots(state, owner))


def choices(state, seat):
    """Keep the optional Goblin trigger strictly name-only."""
    return _name_slots(unused_slots(state, seat))


def _name_slots(slots):
    return tuple(slot for slot in slots if isinstance(slot, NameSticker))


def name_words(name):
    return [word for word in (name or "").split() if set(word) != {"_"}]


def name_with_sticker(name, text, position):
    if type(position) is not int or position < 0:
        raise ValueError("Name sticker positions must be nonnegative word offsets")
    words = name_words(name)
    words.insert(min(position, len(words)), text)
    return " ".join(words)


def printed_grants(sticker):
    """Resolve by physical ID even under ability removal (CR 123.7a)."""
    if type(sticker) is not Marker or sticker.kind is not MarkerKind.ABILITY:
        return ()
    if sticker.keyword not in _GRANTS:
        return ()
    return tuple(word.capitalize() for word in sticker.keyword.split(", "))


@dataclass(frozen=True, slots=True)
class _PrintedMarker:
    sticker: Marker
    abilities: tuple[str, ...]
    stats: tuple[int, int] | None

    @classmethod
    def read(cls, sticker):
        return cls(sticker, printed_grants(sticker), sticker.stats)

    def facts(self):
        result = {"sticker": self.sticker.key, "kind": self.sticker.kind.value}
        if self.abilities:
            result["abilities"] = list(self.abilities)
        if self.stats is not None:
            result["power"], result["toughness"] = self.stats
        return result


def printed_markers(card, *, visible_slots=None):
    """Inspect current markers by physical ID, independent of effective characteristics."""
    result = []
    for row in _matching_placements(card, visible_slots=visible_slots):
        marker = row.sticker
        if type(marker) is NameSticker:
            continue
        result.append(_PrintedMarker.read(marker).facts())
    return result


def characteristic_effects(card):
    from ..continuous_effect_model import (
        ContinuousEffect, ContinuousEffectDuration, ContinuousEffectOrigin,
        ContinuousObjectIdentity, ContinuousOperation, Layer,
    )

    from ..object_predicate import ObjectQuerySpec
    from .sticker_ability_grants import build_sticker_ability_continuous_effect

    identity = ContinuousObjectIdentity(card.object_id, card.logical_object_id)
    effects = []
    for row in _matching_placements(card):
        sticker = row.sticker
        applies = ObjectQuerySpec()
        operations = ()
        if isinstance(row, NameStickerPlacement):
            layer, sublayer = Layer.TEXT, "3"
            operation = ContinuousOperation("insert_name_sticker", {"text": sticker.text, "position": row.position})
        elif card.zone != "battlefield" and not card.is_card_object:
            # A spell copy can carry a marker without being a card.
            # CR 123.7 and 123.8 restrict off-field grants and base settings.
            continue
        elif sticker.kind is MarkerKind.ABILITY:
            if (printed := _PrintedMarker.read(sticker)).abilities:
                layer, sublayer = Layer.ABILITY, "6"
                operations = tuple(ContinuousOperation("add_ability", grant) for grant in printed.abilities)
            else:
                effect = build_sticker_ability_continuous_effect(
                    card, sticker.sheet, sticker.slot, timestamp=row.timestamp, insert=sticker.insert
                )
                if effect is not None:
                    effects.append(effect)
                continue
        elif not (printed := _PrintedMarker.read(sticker)).stats:
            continue
        else:
            layer, sublayer = Layer.POWER_TOUGHNESS, "7b"
            operation = ContinuousOperation("set_power_toughness", list(printed.stats))
            applies = ObjectQuerySpec(types_all=("creature",))
        effects.append(ContinuousEffect(
            effect_id=f"name-sticker:{sticker.key}:{card.object_id}", source_id=card.object_id,
            layer=layer, sublayer=sublayer, timestamp=row.timestamp, locked_objects=(identity,),
            origin=ContinuousEffectOrigin.RESOLUTION, duration=ContinuousEffectDuration.ZONE_OBJECT,
            operations=operations or (operation,), applies=applies,
        ))
        if layer == Layer.POWER_TOUGHNESS and card.zone != "battlefield":
            # Query unions are battlefield-only. The disjoint Vehicle branch
            # also tests layer-four types and cannot set the same pair twice.
            effects.append(replace(
                effects[-1], effect_id=effects[-1].effect_id + ":vehicle",
                applies=ObjectQuerySpec(subtypes_all=("vehicle",), excluded_types=("creature",)),
            ))
    return tuple(effects)


OPERATION = "place_optional_source_name_sticker"
MECHANIC = "source-entry-name-sticker-mana"
EVENT = "permanent.enter.self"
DEPENDENCIES = (CAPABILITY, "mana.production.fixed_resolution", "trigger.effect.fixed_event",
                "trigger.event.normalized_zone_change", "trigger.placement.apnap")


def instruction():
    return {"op": OPERATION, "schema_version": 1, "player": "$controller"}


def node_capabilities(*, effects, target_schema, mechanic_ids):
    if (len(effects) == 1 and target_schema is None and MECHANIC in mechanic_ids
            and effects[0] == instruction() and type(effects[0].get("schema_version")) is int):
        return DEPENDENCIES
    return ()


def program_dependencies(program):
    if not any(effect.get("op") == OPERATION for effect in program.effects):
        return ()
    if ((program.event, program.active_zone) != (EVENT, "battlefield")
            or program.event_condition is not None
            or program.handlers or program.cost_schema is not None
            or not node_capabilities(effects=program.effects, target_schema=program.target_schema,
                                     mechanic_ids=program.coverage)):
        raise ValueError("Name sticker mana requires the original self-entry trigger")
    return DEPENDENCIES


def is_closed_program(program):
    result = program_dependencies(program)
    return bool(result) and set(result) <= set(program.capability_dependencies)


def _eligible(card, owner, logical_object_id):
    from ..zone_transition_model import PUBLIC_ZONES

    if (card is None or card.zone not in PUBLIC_ZONES or card.phased_out or card.owner != owner
            or card.logical_object_id != logical_object_id):
        return False
    return True


def _resolving_source(host, item):
    if item is None or item.kind not in {"triggered_ability", "triggered_ability_copy"}:
        raise GameRuleError("Name sticker placement lost its resolving trigger")
    program = host.semantics.get(item.semantic_key)
    if (not item.context.get("currently_resolving") or program is None
            or not host.semantic_program_is_current_trusted(program) or not is_closed_program(program)):
        raise GameRuleError("Name sticker placement requires the original trusted ETB instruction")
    card = host.state.cards.get(item.source_object_id or "")
    if (card is None or card.zone != "battlefield"
            or not _eligible(card, item.controller, item.context.get("source_logical_object_id"))):
        return None
    return card


def choice_facts(host, item, effect):
    if effect.get("op") != OPERATION:
        return {}
    card = _resolving_source(host, item)
    if card is None:
        return {}
    name = host._effective_card_data(card).get("name")
    offered = _name_slots(placement_choices(host.state, item.controller, card))
    return {"source": card.logical_object_id, "object_id": card.object_id, "controller": card.controller,
            "name": name, "positions": len(name_words(name)) + 1,
            "stickers": tuple(sticker.key for sticker in offered)}


@dataclass(frozen=True, slots=True)
class NameStickerPlacementIntent:
    actor: str
    payer: str
    stack_ref: str
    object_id: str
    logical_object_id: str
    sticker: NameSticker
    position: int

    def __post_init__(self):
        if (any(type(value) is not str or not value for value in (
                self.actor, self.payer, self.stack_ref, self.object_id, self.logical_object_id))
                or not isinstance(self.sticker, NameSticker) or type(self.position) is not int or self.position < 0):
            raise ValueError("Name sticker placement requires its actor, origin and offered word position")


@dataclass(frozen=True, slots=True)
class StickerMove:
    object_id: str
    logical_object_id: str
    timestamp: int

    def __post_init__(self):
        if (any(type(key) is not str or not key for key in (self.object_id, self.logical_object_id))
                or type(self.timestamp) is not int or self.timestamp <= 0):
            raise ValueError("Sticker move requires its original placement")


@dataclass(frozen=True, slots=True)
class StickerInstruction:
    """Internal command from a resolving effect, never a player action."""

    owner: str
    object_id: str
    logical_object_id: str
    sticker: NameSticker | Marker
    move: StickerMove | None = None
    position: int | None = None
    announcer: str | None = None

    def __post_init__(self):
        if (any(type(key) is not str or not key for key in (self.owner, self.object_id, self.logical_object_id))
                or type(self.sticker) not in (NameSticker, Marker)
                or self.move is not None and type(self.move) is not StickerMove):
            raise ValueError("Invalid sticker instruction")
        if isinstance(self.sticker, NameSticker):
            if (type(self.position) is not int or self.position < 0
                    or type(self.announcer) is not str or not self.announcer):
                raise ValueError("Name sticker requires an announced word position")
        elif self.position is not None or self.announcer is not None:
            raise ValueError("Only name stickers have positions")


def _commit_sticker(host, command):
    from ..counter_state import commit_counter_changes, plan_counter_changes, ticket_debit
    from ..zone_transitions import ZoneTransitionOwner

    state = host.state
    card = state.cards.get(command.object_id)
    if not _eligible(card, command.owner, command.logical_object_id) or card.object_id != command.object_id:
        raise GameRuleError("Sticker instruction lost its current owned object")
    sticker = command.sticker
    move = command.move
    origin = None
    cost = sticker.tickets
    available, occupied = _slot_inventory(state, command.owner)
    if move is None:
        if sticker not in available:
            raise GameRuleError("Sticker is occupied or inaccessible")
        if sticker not in _affordable_slots(state, command.owner, (sticker,)):
            raise GameRuleError("Insufficient tickets to place that sticker")
    else:
        origin = state.cards.get(move.object_id)
        bearer, placement = occupied.get(sticker, (None, None))
        if (bearer is not origin or placement is None or placement.timestamp != move.timestamp or origin is card
                or not _eligible(origin, command.owner, move.logical_object_id)
                or origin.object_id != move.object_id):
            raise GameRuleError("Sticker move lost its original placement")
        remaining = [row.to_dict() for row in placements(origin) if row.sticker != sticker]
        cost = 0

    sequence = state.timestamp_sequence
    if (type(sequence) is not int or sequence < 0 or sequence < card.zone_timestamp
            or (origin is not None and sequence < origin.zone_timestamp)):
        raise GameRuleError("Sticker placement requires a current timestamp sequence")
    if isinstance(sticker, NameSticker):
        before = host._effective_card_data(card).get("name")
        if command.announcer != card.controller or command.position > len(name_words(before)):
            raise GameRuleError("Name sticker requires the current controller and a legal position")
        name = name_with_sticker(before, sticker.text, command.position)
        placement = NameStickerPlacement(sticker, command.position, sequence + 1)
    else:
        placement = MarkerPlacement(sticker, sequence + 1)
    after = [*(row.to_dict() for row in placements(card)), placement.to_dict()]
    changed = [card.object_id]
    if cost:
        plan = plan_counter_changes(host, (ticket_debit(command.owner, cost),))
        if plan.transitions[0].applied_delta != -cost:
            raise GameRuleError("Insufficient tickets to place that sticker")
        commit_counter_changes(host, plan)
    ZoneTransitionOwner(host).next_timestamp()
    if origin is not None:
        changed.append(origin.object_id)
        if remaining:
            origin.annotations[PLACEMENTS] = remaining
        else:
            origin.annotations.pop(PLACEMENTS)
    card.annotations[PLACEMENTS] = after
    details = {"object": card.ref, "sticker": sticker.key}
    if origin is not None:
        details["from"] = origin.ref
    if isinstance(sticker, NameSticker):
        host._log(command.announcer, "sticker.name.placed", f"{command.announcer} named {card.ref} {name}.",
                  {**details, "position": command.position, "name": name},
                  changed_objects=changed, importance=2)
        return name
    host._log(command.owner, "sticker.placed", f"{command.owner} placed a sticker on {card.ref}.",
              {**details, "tickets": cost}, changed_objects=changed,
              changed_players=[command.owner] if cost else [], importance=2)
    return placement


def resolve_sticker(host, command: StickerInstruction):
    return _resolve_instruction(host, command, enclosing=False)


def _resolve_instruction(host, command, *, enclosing):
    """Resolve only this part of an effect. A nonowner skips it (CR 123.3b)."""
    if type(command) is not StickerInstruction:
        raise GameRuleError("Expected a typed sticker instruction")
    card = host.state.cards.get(command.object_id)
    if command.owner not in host.state.players:
        raise GameRuleError("Sticker instruction requires a known player")
    if (card is not None and card.object_id == command.object_id
            and card.logical_object_id == command.logical_object_id and card.owner != command.owner):
        return None
    if enclosing:
        return _commit_sticker(host, command)
    with host.transaction():
        return _commit_sticker(host, command)


def commit_placement(host, intent):
    """The Goblin handler runs in its enclosing semantic action transaction."""
    item = next((row for row in host.state.stack if row.ref == intent.stack_ref), None)
    card = _resolving_source(host, item)
    if (card is None or item.controller != intent.payer or card.object_id != intent.object_id
            or card.logical_object_id != intent.logical_object_id or type(intent.sticker) is not NameSticker):
        raise GameRuleError("Name sticker placement no longer matches its current public object")
    return _resolve_instruction(host, StickerInstruction(
        intent.payer, card.object_id, card.logical_object_id, intent.sticker,
        position=intent.position, announcer=intent.actor,
    ), enclosing=True)
