"""Stage B runtime intents, executors, and stack binders for P2 Batch 3
``p2-sb-69`` (``p2-b3-09``).

Cards covered:
1. Guff Rewrites History (``7ff7af5f-e4e3-40af-8882-756564bfa479``, CMM)
   - For each player, choose target nonenchantment, nonland permanent that player
     controls. Those permanents' owners shuffle them into their libraries. Each
     player who controlled one of those permanents exiles cards from the top of
     their library until they exile a nonland card, then puts the rest on the
     bottom of their library in a random order. Each player may cast the nonland
     card they exiled without paying its mana cost.
2. Harsh Mercy (``dcd65c9b-4aaa-42af-869f-de179ae57c9f``, CMM)
   - Each player chooses a creature type. Destroy all creatures that aren't of
     a type chosen this way. They can't be regenerated.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..creature_subtypes import CREATURE_SUBTYPES
from ..replacement.immutable import FrozenMap
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError
from .intents import ShuffleLibraryIntent

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

GUFF_REWRITES_HISTORY_ORACLE_ID = "7ff7af5f-e4e3-40af-8882-756564bfa479"
GUFF_REWRITES_HISTORY_NAME = "Guff Rewrites History"
GUFF_REWRITES_HISTORY_CAPABILITY = "spell.guff_rewrites_history.shuffle_exile_free_cast"
GUFF_REWRITES_HISTORY_TEMPLATE_ID = "p2-b3-09-guff-rewrites-history-resolve-v1"
GUFF_REWRITES_HISTORY_OP = "p2_b3_09_guff_rewrites_history_resolve"
GUFF_REWRITES_HISTORY_HANDLER_ID = "choice.p2_b3_09.guff_rewrites_history.v1"
GUFF_REWRITES_HISTORY_EVENT = "p2.b3_09.guff_rewrites_history.resolved"
GUFF_REWRITES_HISTORY_EXILED_CONTEXT = "p2_b3_09_guff_exiled_cards"

HARSH_MERCY_ORACLE_ID = "dcd65c9b-4aaa-42af-869f-de179ae57c9f"
HARSH_MERCY_NAME = "Harsh Mercy"
HARSH_MERCY_CAPABILITY = "spell.harsh_mercy.each_player_creature_type_destroy_no_regen"
HARSH_MERCY_TEMPLATE_ID = "p2-b3-09-harsh-mercy-resolve-v1"
HARSH_MERCY_OP = "p2_b3_09_harsh_mercy_resolve"
HARSH_MERCY_HANDLER_ID = "choice.p2_b3_09.harsh_mercy.v1"
HARSH_MERCY_EVENT = "p2.b3_09.harsh_mercy.resolved"

P2_B3_09_ORACLE_IDS: dict[str, str] = {
    GUFF_REWRITES_HISTORY_NAME: GUFF_REWRITES_HISTORY_ORACLE_ID,
    HARSH_MERCY_NAME: HARSH_MERCY_ORACLE_ID,
}

P2_B3_09_OPS: frozenset[str] = frozenset(
    {
        GUFF_REWRITES_HISTORY_OP,
        HARSH_MERCY_OP,
    }
)

CANONICAL_CREATURE_TYPES: tuple[str, ...] = tuple(sorted(CREATURE_SUBTYPES))


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _active_apnap_seats(host: Any) -> tuple[str, ...]:
    seats = tuple(host.state.turn_order)
    active_player = host.state.active_player
    if active_player in seats:
        ordered = apnap_order(seats, active_player)
    else:
        ordered = seats
    active = set(host.active_seats)
    return tuple(seat for seat in ordered if seat in active)


def _require_resolving_item(sink: Any, stack_ref: str, actor: str, card_name: str) -> Any:
    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != stack_ref
        or item.controller != actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError(f"{card_name} requires its current resolving stack item")
    return item


def _effective_type_info(host: Any, card: Any) -> tuple[set[str], set[str]]:
    """Return ``(types_lower, subtypes_lower)`` for a live ``CardInstance``."""
    from ..characteristic_read_frames import read_characteristic_field

    type_line = str(read_characteristic_field(sink_or_host := host, card, "type_line") or "")
    parsed_types, parsed_subtypes, _parsed_supertypes = type_parts(type_line)
    types_lower = {str(t).casefold() for t in parsed_types}
    subtypes_lower = {str(s).casefold() for s in parsed_subtypes}
    # Fall back to effective type parts if host provides them (e.g. changeling/all creature types).
    eff_fn = getattr(sink_or_host, "_effective_type_parts", None)
    if callable(eff_fn):
        try:
            eff_types, eff_subtypes, _ = eff_fn(card)
            types_lower |= {str(t).casefold() for t in eff_types}
            subtypes_lower |= {str(s).casefold() for s in eff_subtypes}
        except Exception:
            pass
    return types_lower, subtypes_lower


def is_eligible_guff_permanent(host: Any, card: Any) -> bool:
    """True iff ``card`` is a phased-in battlefield nonenchantment, nonland permanent."""
    if card is None or card.zone != "battlefield" or getattr(card, "phased_out", False):
        return False
    types_lower, _ = _effective_type_info(host, card)
    return "enchantment" not in types_lower and "land" not in types_lower


def _card_is_land(sink: Any, card: Any) -> bool:
    if card is None:
        return False
    types_lower, _ = _effective_type_info(sink, card)
    return "land" in types_lower


def free_cast_pairs_for_exile(host: Any, actor: str, card: Any) -> tuple[Any, ...]:
    from ..rules.option_pairs_common import fingerprinted_cast_option_pairs

    return fingerprinted_cast_option_pairs(
        host,
        actor,
        card,
        origin="exile",
        id_prefix="p2-b3-09-guff",
        resolving_payment="free",
        method_filter=lambda method, _face: method is None,
        include_card_ref_in_id=True,
        label_from_offer=False,
    )


# ---------------------------------------------------------------------------
# Guff Rewrites History intents & executors
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GuffRewritesHistoryShuffleExileIntent:
    actor: str
    stack_ref: str
    targets: tuple[tuple[str, str, str], ...]  # (ref, logical_object_id, controller)
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Guff Rewrites History intent requires nonempty identities")
        for entry in self.targets:
            if (
                not isinstance(entry, tuple)
                or len(entry) != 3
                or any(type(field) is not str or not field for field in entry)
            ):
                raise SemanticNodeError(
                    "Guff Rewrites History target entry must be (ref, logical_object_id, controller)"
                )


def execute_guff_rewrites_history_shuffle_exile_intent(
    sink: Any,
    intent: GuffRewritesHistoryShuffleExileIntent,
) -> dict[str, Any]:
    """Shuffle chosen permanents into their owners' libraries, then for each
    affected controller exile from top until a nonland card and put the rest
    on the bottom of their library in a random order.
    """
    from ..zone_transitions import ZoneTransitionOwner
    from ..zone_trigger_events import ZoneTransitionKind

    item = _require_resolving_item(sink, intent.stack_ref, intent.actor, GUFF_REWRITES_HISTORY_NAME)
    item.context.pop(GUFF_REWRITES_HISTORY_EXILED_CONTEXT, None)

    valid_moves: list[tuple[str, str]] = []
    pre_controllers: dict[str, str] = {}
    affected_owners: set[str] = set()
    affected_controllers: set[str] = set()
    seen_oids: set[str] = set()

    for ref, expected_logical, _recorded_controller in intent.targets:
        card = sink._resolve_object(intent.actor, ref, zones={"battlefield"})
        if (
            card is None
            or card.zone != "battlefield"
            or getattr(card, "phased_out", False)
            or card.logical_object_id != expected_logical
            or not is_eligible_guff_permanent(sink, card)
            or card.object_id in seen_oids
        ):
            continue
        seen_oids.add(card.object_id)
        valid_moves.append((card.object_id, "library"))
        pre_controllers[card.object_id] = card.controller

    if not valid_moves:
        item.context[GUFF_REWRITES_HISTORY_EXILED_CONTEXT] = ()
        return {"shuffled_count": 0, "exiled_nonlands": ()}

    owner_tx = ZoneTransitionOwner(sink)
    moved_permanents = owner_tx.move_cards_simultaneously(
        valid_moves,
        reason=intent.reason,
        log=False,
    )

    shuffled_refs: list[str] = []
    for card in moved_permanents:
        if card.zone == "library":
            shuffled_refs.append(card.ref)
            if card.owner in sink.state.players and sink.state.players[card.owner].in_game:
                affected_owners.add(card.owner)
            ctrl = pre_controllers.get(card.object_id)
            if ctrl and ctrl in sink.state.players and sink.state.players[ctrl].in_game:
                affected_controllers.add(ctrl)

    # Shuffle each affected owner's library (even if token vanished, we only shuffle
    # libraries that actually had a permanent shuffled into them).
    apnap = _active_apnap_seats(sink)
    for seat in apnap:
        if seat in affected_owners:
            sink.shuffle_library_intent(
                ShuffleLibraryIntent(
                    actor=intent.actor,
                    player=seat,
                    reason=f"{intent.reason}:shuffle",
                )
            )

    # Each player who controlled one of those permanents exiles cards from the
    # top of their library until they exile a nonland card, then puts the rest
    # on the bottom of their library in a random order.
    exiled_queue: list[dict[str, str]] = []
    for seat in apnap:
        if seat not in affected_controllers:
            continue
        player_state = sink.state.players[seat]
        land_oids: list[str] = []
        nonland_card = None
        while player_state.zones["library"]:
            oid = player_state.zones["library"][-1]
            card = sink.state.cards.get(oid)
            if card is None or card.zone != "library":
                break
            moved = owner_tx.move_card(
                oid,
                "exile",
                reason=f"{intent.reason}:exile",
                semantic_events=True,
                transition_kind=ZoneTransitionKind.ORDINARY,
                exiling_controller=intent.actor,
            )
            if moved is None:
                continue
            if moved.zone == "exile":
                if not _card_is_land(sink, moved):
                    nonland_card = moved
                    break
                land_oids.append(moved.object_id)
            elif not _card_is_land(sink, card):
                # Replacement redirected the nonland card away from exile.
                break

        # Put the rest (exiled lands still in exile) on the bottom of the
        # player's library in a random order.
        still_exiled_lands: list[str] = []
        for loid in land_oids:
            lcard = sink.state.cards.get(loid)
            if lcard is not None and lcard.zone == "exile":
                still_exiled_lands.append(loid)

        if still_exiled_lands:
            rng = getattr(sink, "rng", None)
            if rng is not None and hasattr(rng, "shuffle"):
                rng.shuffle(still_exiled_lands)
            else:
                import random

                seed = (
                    getattr(sink.state, "turn_number", 0),
                    len(getattr(sink.state, "events", ())),
                    seat,
                    tuple(still_exiled_lands),
                )
                random.Random(repr(seed)).shuffle(still_exiled_lands)

            # Move each land to bottom of owner's library (index 0 is bottom, -1 is top).
            for loid in still_exiled_lands:
                lcard = owner_tx.move_card(
                    loid,
                    "library",
                    reason=f"{intent.reason}:bottom",
                    semantic_events=True,
                    transition_kind=ZoneTransitionKind.ORDINARY,
                )
                if lcard is not None and lcard.zone == "library":
                    lib = sink.state.players[lcard.owner].zones["library"]
                    if lcard.object_id in lib:
                        lib.remove(lcard.object_id)
                        lib.insert(0, lcard.object_id)

        if nonland_card is not None and nonland_card.zone == "exile":
            exiled_queue.append(
                {
                    "player": seat,
                    "ref": nonland_card.ref,
                    "logical_object_id": nonland_card.logical_object_id,
                    "name": nonland_card.printed_name,
                }
            )

    item.context[GUFF_REWRITES_HISTORY_EXILED_CONTEXT] = tuple(
        FrozenMap(entry) for entry in exiled_queue
    )
    sink._log(
        intent.actor,
        GUFF_REWRITES_HISTORY_EVENT,
        f"{GUFF_REWRITES_HISTORY_NAME} shuffled {len(shuffled_refs)} permanent(s) and exiled {len(exiled_queue)} nonland card(s).",
        {
            "player": intent.actor,
            "shuffled": list(shuffled_refs),
            "exiled_count": len(exiled_queue),
            "affected_controllers": sorted(affected_controllers),
        },
        importance=2,
    )
    return {
        "shuffled_count": len(shuffled_refs),
        "exiled_nonlands": tuple(entry["ref"] for entry in exiled_queue),
    }


@dataclass(frozen=True, slots=True)
class GuffRewritesHistoryFreeCastIntent:
    actor: str
    stack_ref: str
    card_ref: str
    expected_logical_object_id: str
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (
                self.actor,
                self.stack_ref,
                self.card_ref,
                self.expected_logical_object_id,
                self.reason,
            )
        ):
            raise SemanticNodeError(
                "Guff Rewrites History free-cast intent requires nonempty identities"
            )


def execute_guff_rewrites_history_free_cast_intent(
    sink: Any,
    intent: GuffRewritesHistoryFreeCastIntent,
) -> dict[str, Any]:
    from ..rules.resolving_cast_payments import commit_resolving_cast

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError(
            f"{GUFF_REWRITES_HISTORY_NAME} free cast requires its current resolving stack item"
        )

    card = sink._resolve_object(intent.actor, intent.card_ref, zones={"exile"})
    if (
        card is None
        or card.zone != "exile"
        or card.logical_object_id != intent.expected_logical_object_id
    ):
        return {"cast": False, "reason": "card_missing"}

    pairs = free_cast_pairs_for_exile(sink, intent.actor, card)
    if not pairs:
        return {"cast": False, "reason": "not_castable"}

    _public, option, target_card = pairs[0]
    original_logical = target_card.logical_object_id
    response: dict[str, Any] = {
        "card": target_card.ref,
        "cost_option": option["id"],
        "auto_pay": True,
        "from": "exile",
    }
    for field in ("face", "cast_method"):
        if option.get(field) is not None:
            response[field] = option[field]

    commit_resolving_cast(
        sink,
        actor=intent.actor,
        response=response,
        origin="exile",
        payment_id=f"{intent.stack_ref}:guff-rewrites-history:{original_logical}",
        force_without_mana_cost=True,
    )
    return {"cast": True, "card": target_card.ref, "name": target_card.printed_name}


# ---------------------------------------------------------------------------
# Harsh Mercy intent & executor
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class HarshMercyDestroyIntent:
    actor: str
    stack_ref: str
    chosen_types: tuple[tuple[str, str], ...]  # (seat, canonical_creature_type)
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Harsh Mercy destroy intent requires nonempty identities")
        for row in self.chosen_types:
            if (
                not isinstance(row, tuple)
                or len(row) != 2
                or type(row[0]) is not str
                or not row[0]
                or type(row[1]) is not str
                or row[1].casefold() not in CREATURE_SUBTYPES
            ):
                raise SemanticNodeError(f"Harsh Mercy chosen creature type entry is invalid: {row!r}")


def execute_harsh_mercy_destroy_intent(
    sink: Any,
    intent: HarshMercyDestroyIntent,
) -> dict[str, Any]:
    """Destroy all creatures that aren't of a chosen creature type. They can't be regenerated."""
    from .. import destruction

    _require_resolving_item(sink, intent.stack_ref, intent.actor, HARSH_MERCY_NAME)

    chosen_set = {ctype.casefold() for _seat, ctype in intent.chosen_types}
    to_destroy: list[str] = []
    for card in sink.state.cards.values():
        if card.zone != "battlefield" or getattr(card, "phased_out", False):
            continue
        types_lower, subtypes_lower = _effective_type_info(sink, card)
        if "creature" not in types_lower:
            continue
        if subtypes_lower & chosen_set:
            continue
        to_destroy.append(card.ref)

    to_destroy.sort()
    destroyed: Any = ()
    if to_destroy:
        destroyed = destruction.destroy_permanent_refs(
            sink,
            tuple(to_destroy),
            actor=intent.actor,
            reason=intent.reason,
            regeneration_prohibited=True,
        )

    sink._log(
        intent.actor,
        HARSH_MERCY_EVENT,
        f"{HARSH_MERCY_NAME} chose {sorted(chosen_set)} and destroyed {len(to_destroy)} creature(s).",
        {
            "player": intent.actor,
            "chosen_types": {seat: ctype for seat, ctype in intent.chosen_types},
            "destroyed_refs": list(to_destroy),
            "regeneration_prohibited": True,
        },
        importance=2,
    )
    return {
        "chosen_types": tuple(sorted(chosen_set)),
        "destroyed_refs": tuple(to_destroy),
        "result": destroyed,
    }


# ---------------------------------------------------------------------------
# Intent registry dispatch (called from creation_execution.py)
# ---------------------------------------------------------------------------

P2_B3_09_INTENT_TYPES: tuple[type, ...] = (
    GuffRewritesHistoryShuffleExileIntent,
    GuffRewritesHistoryFreeCastIntent,
    HarshMercyDestroyIntent,
)


def execute_p2_b3_09_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, GuffRewritesHistoryShuffleExileIntent):
        return intent.actor, execute_guff_rewrites_history_shuffle_exile_intent(sink, intent)
    if isinstance(intent, GuffRewritesHistoryFreeCastIntent):
        return intent.actor, execute_guff_rewrites_history_free_cast_intent(sink, intent)
    if isinstance(intent, HarshMercyDestroyIntent):
        return intent.actor, execute_harsh_mercy_destroy_intent(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b3_09 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack-effect binder (called from stack_effect_binding.py)
# ---------------------------------------------------------------------------

def bind_p2_b3_09_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Bind P2 Batch 3 ``p2-b3-09`` resolving spell effects with live host state."""
    op = raw_effect.get("op")
    if op not in P2_B3_09_OPS:
        return None
    if item.context.get("currently_resolving") is not True:
        raise ValueError(f"{op} requires a currently resolving stack item")

    if op == GUFF_REWRITES_HISTORY_OP:
        phase = raw_effect.get("_phase")
        # Short-circuit if continuation already bound for this phase.
        if phase == "choose_targets":
            return dict(raw_effect)
        if phase == "cast_exiled":
            if "_exiled_queue" in raw_effect:
                return dict(raw_effect)
            bound = dict(raw_effect)
            raw_queue = item.context.get(GUFF_REWRITES_HISTORY_EXILED_CONTEXT, ()) or ()
            castable_queue: list[FrozenMap] = []
            active = set(host.active_seats)
            for entry in raw_queue:
                if not isinstance(entry, Mapping):
                    continue
                seat = entry.get("player")
                ref = entry.get("ref")
                logical = entry.get("logical_object_id")
                name = str(entry.get("name", ""))
                if not all(type(v) is str and v for v in (seat, ref, logical)):
                    continue
                if seat not in active:
                    continue
                card = host._resolve_object(seat, ref, zones={"exile"})
                if (
                    card is None
                    or card.zone != "exile"
                    or card.logical_object_id != logical
                ):
                    continue
                if free_cast_pairs_for_exile(host, seat, card):
                    castable_queue.append(
                        FrozenMap(
                            {
                                "player": seat,
                                "ref": ref,
                                "logical_object_id": logical,
                                "name": name,
                            }
                        )
                    )
            bound["_exiled_queue"] = tuple(castable_queue)
            return bound
        order = _active_apnap_seats(host)
        bound = dict(raw_effect)
        bound["player"] = item.controller
        bound["_caster"] = item.controller
        bound["_stack_ref"] = item.ref
        bound["_phase"] = "choose_targets"
        bound["_order"] = order
        # Collect any pre-declared legal targets from item.targets (at most one per controller).
        pre_chosen: list[tuple[str, str, str]] = []
        chosen_controllers: set[str] = set()
        for ref in getattr(item, "targets", ()) or ():
            if not isinstance(ref, str) or not ref:
                continue
            card = host._resolve_object(item.controller, ref, zones={"battlefield"})
            if card is None or not is_eligible_guff_permanent(host, card):
                continue
            if card.controller in chosen_controllers:
                continue
            chosen_controllers.add(card.controller)
            pre_chosen.append((card.ref, card.logical_object_id, card.controller))
        bound["_chosen"] = tuple(pre_chosen)
        return bound

    if op == HARSH_MERCY_OP:
        if "_order" in raw_effect:
            return dict(raw_effect)
        order = _active_apnap_seats(host)
        bound = dict(raw_effect)
        bound["player"] = item.controller
        bound["_caster"] = item.controller
        bound["_stack_ref"] = item.ref
        bound["_order"] = order
        bound["_chosen_types"] = ()
        return bound

    return None


