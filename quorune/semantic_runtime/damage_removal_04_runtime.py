"""Consolidated P2 Stage B runtime module: damage_removal_04_runtime.

Bundles: p2_b3_09_runtime, p2_b4_46_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping
from typing import Any, Iterable, Mapping

from ..characteristic_evaluation import type_parts
from ..creature_subtypes import CREATURE_SUBTYPES
from ..replacement.immutable import FrozenMap
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError
from .intents import ShuffleLibraryIntent
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref
from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_457fd0d8 as _card_by_object_id_or_ref
from .semantic_runtime_helpers_01 import shared_on_battlefield_b40dc9a3 as _on_battlefield
from .semantic_runtime_helpers_02 import shared_card_controller_811a1a86 as _card_controller
from .semantic_runtime_helpers_02 import shared_card_owner_fb9a405c as _card_owner
from .semantic_runtime_helpers_01 import shared_ensure_stats_list_e1f1ea9e as _ensure_stats_list
from .semantic_runtime_helpers_01 import shared_ensure_card_annotations_dict_4c40e4e9 as _ensure_card_annotations_dict


# === p2_b3_09_runtime ===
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
        item.context[GUFF_REWRITES_HISTORY_EXILED_CONTEXT] = []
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

    item.context[GUFF_REWRITES_HISTORY_EXILED_CONTEXT] = list(exiled_queue)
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


# === p2_b4_46_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

GIGANTOPLASM_ORACLE_ID = "52fdfe4b-10a7-421d-80ea-f6c39013062b"
GIGANTOPLASM_NAME = "Gigantoplasm"
GIGANTOPLASM_CAPABILITY = "replacement.gigantoplasm.copy_with_x_base_pt"
GIGANTOPLASM_TEMPLATE_ID = "p2-b4-46-gigantoplasm-clone-v1"
GIGANTOPLASM_CLONE_OP = "p2_b4_46_gigantoplasm_clone"
GIGANTOPLASM_CLONE_HANDLER_ID = "choice.p2_b4_46.gigantoplasm_clone.v1"
GIGANTOPLASM_SET_PT_OP = "p2_b4_46_gigantoplasm_set_pt"
GIGANTOPLASM_SET_PT_HANDLER_ID = "choice.p2_b4_46.gigantoplasm_set_pt.v1"
GIGANTOPLASM_CLONED_EVENT = "p2.b4_46.gigantoplasm.cloned"
GIGANTOPLASM_DECLINED_EVENT = "p2.b4_46.gigantoplasm.declined"
GIGANTOPLASM_SET_PT_EVENT = "p2.b4_46.gigantoplasm.base_pt_set"
GIGANTOPLASM_SET_PT_NOOP_EVENT = "p2.b4_46.gigantoplasm.base_pt_noop"
GIGANTOPLASM_COPY_STATS_KEY = "p2_b4_46_gigantoplasm_copies"
GIGANTOPLASM_PT_OVERRIDE_STATS_KEY = "p2_b4_46_gigantoplasm_pt_overrides"
GIGANTOPLASM_ANNOTATION = "p2_b4_46_gigantoplasm"
GIGANTOPLASM_PT_OVERRIDE_ANNOTATION = "p2_b4_46_base_pt_override"
GIGANTOPLASM_X_ABILITY_TEXT = (
    "{X}: This creature has base power and toughness X/X."
)

GRAVE_PERIL_ORACLE_ID = "f5a74cee-6b17-4ed4-bc05-94fac53f87d7"
GRAVE_PERIL_NAME = "Grave Peril"
GRAVE_PERIL_CAPABILITY = "trigger.etb.grave_peril_sacrifice_destroy_nonblack"
GRAVE_PERIL_TEMPLATE_ID = "p2-b4-46-grave-peril-etb-v1"
GRAVE_PERIL_ETB_OP = "p2_b4_46_grave_peril_etb"
GRAVE_PERIL_ETB_HANDLER_ID = "choice.p2_b4_46.grave_peril_etb.v1"
GRAVE_PERIL_RESOLVED_EVENT = "p2.b4_46.grave_peril.resolved"
GRAVE_PERIL_SKIPPED_EVENT = "p2.b4_46.grave_peril.skipped"
GRAVE_PERIL_STATS_KEY = "p2_b4_46_grave_peril_resolutions"

P2_B4_46_ORACLE_IDS: dict[str, str] = {
    GIGANTOPLASM_NAME: GIGANTOPLASM_ORACLE_ID,
    GRAVE_PERIL_NAME: GRAVE_PERIL_ORACLE_ID,
}

P2_B4_46_OPS: frozenset[str] = frozenset(
    {
        GIGANTOPLASM_CLONE_OP,
        GIGANTOPLASM_SET_PT_OP,
        GRAVE_PERIL_ETB_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------















def _lookup_card_record(host_or_query: Any, card: Any) -> Any | None:
    db = getattr(host_or_query, "db", None) or getattr(host_or_query, "card_db", None)
    if db is None:
        return None
    oracle_id = str(getattr(card, "oracle_id", "") or "")
    name = str(getattr(card, "printed_name", "") or getattr(card, "name", "") or "")
    for fn_name, arg in (("by_oracle_id", oracle_id), ("get_by_oracle_id", oracle_id), ("by_name", name), ("get", name)):
        if not arg:
            continue
        fn = getattr(db, fn_name, None)
        if callable(fn):
            try:
                rec = fn(arg)
                if rec is not None:
                    return rec
            except Exception:
                continue
    return None






def _emit_event(sink: Any, event_type: str, payload: dict[str, Any]) -> None:
    emit = getattr(sink, "emit_event", None) or getattr(sink, "record_event", None)
    if callable(emit):
        try:
            emit(event_type, payload)
            return
        except TypeError:
            pass
    state = _resolve_state(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        try:
            from ..model import GameEvent

            events.append(GameEvent(kind=event_type, payload=payload))
            return
        except Exception:
            pass
        events.append({"kind": event_type, "type": event_type, "payload": payload})


def _move_card(sink: Any, object_id: str, dest: str, *, controller: str | None = None, reason: str = "") -> bool:
    state = _resolve_state(sink)
    card = (getattr(state, "cards", None) or {}).get(object_id)
    if card is None:
        return False
    prev_zone = str(getattr(card, "zone", "") or "").lower()
    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        try:
            if controller is not None:
                move_fn(object_id, dest, controller=controller, reason=reason)
            else:
                move_fn(object_id, dest, reason=reason)
            return str(getattr(card, "zone", "") or "").lower() == dest.lower()
        except TypeError:
            try:
                if controller is not None:
                    move_fn(object_id, dest, controller=controller)
                else:
                    move_fn(object_id, dest)
                return str(getattr(card, "zone", "") or "").lower() == dest.lower()
            except Exception:
                pass
    engine = getattr(sink, "engine", None)
    if engine is not None:
        eng_move = getattr(engine, "move_card", None)
        if callable(eng_move):
            try:
                eng_move(object_id, dest, controller=controller)
                return str(getattr(card, "zone", "") or "").lower() == dest.lower()
            except Exception:
                pass
    if prev_zone == dest.lower():
        return False
    setattr(card, "zone", dest.lower())
    if controller is not None:
        setattr(card, "controller", controller)
    return True


def _next_timestamp(state: Any) -> int:
    seq = int(getattr(state, "_p2_b4_46_ts", 0) or 0) + 1
    try:
        setattr(state, "_p2_b4_46_ts", seq)
    except Exception:
        pass
    return seq


def _card_type_line(host_or_query: Any, card: Any) -> str:
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping):
        copied = anns.get("copied_characteristics")
        if isinstance(copied, Mapping) and copied.get("type_line"):
            return str(copied["type_line"])
        if anns.get("type_line"):
            return str(anns["type_line"])
    tl = getattr(card, "type_line", None)
    if tl:
        return str(tl)
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None and getattr(rec, "type_line", None):
        return str(rec.type_line)
    return ""


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "creature" in type_parts(tl)[0]:
        return True
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping):
        if anns.get("is_creature") is True:
            return True
    return False


def _card_colors(host_or_query: Any, card: Any) -> tuple[str, ...]:
    """Return normalized uppercase color letters (W/U/B/R/G) for ``card``."""
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping):
        copied = anns.get("copied_characteristics")
        if isinstance(copied, Mapping) and copied.get("colors") is not None:
            return tuple(str(c).upper() for c in copied["colors"] if str(c).strip())
        if anns.get("colors") is not None:
            raw = anns["colors"]
            if isinstance(raw, (list, tuple, set, frozenset)):
                return tuple(str(c).upper() for c in raw if str(c).strip())
            if isinstance(raw, str) and raw.strip():
                return tuple(ch for ch in raw.upper() if ch in "WUBRG")
    raw_colors = getattr(card, "colors", None)
    if raw_colors is not None:
        if isinstance(raw_colors, (list, tuple, set, frozenset)):
            return tuple(str(c).upper() for c in raw_colors if str(c).strip())
        if isinstance(raw_colors, str) and raw_colors.strip():
            return tuple(ch for ch in raw_colors.upper() if ch in "WUBRG")
    mana_cost = str(getattr(card, "mana_cost", "") or "")
    if not mana_cost and isinstance(anns, Mapping):
        mana_cost = str(anns.get("mana_cost") or "")
    if not mana_cost:
        rec = _lookup_card_record(host_or_query, card)
        if rec is not None:
            rec_colors = getattr(rec, "colors", None)
            if isinstance(rec_colors, (list, tuple, set, frozenset)) and rec_colors:
                return tuple(str(c).upper() for c in rec_colors if str(c).strip())
            mana_cost = str(getattr(rec, "mana_cost", "") or "")
    found: list[str] = []
    for ch in mana_cost.upper():
        if ch in "WUBRG" and ch not in found:
            found.append(ch)
    return tuple(found)


def _is_black_card(host_or_query: Any, card: Any) -> bool:
    return "B" in _card_colors(host_or_query, card)


def _is_indestructible(host_or_query: Any, card: Any) -> bool:
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping):
        if anns.get("indestructible") is True:
            return True
        kws = anns.get("keywords")
        if isinstance(kws, (list, tuple, set, frozenset)):
            if any(str(k).lower() == "indestructible" for k in kws):
                return True
    kws_attr = getattr(card, "keywords", None)
    if isinstance(kws_attr, (list, tuple, set, frozenset)):
        if any(str(k).lower() == "indestructible" for k in kws_attr):
            return True
    return False


def _parse_int_stat(raw: Any, default: int = 0) -> int:
    if raw is None:
        return default
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    s = str(raw).strip()
    if s.lstrip("-").isdigit():
        return int(s)
    return default


def _build_copiable_profile(host_or_query: Any, target: Any) -> dict[str, Any]:
    """Snapshot copiable values of ``target`` (CR 707.2).

    If ``target`` is already copying something (e.g., another Gigantoplasm),
    copies those copiable values plus any abilities gained as part of that
    copy process, NOT non-copiable Layer 7b base P/T overrides, counters,
    or tapped state.
    """
    anns = getattr(target, "annotations", None)
    existing_copy = anns.get("copied_characteristics") if isinstance(anns, Mapping) else None
    if isinstance(existing_copy, Mapping):
        profile = dict(existing_copy)
        existing_abilities = list(profile.get("gained_abilities") or ())
        if GIGANTOPLASM_X_ABILITY_TEXT not in existing_abilities:
            existing_abilities.append(GIGANTOPLASM_X_ABILITY_TEXT)
        profile["gained_abilities"] = tuple(existing_abilities)
        profile["has_gigantoplasm_x_ability"] = True
        profile["is_token"] = False
        return profile

    rec = _lookup_card_record(host_or_query, target)
    name = str(
        getattr(target, "printed_name", None)
        or getattr(target, "name", None)
        or (getattr(rec, "name", None) if rec is not None else "")
        or ""
    )
    mana_cost = str(
        getattr(target, "mana_cost", None)
        or (anns.get("mana_cost") if isinstance(anns, Mapping) else None)
        or (getattr(rec, "mana_cost", None) if rec is not None else "")
        or ""
    )
    type_line = _card_type_line(host_or_query, target)
    power = (
        getattr(target, "power", None)
        if getattr(target, "power", None) is not None
        else (
            anns.get("power")
            if isinstance(anns, Mapping) and anns.get("power") is not None
            else (getattr(rec, "power", None) if rec is not None else None)
        )
    )
    toughness = (
        getattr(target, "toughness", None)
        if getattr(target, "toughness", None) is not None
        else (
            anns.get("toughness")
            if isinstance(anns, Mapping) and anns.get("toughness") is not None
            else (getattr(rec, "toughness", None) if rec is not None else None)
        )
    )
    oracle_text = str(
        getattr(target, "oracle_text", None)
        or (anns.get("oracle_text") if isinstance(anns, Mapping) else None)
        or (getattr(rec, "oracle_text", None) if rec is not None else "")
        or ""
    )
    colors = _card_colors(host_or_query, target)
    return {
        "name": name,
        "mana_cost": mana_cost,
        "type_line": type_line,
        "power": str(power) if power is not None else None,
        "toughness": str(toughness) if toughness is not None else None,
        "oracle_text": oracle_text,
        "colors": colors,
        "gained_abilities": (GIGANTOPLASM_X_ABILITY_TEXT,),
        "has_gigantoplasm_x_ability": True,
        "is_token": False,
    }


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_copy_targets_for_gigantoplasm(
    host_or_query: Any,
    source_ref: str = "",
) -> tuple[str, ...]:
    """Return refs of all creatures currently on the battlefield excluding
    Gigantoplasm itself (non-targeting replacement effect, CR 707.5).
    """
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref or ref == source_ref:
            continue
        if _is_creature_card(host_or_query, card):
            refs.append(ref)
    return tuple(refs)


def gigantoplasm_copied_profile(
    host_or_query: Any,
    gigantoplasm_ref_or_id: str,
) -> dict[str, Any] | None:
    """Return the active copiable profile for a Gigantoplasm on the battlefield."""
    state = _resolve_state(host_or_query)
    card = _card_by_object_id_or_ref(state, gigantoplasm_ref_or_id)
    if card is None or not _on_battlefield(card):
        return None
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping):
        copied = anns.get("copied_characteristics")
        if isinstance(copied, Mapping):
            return dict(copied)
    return None


def gigantoplasm_effective_base_pt(
    host_or_query: Any,
    gigantoplasm_ref_or_id: str,
) -> tuple[int, int] | None:
    """Return Gigantoplasm's effective base (power, toughness).

    Applies any non-copiable Layer 7b base P/T override from its activated
    ability ONLY while the permanent is a creature (ruling 2015-11-04).
    """
    state = _resolve_state(host_or_query)
    card = _card_by_object_id_or_ref(state, gigantoplasm_ref_or_id)
    if card is None or not _on_battlefield(card):
        return None
    if not _is_creature_card(host_or_query, card):
        return None
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping):
        override = anns.get(GIGANTOPLASM_PT_OVERRIDE_ANNOTATION)
        if isinstance(override, Mapping) and override.get("x_value") is not None:
            x = int(override["x_value"])
            return (x, x)
        copied = anns.get("copied_characteristics")
        if isinstance(copied, Mapping):
            return (
                _parse_int_stat(copied.get("power"), 0),
                _parse_int_stat(copied.get("toughness"), 0),
            )
    return (
        _parse_int_stat(getattr(card, "power", None), 0),
        _parse_int_stat(getattr(card, "toughness", None), 0),
    )


def grave_peril_should_trigger(
    host_or_query: Any,
    entering_card_ref_or_id: str,
) -> bool:
    """Return True iff the entering permanent is a nonblack creature."""
    state = _resolve_state(host_or_query)
    card = _card_by_object_id_or_ref(state, entering_card_ref_or_id)
    if card is None:
        return False
    if not _is_creature_card(host_or_query, card):
        return False
    return not _is_black_card(host_or_query, card)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GigantoplasmCloneIntent:
    controller: str
    source_ref: str
    source_object_id: str
    chosen_ref: str | None = None
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class GigantoplasmSetPtIntent:
    controller: str
    source_ref: str
    source_object_id: str
    x_value: int = 0
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class GravePerilEtbIntent:
    controller: str
    source_ref: str
    source_object_id: str
    entering_ref: str
    entering_object_id: str
    turn_sequence: int = 0


P2_B4_46_INTENT_TYPES = (
    GigantoplasmCloneIntent,
    GigantoplasmSetPtIntent,
    GravePerilEtbIntent,
)


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def _execute_gigantoplasm_clone(sink: Any, intent: GigantoplasmCloneIntent) -> dict[str, Any]:
    state = _resolve_state(sink)
    source = _card_by_object_id_or_ref(state, intent.source_object_id or intent.source_ref)
    if source is None:
        return {"status": "missing_source", "copied": False}

    if not intent.chosen_ref:
        _emit_event(
            sink,
            GIGANTOPLASM_DECLINED_EVENT,
            {
                "controller": intent.controller,
                "source_object_id": str(getattr(source, "object_id", "")),
                "source_ref": str(getattr(source, "ref", "")),
                "turn_sequence": intent.turn_sequence or _current_turn_sequence(sink),
            },
        )
        return {"status": "declined", "copied": False}

    target = _card_by_ref(state, intent.chosen_ref)
    if target is None or not _on_battlefield(target) or not _is_creature_card(sink, target):
        _emit_event(
            sink,
            GIGANTOPLASM_DECLINED_EVENT,
            {
                "controller": intent.controller,
                "source_object_id": str(getattr(source, "object_id", "")),
                "source_ref": str(getattr(source, "ref", "")),
                "reason": "invalid_target",
                "turn_sequence": intent.turn_sequence or _current_turn_sequence(sink),
            },
        )
        return {"status": "invalid_target", "copied": False}

    if str(getattr(target, "ref", "")) == str(getattr(source, "ref", "")):
        return {"status": "self_copy_disallowed", "copied": False}

    profile = _build_copiable_profile(sink, target)
    anns = _ensure_card_annotations_dict(source)
    anns["copied_characteristics"] = profile
    anns[GIGANTOPLASM_ANNOTATION] = {
        "copied_object_id": str(getattr(target, "object_id", "")),
        "copied_ref": str(getattr(target, "ref", "")),
        "copied_name": profile["name"],
        "has_gigantoplasm_x_ability": True,
        "x_ability_text": GIGANTOPLASM_X_ABILITY_TEXT,
    }
    anns.pop(GIGANTOPLASM_PT_OVERRIDE_ANNOTATION, None)

    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        records = _ensure_stats_list(pstate, GIGANTOPLASM_COPY_STATS_KEY)
        records.append(
            {
                "source_object_id": str(getattr(source, "object_id", "")),
                "source_ref": str(getattr(source, "ref", "")),
                "controller": intent.controller,
                "copied_object_id": str(getattr(target, "object_id", "")),
                "copied_ref": str(getattr(target, "ref", "")),
                "copied_name": profile["name"],
                "turn_sequence": intent.turn_sequence or _current_turn_sequence(sink),
            }
        )

    payload = {
        "controller": intent.controller,
        "source_object_id": str(getattr(source, "object_id", "")),
        "source_ref": str(getattr(source, "ref", "")),
        "copied_object_id": str(getattr(target, "object_id", "")),
        "copied_ref": str(getattr(target, "ref", "")),
        "copied_name": profile["name"],
        "copied_type_line": profile["type_line"],
        "copied_power": profile["power"],
        "copied_toughness": profile["toughness"],
        "has_gigantoplasm_x_ability": True,
        "turn_sequence": intent.turn_sequence or _current_turn_sequence(sink),
    }
    _emit_event(sink, GIGANTOPLASM_CLONED_EVENT, payload)
    return {"status": "cloned", "copied": True, **payload}


def _execute_gigantoplasm_set_pt(sink: Any, intent: GigantoplasmSetPtIntent) -> dict[str, Any]:
    state = _resolve_state(sink)
    source = _card_by_object_id_or_ref(state, intent.source_object_id or intent.source_ref)
    if source is None or not _on_battlefield(source):
        return {"status": "missing_source", "applied": False}

    # CR 400.7 guard: match object_id if explicitly provided.
    if intent.source_object_id and str(getattr(source, "object_id", "")) != intent.source_object_id:
        return {"status": "object_changed", "applied": False}

    if not _is_creature_card(sink, source):
        payload = {
            "controller": intent.controller,
            "source_object_id": str(getattr(source, "object_id", "")),
            "source_ref": str(getattr(source, "ref", "")),
            "x_value": max(0, int(intent.x_value)),
            "reason": "not_a_creature",
            "turn_sequence": intent.turn_sequence or _current_turn_sequence(sink),
        }
        _emit_event(sink, GIGANTOPLASM_SET_PT_NOOP_EVENT, payload)
        return {"status": "noop_not_creature", "applied": False, **payload}

    x = max(0, int(intent.x_value))
    ts = _next_timestamp(state)
    anns = _ensure_card_annotations_dict(source)
    anns[GIGANTOPLASM_PT_OVERRIDE_ANNOTATION] = {
        "x_value": x,
        "power": x,
        "toughness": x,
        "timestamp": ts,
        "copiable": False,
    }

    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        records = _ensure_stats_list(pstate, GIGANTOPLASM_PT_OVERRIDE_STATS_KEY)
        records.append(
            {
                "source_object_id": str(getattr(source, "object_id", "")),
                "source_ref": str(getattr(source, "ref", "")),
                "controller": intent.controller,
                "x_value": x,
                "timestamp": ts,
                "copiable": False,
                "turn_sequence": intent.turn_sequence or _current_turn_sequence(sink),
            }
        )

    payload = {
        "controller": intent.controller,
        "source_object_id": str(getattr(source, "object_id", "")),
        "source_ref": str(getattr(source, "ref", "")),
        "x_value": x,
        "power": x,
        "toughness": x,
        "timestamp": ts,
        "turn_sequence": intent.turn_sequence or _current_turn_sequence(sink),
    }
    _emit_event(sink, GIGANTOPLASM_SET_PT_EVENT, payload)
    return {"status": "applied", "applied": True, **payload}


def _execute_grave_peril_etb(sink: Any, intent: GravePerilEtbIntent) -> dict[str, Any]:
    state = _resolve_state(sink)
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)
    source = _card_by_object_id_or_ref(state, intent.source_object_id or intent.source_ref)

    # CR 400.7: Grave Peril must still be on the battlefield under its controller.
    if (
        source is None
        or not _on_battlefield(source)
        or (intent.source_object_id and str(getattr(source, "object_id", "")) != intent.source_object_id)
        or _card_controller(source) != intent.controller
    ):
        payload = {
            "controller": intent.controller,
            "source_object_id": intent.source_object_id,
            "source_ref": intent.source_ref,
            "entering_object_id": intent.entering_object_id,
            "entering_ref": intent.entering_ref,
            "sacrificed": False,
            "destroyed": False,
            "reason": "source_left_battlefield",
            "turn_sequence": turn_seq,
        }
        _emit_event(sink, GRAVE_PERIL_SKIPPED_EVENT, payload)
        return {"status": "skipped", **payload}

    source_oid = str(getattr(source, "object_id", ""))
    sacrificed = _move_card(sink, source_oid, "graveyard", controller=_card_owner(source), reason="sacrifice")
    destroyed = False
    destroy_reason = "not_sacrificed"

    if sacrificed:
        entering = _card_by_object_id_or_ref(state, intent.entering_object_id or intent.entering_ref)
        if entering is None or not _on_battlefield(entering):
            destroy_reason = "creature_left_battlefield"
        elif intent.entering_object_id and str(getattr(entering, "object_id", "")) != intent.entering_object_id:
            destroy_reason = "creature_object_changed"
        elif _is_indestructible(sink, entering):
            destroy_reason = "indestructible"
        else:
            entering_oid = str(getattr(entering, "object_id", ""))
            destroyed = _move_card(
                sink,
                entering_oid,
                "graveyard",
                controller=_card_owner(entering),
                reason="destroy",
            )
            destroy_reason = "destroyed" if destroyed else "destroy_failed"

    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        records = _ensure_stats_list(pstate, GRAVE_PERIL_STATS_KEY)
        records.append(
            {
                "source_object_id": source_oid,
                "source_ref": str(getattr(source, "ref", "")),
                "entering_object_id": intent.entering_object_id,
                "entering_ref": intent.entering_ref,
                "sacrificed": sacrificed,
                "destroyed": destroyed,
                "destroy_reason": destroy_reason,
                "turn_sequence": turn_seq,
            }
        )

    payload = {
        "controller": intent.controller,
        "source_object_id": source_oid,
        "source_ref": str(getattr(source, "ref", "")),
        "entering_object_id": intent.entering_object_id,
        "entering_ref": intent.entering_ref,
        "sacrificed": sacrificed,
        "destroyed": destroyed,
        "destroy_reason": destroy_reason,
        "turn_sequence": turn_seq,
    }
    _emit_event(sink, GRAVE_PERIL_RESOLVED_EVENT, payload)
    return {"status": "resolved", **payload}


def execute_p2_b4_46_intent(sink: Any, intent: Any) -> dict[str, Any]:
    if isinstance(intent, GigantoplasmCloneIntent):
        return _execute_gigantoplasm_clone(sink, intent)
    if isinstance(intent, GigantoplasmSetPtIntent):
        return _execute_gigantoplasm_set_pt(sink, intent)
    if isinstance(intent, GravePerilEtbIntent):
        return _execute_grave_peril_etb(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_46 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b4_46_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_46_OPS:
        return None
    controller = str(raw_effect.get("player") or getattr(item, "controller", "") or "")
    if controller == "$controller":
        controller = str(getattr(item, "controller", "") or "")
    source_oid = str(raw_effect.get("_source_object_id") or getattr(item, "source_object_id", "") or "")
    source_ref = str(raw_effect.get("_source_ref") or "")
    if not source_ref and source_oid:
        card = _card_by_object_id_or_ref(host, source_oid)
        if card is not None:
            source_ref = str(getattr(card, "ref", "") or "")
    bound = dict(raw_effect)
    bound["player"] = controller
    bound["_source_object_id"] = source_oid
    bound["_source_ref"] = source_ref
    ctx = getattr(item, "context", None)
    if isinstance(ctx, Mapping):
        for key in ("chosen_ref", "selected_ref", "x_value", "entering_ref", "entering_object_id"):
            if key in ctx and key not in bound:
                bound[key] = ctx[key]
    return bound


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
    "GIGANTOPLASM_ORACLE_ID",
    "GIGANTOPLASM_NAME",
    "GIGANTOPLASM_CAPABILITY",
    "GIGANTOPLASM_TEMPLATE_ID",
    "GIGANTOPLASM_CLONE_OP",
    "GIGANTOPLASM_CLONE_HANDLER_ID",
    "GIGANTOPLASM_SET_PT_OP",
    "GIGANTOPLASM_SET_PT_HANDLER_ID",
    "GIGANTOPLASM_CLONED_EVENT",
    "GIGANTOPLASM_DECLINED_EVENT",
    "GIGANTOPLASM_SET_PT_EVENT",
    "GIGANTOPLASM_SET_PT_NOOP_EVENT",
    "GIGANTOPLASM_COPY_STATS_KEY",
    "GIGANTOPLASM_PT_OVERRIDE_STATS_KEY",
    "GIGANTOPLASM_ANNOTATION",
    "GIGANTOPLASM_PT_OVERRIDE_ANNOTATION",
    "GIGANTOPLASM_X_ABILITY_TEXT",
    "GRAVE_PERIL_ORACLE_ID",
    "GRAVE_PERIL_NAME",
    "GRAVE_PERIL_CAPABILITY",
    "GRAVE_PERIL_TEMPLATE_ID",
    "GRAVE_PERIL_ETB_OP",
    "GRAVE_PERIL_ETB_HANDLER_ID",
    "GRAVE_PERIL_RESOLVED_EVENT",
    "GRAVE_PERIL_SKIPPED_EVENT",
    "GRAVE_PERIL_STATS_KEY",
    "P2_B4_46_ORACLE_IDS",
    "P2_B4_46_OPS",
    "P2_B4_46_INTENT_TYPES",
    "GigantoplasmCloneIntent",
    "GigantoplasmSetPtIntent",
    "GravePerilEtbIntent",
    "legal_copy_targets_for_gigantoplasm",
    "gigantoplasm_copied_profile",
    "gigantoplasm_effective_base_pt",
    "grave_peril_should_trigger",
    "execute_p2_b4_46_intent",
    "bind_p2_b4_46_effect",
]
