"""Runtime mechanics for creature damage-dealt prevention (Soul Parry)
and combat damage to blocking creatures manifest trigger (Arashin War Beast).

Cards covered:
1. **Soul Parry** (`8b36335b-119b-4f90-a5d7-b77d8f47f55f`, `{1}{W}`, Instant):
   "Prevent all damage one or two target creatures would deal this turn."
   - Official ruling (2011-01-01): "Soul Parry prevents all damage the targeted
     creatures would deal this turn, not just combat damage."
   - Requires 1 or 2 distinct legal target creatures on the battlefield (CR 115.1a).
   - On resolution (CR 608.2b), re-validates each target creature. If all
     targets are illegal, the spell fizzles. If one of two targets became
     illegal, the remaining legal target still has all damage it would deal
     this turn prevented.
   - Records a turn-scoped damage-dealt prevention shield covering both combat
     and noncombat damage (CR 615.1, CR 615.7, CR 514.2).

2. **Arashin War Beast** (`75c81ce4-ca1d-464a-bb39-e568f8ebf71f`, `{5}{G}{G}`,
   Creature — Beast, 6/6):
   "Whenever this creature deals combat damage to one or more blocking creatures,
   manifest the top card of your library. (Put it onto the battlefield face down
   as a 2/2 creature. Turn it face up any time for its mana cost if it's a
   creature card.)"
   - Official rulings (2014-11-24):
     - Ruling 11: Triggers only once per combat damage step, no matter how many
       creatures are blocking it.
     - Rulings 2, 3, 14: The face-down permanent is a 2/2 colorless creature
       with no name, mana cost, creature types, or abilities (mana value 0),
       tracked with the manifest marker (`MANIFEST_MARKER`) and sequence index
       so face-down permanents remain distinguishable.
     - Rulings 4-8: Only a card whose front face is a creature card may be
       turned face up for its mana cost as a special action.
     - Ruling 9: Privacy-safe — public logs reveal only face-down metadata,
       never the hidden card's name, mana cost, or card types.
     - Rulings 10, 12, 13: Turning face up does not trigger ETB abilities or
       change tapped/untapped state; leaving the battlefield marks it to reveal.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..characteristic_evaluation import type_parts
from ..manifest import MANIFEST_MARKER, library_face_down_annotations
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_ensure_stats_list_789c30e6 as _ensure_stats_list,
    shared_log_event_94dfe0c7 as _log_event,
    shared_remove_from_all_zones_d4d1c28f as _remove_from_all_zones,
    shared_resolve_state_87928090 as _resolve_state,
)
from .semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
    shared_card_type_line_e0a3a392 as _card_type_line,
    shared_current_turn_sequence_3606e6e2 as _current_turn_sequence,
)

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

SOUL_PARRY_NAME = "Soul Parry"
SOUL_PARRY_ORACLE_ID = "8b36335b-119b-4f90-a5d7-b77d8f47f55f"
SOUL_PARRY_TEMPLATE_ID = "creature-damage-parry-soul-parry-v1"
SOUL_PARRY_OP = "soul_parry_prevent_damage_dealt"
SOUL_PARRY_HANDLER_ID = "choice.creature_damage_parry.soul_parry.v1"
SOUL_PARRY_CAPABILITY = "spell.prevent_damage_dealt_one_or_two_target_creatures"
SOUL_PARRY_EVENT = "creature_damage_parry.soul_parry.resolved"
SOUL_PARRY_STATS_KEY = "soul_parry_records"
SOUL_PARRY_MIN_TARGETS = 1
SOUL_PARRY_MAX_TARGETS = 2

ARASHIN_WAR_BEAST_NAME = "Arashin War Beast"
ARASHIN_WAR_BEAST_ORACLE_ID = "75c81ce4-ca1d-464a-bb39-e568f8ebf71f"
ARASHIN_WAR_BEAST_TEMPLATE_ID = "combat-damage-blocking-manifest-arashin-war-beast-v1"
ARASHIN_WAR_BEAST_OP = "arashin_war_beast_combat_manifest"
ARASHIN_WAR_BEAST_HANDLER_ID = "choice.combat_manifest.arashin_war_beast.v1"
ARASHIN_WAR_BEAST_CAPABILITY = "trigger.combat_damage_blocking_creatures.manifest_top_card"
ARASHIN_WAR_BEAST_EVENT = "combat_manifest.arashin_war_beast.resolved"
ARASHIN_WAR_BEAST_STATS_KEY = "arashin_war_beast_records"

CREATURE_DAMAGE_PARRY_AND_COMBAT_MANIFEST_OPS: frozenset[str] = frozenset(
    {
        SOUL_PARRY_OP,
        ARASHIN_WAR_BEAST_OP,
    }
)


# ---------------------------------------------------------------------------
# Shared card / state helpers
# ---------------------------------------------------------------------------

def _card_primary_types(host_or_query: Any, card: Any) -> set[str]:
    if card is None:
        return set()
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return set()
    types: set[str] = set()
    for line in str(tl).split("//"):
        left = line.partition("\u2014")[0].partition("--")[0]
        card_types, _subtypes, _supertypes = type_parts(left)
        types.update(card_types)
    return types


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    return "creature" in _card_primary_types(host_or_query, card)


def _has_targeting_block(card: Any, controller: str) -> bool:
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, Mapping):
        return False
    if ann.get("shroud") is True or ann.get("illegal_target") is True:
        return True
    if ann.get("hexproof") is True:
        card_ctrl = str(getattr(card, "controller", "") or "")
        if card_ctrl and controller and card_ctrl != controller:
            return True
    return False


def _iter_state_cards(host_or_query: Any) -> list[Any]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None)
    if isinstance(cards, Mapping):
        return list(cards.values())
    return []


def _ensure_annotations(card: Any) -> dict[str, Any]:
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, dict):
        ann = dict(ann) if isinstance(ann, Mapping) else {}
        card.annotations = ann
    return ann


def is_legal_creature_target(
    host_or_query: Any,
    card: Any,
    *,
    controller: str = "",
    source_ref: str = "",
) -> bool:
    if card is None:
        return False
    ref = str(getattr(card, "ref", "") or getattr(card, "object_id", "") or "")
    if not ref or (source_ref and ref == source_ref):
        return False
    if str(getattr(card, "zone", "") or "") != "battlefield":
        return False
    if not _is_creature_card(host_or_query, card):
        return False
    if _has_targeting_block(card, controller):
        return False
    return True


def legal_creature_target_refs(
    host_or_query: Any,
    *,
    controller: str = "",
    source_ref: str = "",
) -> tuple[str, ...]:
    refs: list[str] = []
    for card in _iter_state_cards(host_or_query):
        if is_legal_creature_target(
            host_or_query,
            card,
            controller=controller,
            source_ref=source_ref,
        ):
            ref = str(getattr(card, "ref", "") or getattr(card, "object_id", "") or "")
            if ref:
                refs.append(ref)
    return tuple(sorted(set(refs)))


def is_damage_dealt_prevented_this_turn(card: Any, *, turn_seq: int | None = None) -> bool:
    """Return True if all damage (combat and noncombat) this creature would deal is prevented."""
    if card is None:
        return False
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, Mapping):
        return False
    shields = ann.get("damage_dealt_prevention_shields")
    if isinstance(shields, (list, tuple)):
        for entry in shields:
            if not isinstance(entry, Mapping):
                continue
            if entry.get("kind") != "all_damage_dealt":
                continue
            if turn_seq is None or entry.get("turn") == turn_seq:
                return True
    return bool(ann.get("prevent_all_damage_dealt", False)) if turn_seq is None else False


def prevent_damage_dealt_amount(
    card: Any,
    amount: int,
    *,
    is_combat: bool = True,
    turn_seq: int | None = None,
) -> int:
    """Return the remaining damage dealt after applying Soul Parry's prevention shield."""
    _ = is_combat  # Ruling (2011-01-01): prevents both combat and noncombat damage.
    value = max(0, int(amount))
    if is_damage_dealt_prevented_this_turn(card, turn_seq=turn_seq):
        return 0
    return value