__all__ = [
    "CANONICAL_CREATURE_TYPES",
    "GUFF_REWRITES_HISTORY_CAPABILITY",
    "GUFF_REWRITES_HISTORY_EVENT",
    "GUFF_REWRITES_HISTORY_EXILED_CONTEXT",
    "GUFF_REWRITES_HISTORY_HANDLER_ID",
    "GUFF_REWRITES_HISTORY_NAME",
    "GUFF_REWRITES_HISTORY_OP",
    "GUFF_REWRITES_HISTORY_ORACLE_ID",
    "GUFF_REWRITES_HISTORY_TEMPLATE_ID",
    "GuffRewritesHistoryFreeCastIntent",
    "GuffRewritesHistoryShuffleExileIntent",
    "HARSH_MERCY_CAPABILITY",
    "HARSH_MERCY_EVENT",
    "HARSH_MERCY_HANDLER_ID",
    "HARSH_MERCY_NAME",
    "HARSH_MERCY_OP",
    "HARSH_MERCY_ORACLE_ID",
    "HARSH_MERCY_TEMPLATE_ID",
    "HarshMercyDestroyIntent",
    "P2_B3_09_INTENT_TYPES",
    "P2_B3_09_OPS",
    "P2_B3_09_ORACLE_IDS",
    "bind_p2_b3_09_effect",
    "execute_guff_rewrites_history_free_cast_intent",
    "execute_guff_rewrites_history_shuffle_exile_intent",
    "execute_harsh_mercy_destroy_intent",
    "execute_p2_b3_09_intent",
    "free_cast_pairs_for_exile",
    "is_eligible_guff_permanent",
]