def _manifest_card_public_view(card: Any) -> dict[str, Any]:
    """Return only public face-down metadata (CR 708.2 / Ruling 9)."""
    ann = getattr(card, "annotations", None) or {}
    return {
        "ref": str(getattr(card, "ref", "") or getattr(card, "object_id", "") or ""),
        "face_down": True,
        "manifested": True,
        "power": 2,
        "toughness": 2,
        "colors": (),
        "mana_value": 0,
        "name": "",
        "types": ("creature",),
        "subtypes": (),
        "abilities": (),
        "manifest_sequence": int(ann.get("manifest_sequence", 0) or 0),
        "tapped": bool(getattr(card, "tapped", False)),
    }


def manifested_card_owner_view(card: Any, viewer_seat: str) -> dict[str, Any]:
    """Privacy-safe view: controller may look at face-down identity; opponents may not (Ruling 9)."""
    public = _manifest_card_public_view(card)
    controller = str(getattr(card, "controller", "") or "")
    if viewer_seat and viewer_seat == controller:
        public["hidden_name"] = str(
            getattr(card, "printed_name", "") or getattr(card, "name", "") or ""
        )
        public["hidden_type_line"] = str(getattr(card, "type_line", "") or "")
        public["hidden_mana_cost"] = str(getattr(card, "mana_cost", "") or "")
    return public


def _top_library_card(state: Any, host_or_query: Any, seat: str) -> Any | None:
    players = getattr(state, "players", None)
    if not isinstance(players, Mapping):
        return None
    pstate = players.get(seat)
    if pstate is None:
        return None
    zones = getattr(pstate, "zones", None) or {}
    library = list(zones.get("library", ()))
    if not library:
        return None
    top_id = str(library[0])
    cards = getattr(state, "cards", None) or {}
    card = cards.get(top_id)
    if card is None:
        card = _card_by_ref(host_or_query, top_id)
    return card


def _next_manifest_sequence(state: Any, seat: str) -> int:
    players = getattr(state, "players", None)
    if not isinstance(players, Mapping):
        return 1
    pstate = players.get(seat)
    if pstate is None:
        return 1
    records = _ensure_stats_list(pstate, ARASHIN_WAR_BEAST_STATS_KEY)
    count = sum(1 for r in records if isinstance(r, Mapping) and r.get("manifested"))
    return count + 1


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SoulParryIntent:
    """Prevent all damage (combat and noncombat) 1 or 2 target creatures would deal this turn."""

    controller: str
    source_ref: str
    target_refs: tuple[str, ...] = ()
    capability: str = SOUL_PARRY_CAPABILITY

    def __post_init__(self) -> None:
        if len(set(self.target_refs)) != len(self.target_refs):
            raise SemanticNodeError(
                f"{SOUL_PARRY_NAME} target creatures must be distinct: {self.target_refs!r}"
            )
        if len(self.target_refs) > SOUL_PARRY_MAX_TARGETS:
            raise SemanticNodeError(
                f"{SOUL_PARRY_NAME} allows at most {SOUL_PARRY_MAX_TARGETS} target creatures, "
                f"got {len(self.target_refs)}"
            )


@dataclass(frozen=True)
class ArashinWarBeastManifestIntent:
    """Manifest the top card of controller's library once per combat damage step."""

    controller: str
    source_ref: str
    combat_damage_step_id: str = "combat_damage_1"
    blocking_creature_refs: tuple[str, ...] = ()
    combat_damage_dealt: bool = True
    capability: str = ARASHIN_WAR_BEAST_CAPABILITY


CREATURE_DAMAGE_PARRY_AND_COMBAT_MANIFEST_INTENT_TYPES = (
    SoulParryIntent,
    ArashinWarBeastManifestIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_soul_parry(sink: Any, intent: SoulParryIntent) -> None:
    state = _resolve_state(sink)
    turn_seq = _current_turn_sequence(sink)
    prevented_refs: list[str] = []
    illegal_refs: list[str] = []

    for raw_ref in intent.target_refs:
        target_ref = str(raw_ref or "")
        card = _card_by_ref(sink, target_ref) if target_ref else None
        if not is_legal_creature_target(
            sink,
            card,
            controller=intent.controller,
            source_ref=intent.source_ref,
        ) or card is None:
            illegal_refs.append(target_ref)
            continue

        ann = _ensure_annotations(card)
        ann["prevent_all_damage_dealt"] = True
        ann["prevent_all_combat_and_noncombat_damage_dealt"] = True
        shields = list(ann.get("damage_dealt_prevention_shields") or ())
        shields.append(
            {
                "source_ref": intent.source_ref,
                "kind": "all_damage_dealt",
                "combat_and_noncombat": True,
                "duration": "end_of_turn",
                "turn": turn_seq,
            }
        )
        ann["damage_dealt_prevention_shields"] = shields
        prevented_refs.append(target_ref)

    fizzled = len(prevented_refs) == 0
    record = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "turn": turn_seq,
        "requested_target_refs": tuple(intent.target_refs),
        "prevented_target_refs": tuple(prevented_refs),
        "illegal_target_refs": tuple(illegal_refs),
        "fizzled": fizzled,
        "prevents_combat_damage": not fizzled,
        "prevents_noncombat_damage": not fizzled,
    }
    pstate = state.players.get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, SOUL_PARRY_STATS_KEY).append(record)

    if fizzled:
        summary = f"{SOUL_PARRY_NAME} fizzled (no target creatures remained legal)."
    else:
        targets_text = ", ".join(prevented_refs)
        summary = (
            f"{SOUL_PARRY_NAME} prevented all combat and noncombat damage "
            f"{targets_text} would deal this turn."
        )
    _log_event(sink, intent.controller, SOUL_PARRY_EVENT, summary, record)


def _execute_arashin_war_beast_manifest(
    sink: Any,
    intent: ArashinWarBeastManifestIntent,
) -> None:
    state = _resolve_state(sink)
    turn_seq = _current_turn_sequence(sink)
    step_id = str(intent.combat_damage_step_id or "combat_damage_1")
    blocking_refs = tuple(str(r) for r in intent.blocking_creature_refs if r)
    pstate = state.players.get(intent.controller) if isinstance(getattr(state, "players", None), Mapping) else None

    if not intent.combat_damage_dealt:
        record = {
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "turn": turn_seq,
            "step_id": step_id,
            "blocking_count": len(blocking_refs),
            "manifested": False,
            "reason": "no_combat_damage_dealt",
        }
        if pstate is not None:
            _ensure_stats_list(pstate, ARASHIN_WAR_BEAST_STATS_KEY).append(record)
        _log_event(
            sink,
            intent.controller,
            ARASHIN_WAR_BEAST_EVENT,
            f"{ARASHIN_WAR_BEAST_NAME} did not trigger (no combat damage dealt).",
            record,
        )
        return

    # Ruling (2014-11-24 #11): Triggers only once per combat damage step,
    # no matter how many creatures are blocking it.
    if pstate is not None:
        existing = _ensure_stats_list(pstate, ARASHIN_WAR_BEAST_STATS_KEY)
        for prev in existing:
            if (
                isinstance(prev, Mapping)
                and prev.get("source_ref") == intent.source_ref
                and prev.get("turn") == turn_seq
                and prev.get("step_id") == step_id
                and prev.get("triggered") is True
            ):
                dedup_record = {
                    "source_ref": intent.source_ref,
                    "controller": intent.controller,
                    "turn": turn_seq,
                    "step_id": step_id,
                    "blocking_count": len(blocking_refs),
                    "triggered": False,
                    "manifested": False,
                    "reason": "already_triggered_this_combat_damage_step",
                }
                existing.append(dedup_record)
                _log_event(
                    sink,
                    intent.controller,
                    ARASHIN_WAR_BEAST_EVENT,
                    (
                        f"{ARASHIN_WAR_BEAST_NAME} already triggered during "
                        f"{step_id} this turn."
                    ),
                    dedup_record,
                )
                return

    top_card = _top_library_card(state, sink, intent.controller)
    if top_card is None:
        record = {
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "turn": turn_seq,
            "step_id": step_id,
            "blocking_count": len(blocking_refs),
            "triggered": True,
            "manifested": False,
            "reason": "empty_library",
        }
        if pstate is not None:
            _ensure_stats_list(pstate, ARASHIN_WAR_BEAST_STATS_KEY).append(record)
        _log_event(
            sink,
            intent.controller,
            ARASHIN_WAR_BEAST_EVENT,
            f"{ARASHIN_WAR_BEAST_NAME} triggered, but library is empty.",
            record,
        )
        return

    oid = str(getattr(top_card, "object_id", "") or getattr(top_card, "ref", "") or "")
    card_ref = str(getattr(top_card, "ref", "") or oid)
    seq_num = _next_manifest_sequence(state, intent.controller)

    if oid:
        _remove_from_all_zones(state, oid)
    top_card.zone = "battlefield"
    top_card.controller = intent.controller
    if hasattr(top_card, "face_down"):
        top_card.face_down = True
    if hasattr(top_card, "tapped"):
        top_card.tapped = False
    if hasattr(top_card, "summoning_sick"):
        top_card.summoning_sick = True
    if hasattr(top_card, "marked_damage"):
        top_card.marked_damage = 0

    if pstate is not None:
        bf = pstate.zones.setdefault("battlefield", [])
        if oid and oid not in bf:
            bf.append(oid)

    ann = _ensure_annotations(top_card)
    ann.update(library_face_down_annotations(cloaked=False))
    ann[MANIFEST_MARKER] = {"schema_version": 1, "source_ref": intent.source_ref}
    ann["manifest_sequence"] = seq_num
    ann["reveal_on_leave_battlefield"] = True
    ann["face_down_power"] = 2
    ann["face_down_toughness"] = 2

    # Public record MUST NOT leak hidden card identity (name/cost/types) — Ruling 9.
    record = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "turn": turn_seq,
        "step_id": step_id,
        "blocking_count": len(blocking_refs),
        "triggered": True,
        "manifested": True,
        "manifested_ref": card_ref,
        "manifest_sequence": seq_num,
        "face_down": True,
        "power": 2,
        "toughness": 2,
        "colorless": True,
        "mana_value": 0,
    }
    if pstate is not None:
        _ensure_stats_list(pstate, ARASHIN_WAR_BEAST_STATS_KEY).append(record)

    _log_event(
        sink,
        intent.controller,
        ARASHIN_WAR_BEAST_EVENT,
        (
            f"{ARASHIN_WAR_BEAST_NAME} manifested the top card of {intent.controller}'s "
            f"library face down as a 2/2 colorless creature (#{seq_num})."
        ),
        record,
    )


def execute_creature_damage_parry_and_combat_manifest_intent(sink: Any, intent: Any) -> bool:
    if isinstance(intent, SoulParryIntent):
        _execute_soul_parry(sink, intent)
        return True
    if isinstance(intent, ArashinWarBeastManifestIntent):
        _execute_arashin_war_beast_manifest(sink, intent)
        return True
    return False
