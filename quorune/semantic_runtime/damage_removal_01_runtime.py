"""Consolidated P2 Stage B runtime module: damage_removal_01_runtime.

Bundles: p2_b2_13_runtime, p2_b4_08_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping
import hashlib
import random

from ..replacement.immutable import FrozenMap, thaw_value
from ..rules.p2_common import mana_value_from_cost
from .context import SemanticNodeError
from ..characteristic_evaluation import type_parts
from ..continuous_effect_model import ContinuousEffectDuration, ContinuousOperation, Layer
from ..continuous_effect_state import (
    create_resolution_continuous_effect,
    resolution_effect_source,
)
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_card_by_ref_ed11a9b8 as _card_by_ref


# === p2_b2_13_runtime ===
# ---------------------------------------------------------------------------
# Constants & metadata
# ---------------------------------------------------------------------------

ENSNARED_MARA_NAME = "Ensnared by the Mara"
ENSNARED_MARA_ORACLE_ID = "16090270-0ac5-404c-b0c8-a6c8a4b508a4"
ENSNARED_MARA_TEMPLATE_ID = "p2-b2-13-ensnared-by-the-mara-v1"
ENSNARED_MARA_CAPABILITY = "spell.villainous_choice.ensnared_by_the_mara"
ENSNARED_MARA_CHOICE_OP = "p2_b2_13_ensnared_mara_choice"
ENSNARED_MARA_CAST_OP = "p2_b2_13_ensnared_mara_cast"
ENSNARED_MARA_CHOICE_HANDLER_ID = "choice.p2-b2-13.ensnared-mara-villainous.v1"
ENSNARED_MARA_CAST_HANDLER_ID = "choice.p2-b2-13.ensnared-mara-cast.v1"
ENSNARED_MARA_EXILED_CONTEXT = "_p2_b2_13_mara_exiled"
ENSNARED_MARA_RUNTIME_DEPS: tuple[str, ...] = (
    "damage.amount.positive",
    "damage.result.player_life",
    "zone.change.destination_replacement",
)

GREAT_INTELLIGENCE_NAME = "Great Intelligence's Plan"
GREAT_INTELLIGENCE_ORACLE_ID = "cb9abc41-07f8-4a06-b7b9-9dd6be526e42"
GREAT_INTELLIGENCE_TEMPLATE_ID = "p2-b2-13-great-intelligences-plan-v1"
GREAT_INTELLIGENCE_CAPABILITY = "spell.villainous_choice.great_intelligences_plan"
GREAT_INTELLIGENCE_CHOICE_OP = "p2_b2_13_great_intelligence_choice"
GREAT_INTELLIGENCE_DISCARD_OP = "p2_b2_13_great_intelligence_discard"
GREAT_INTELLIGENCE_HAND_CAST_OP = "p2_b2_13_great_intelligence_hand_cast"
GREAT_INTELLIGENCE_CHOICE_HANDLER_ID = "choice.p2-b2-13.great-intelligence-villainous.v1"
GREAT_INTELLIGENCE_DISCARD_HANDLER_ID = "choice.p2-b2-13.great-intelligence-discard.v1"
GREAT_INTELLIGENCE_HAND_CAST_HANDLER_ID = "choice.p2-b2-13.great-intelligence-hand-cast.v1"
GREAT_INTELLIGENCE_RUNTIME_DEPS: tuple[str, ...] = (
    "zone.draw.library_to_hand",
    "choice.affected_player.fixed_discard",
    "casting.resolution.fixed_bounded_hand",
    "target.revalidate_resolution",
)

HUNTED_FAMILY_NAME = "Hunted by The Family"
HUNTED_FAMILY_ORACLE_ID = "7d178f1c-faf7-4efd-87a6-201a40c55ec8"
HUNTED_FAMILY_TEMPLATE_ID = "p2-b2-13-hunted-by-the-family-v1"
HUNTED_FAMILY_CAPABILITY = "spell.villainous_choice.hunted_by_the_family"
HUNTED_FAMILY_CHOICE_OP = "p2_b2_13_hunted_by_the_family_choice"
HUNTED_FAMILY_CHOICE_HANDLER_ID = "choice.p2-b2-13.hunted-by-the-family-villainous.v1"
HUNTED_FAMILY_RUNTIME_DEPS: tuple[str, ...] = (
    "continuous.characteristics.fixed_public_state",
    "token.creation.fixed_definition",
    "target.revalidate_resolution",
    "target.permanent.characteristic_predicate",
)

P2_B2_13_CAPABILITIES: tuple[str, ...] = (
    ENSNARED_MARA_CAPABILITY,
    GREAT_INTELLIGENCE_CAPABILITY,
    HUNTED_FAMILY_CAPABILITY,
)

P2_B2_13_OPS: frozenset[str] = frozenset({
    ENSNARED_MARA_CHOICE_OP,
    ENSNARED_MARA_CAST_OP,
    GREAT_INTELLIGENCE_CHOICE_OP,
    GREAT_INTELLIGENCE_DISCARD_OP,
    GREAT_INTELLIGENCE_HAND_CAST_OP,
    HUNTED_FAMILY_CHOICE_OP,
})


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _require_resolving_item(sink: Any, stack_ref: str, actor: str, label: str) -> Any:
    item = next(
        (
            entry
            for entry in reversed(sink.state.stack)
            if entry.ref == stack_ref
            and entry.controller == actor
            and entry.context.get("currently_resolving") is True
        ),
        None,
    )
    if item is None:
        raise SemanticNodeError(f"{label} requires its current resolving stack item")
    return item


def _card_is_land(host: Any, card: Any) -> bool:
    card_types, _subtypes, _supertypes = host._effective_type_parts(card)
    return "land" in card_types


def _card_mana_value(host: Any, card: Any) -> int:
    data = host._effective_card_data(card)
    raw_cost = data.get("mana_cost")
    if isinstance(raw_cost, str) and raw_cost.strip():
        return mana_value_from_cost(raw_cost, hybrid_max=True)
    raw_mv = data.get("mana_value")
    if type(raw_mv) is int:
        return max(0, raw_mv)
    if type(raw_mv) is float:
        return max(0, int(raw_mv))
    return 0


def _spell_damage_source_snapshot(host: Any, item: Any, fallback_name: str) -> Any:
    from ..damage_source import DamageSourceSnapshot

    src_card = host.state.cards.get(item.source_object_id) if item.source_object_id else None
    if src_card is not None:
        data = host._effective_card_data(src_card)
        card_types, subtypes, supertypes = host._effective_type_parts(src_card)
        return DamageSourceSnapshot(
            ref=src_card.ref,
            object_id=src_card.object_id,
            logical_object_id=src_card.logical_object_id,
            controller=item.controller,
            owner=src_card.owner,
            zone=src_card.zone,
            oracle_id=src_card.oracle_id,
            types=tuple(card_types),
            subtypes=tuple(subtypes),
            supertypes=tuple(supertypes),
            colors=tuple(str(c) for c in (data.get("colors") or ())),
            keywords=tuple(str(k) for k in (data.get("keywords") or ())),
            mana_value=float(data.get("mana_value") or 0),
            name=str(data.get("name") or src_card.printed_name or fallback_name),
        )
    return DamageSourceSnapshot(
        ref=item.ref,
        object_id=item.source_object_id or item.ref,
        logical_object_id=item.context.get("source_logical_object_id") or item.ref,
        controller=item.controller,
        owner=item.controller,
        zone="stack",
        types=("sorcery",),
        colors=("R",),
        mana_value=4.0,
        name=fallback_name,
    )


def _free_cast_pairs(host: Any, actor: str, card: Any, *, origin: str, id_prefix: str) -> tuple[Any, ...]:
    from ..rules.option_pairs_common import fingerprinted_cast_option_pairs

    return fingerprinted_cast_option_pairs(
        host,
        actor,
        card,
        origin=origin,
        id_prefix=id_prefix,
        resolving_payment="free",
        method_filter=lambda method, _face: method is None or (origin == "hand" and method == "fuse"),
        include_card_ref_in_id=True,
        label_from_offer=False,
    )


def _commit_selected_free_cast(
    sink: Any,
    *,
    actor: str,
    stack_ref: str,
    card_ref: str,
    expected_logical_object_id: str,
    origin: str,
    id_prefix: str,
    payment_tag: str,
) -> dict[str, Any]:
    from ..rules.resolving_cast_payments import commit_resolving_cast

    card = sink._resolve_object(actor, card_ref, zones={origin})
    if card is None or card.zone != origin or card.logical_object_id != expected_logical_object_id:
        return {"cast": False, "reason": "card_missing"}
    if origin == "hand" and card.owner != actor:
        return {"cast": False, "reason": "wrong_owner"}
    pairs = _free_cast_pairs(sink, actor, card, origin=origin, id_prefix=id_prefix)
    if not pairs:
        return {"cast": False, "reason": "not_castable"}
    _public, option, target_card = pairs[0]
    original_logical = target_card.logical_object_id
    response: dict[str, Any] = {
        "card": target_card.ref,
        "cost_option": option["id"],
        "auto_pay": True,
        "from": origin,
    }
    for field in ("face", "cast_method"):
        if option.get(field) is not None:
            response[field] = option[field]
    commit_resolving_cast(
        sink,
        actor=actor,
        response=response,
        origin=origin,
        payment_id=f"{stack_ref}:{payment_tag}:{original_logical}",
        force_without_mana_cost=True,
    )
    return {"cast": True, "card": target_card.ref, "name": target_card.printed_name}


# ---------------------------------------------------------------------------
# Stack-effect binders (called from stack_effect_binding.py)
# ---------------------------------------------------------------------------

def bind_p2_b2_13_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    """Bind P2 Bundle ``p2-b2-13`` resolving spell effects with live host state."""
    op = raw_effect.get("op")
    if op not in P2_B2_13_OPS:
        return None
    if item.context.get("currently_resolving") is not True:
        raise ValueError(f"{op} requires a currently resolving stack item")

    if op == ENSNARED_MARA_CHOICE_OP:
        if "order" in raw_effect:
            return dict(raw_effect)
        bound = dict(raw_effect)
        bound["player"] = item.controller
        bound["stack_ref"] = item.ref
        return bound

    if op == ENSNARED_MARA_CAST_OP:
        opponent = raw_effect.get("opponent")
        exiled_info = item.context.get(ENSNARED_MARA_EXILED_CONTEXT)
        castable_ref: str | None = None
        castable_logical: str | None = None
        castable_name: str | None = None
        if isinstance(exiled_info, Mapping) and exiled_info.get("opponent") == opponent:
            ref = exiled_info.get("ref")
            logical = exiled_info.get("logical_object_id")
            if type(ref) is str and type(logical) is str and ref and logical:
                card = host._resolve_object(item.controller, ref, zones={"exile"})
                if card is not None and card.zone == "exile" and card.logical_object_id == logical:
                    pairs = _free_cast_pairs(
                        host, item.controller, card, origin="exile", id_prefix="p2-b2-13-mara"
                    )
                    if pairs:
                        castable_ref = card.ref
                        castable_logical = card.logical_object_id
                        castable_name = card.printed_name
        bound = dict(raw_effect)
        bound["player"] = item.controller
        bound["stack_ref"] = item.ref
        bound["_card_ref"] = castable_ref
        bound["_logical_object_id"] = castable_logical
        bound["_card_name"] = castable_name
        return bound

    if op == GREAT_INTELLIGENCE_CHOICE_OP:
        if "started" in raw_effect:
            return dict(raw_effect)
        target_opp = item.targets[0] if item.targets else None
        if target_opp is not None and not isinstance(target_opp, str):
            raise ValueError("Great Intelligence's Plan target must be a player seat string")
        bound = dict(raw_effect)
        bound["player"] = item.controller
        bound["opponent"] = target_opp
        bound["stack_ref"] = item.ref
        return bound

    if op == GREAT_INTELLIGENCE_DISCARD_OP:
        return dict(raw_effect)

    if op == GREAT_INTELLIGENCE_HAND_CAST_OP:
        candidates: dict[str, str] = {}
        player_state = host.state.players.get(item.controller)
        if player_state is not None and item.controller in host.active_seats:
            for oid in player_state.zones["hand"]:
                card = host.state.cards.get(oid)
                if card is None or card.zone != "hand" or card.owner != item.controller:
                    continue
                pairs = _free_cast_pairs(
                    host, item.controller, card, origin="hand", id_prefix="p2-b2-13-gip"
                )
                if pairs:
                    candidates[card.ref] = card.logical_object_id
        bound = dict(raw_effect)
        bound["player"] = item.controller
        bound["stack_ref"] = item.ref
        bound["_candidates"] = FrozenMap(candidates)
        return bound

    if op == HUNTED_FAMILY_CHOICE_OP:
        if "started" in raw_effect:
            return dict(raw_effect)
        targets: list[dict[str, str]] = []
        seen_refs: set[str] = set()
        for ref in item.targets:
            if not isinstance(ref, str) or not ref or ref in seen_refs:
                continue
            seen_refs.add(ref)
            card = host._resolve_object(item.controller, ref, zones={"battlefield"})
            if card is None or card.zone != "battlefield" or card.phased_out:
                continue
            card_types, _subtypes, _supertypes = host._effective_type_parts(card)
            if "creature" not in card_types:
                continue
            if card.controller == item.controller:
                continue
            targets.append({
                "ref": card.ref,
                "logical_object_id": card.logical_object_id,
                "controller": card.controller,
            })
        bound = dict(raw_effect)
        bound["player"] = item.controller
        bound["controller"] = item.controller
        bound["stack_ref"] = item.ref
        bound["targets"] = tuple(FrozenMap(t) for t in targets)
        return bound

    return None


# ---------------------------------------------------------------------------
# 1. Ensnared by the Mara intents & executors
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class EnsnaredMaraExileUntilNonlandIntent:
    actor: str
    opponent: str
    stack_ref: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.opponent, self.stack_ref, self.reason)):
            raise SemanticNodeError("Ensnared by the Mara exile-until-nonland intent requires nonempty identities")


def execute_ensnared_mara_exile_until_nonland_intent(
    sink: Any,
    intent: EnsnaredMaraExileUntilNonlandIntent,
) -> dict[str, Any]:
    """Exile cards from the top of ``intent.opponent``'s library until a nonland card is exiled."""
    from ..zone_transitions import ZoneTransitionOwner
    from ..zone_trigger_events import ZoneTransitionKind

    item = _require_resolving_item(sink, intent.stack_ref, intent.actor, ENSNARED_MARA_NAME)
    item.context.pop(ENSNARED_MARA_EXILED_CONTEXT, None)
    if intent.opponent not in sink.active_seats:
        return {"exiled_count": 0, "nonland_ref": None}

    opp_state = sink.state.players[intent.opponent]
    owner = ZoneTransitionOwner(sink)
    exiled_refs: list[str] = []
    nonland_card = None

    while opp_state.zones["library"]:
        oid = opp_state.zones["library"][-1]
        card = sink.state.cards.get(oid)
        if card is None or card.zone != "library":
            break
        moved = owner.move_card(
            oid,
            "exile",
            reason=intent.reason,
            semantic_events=True,
            transition_kind=ZoneTransitionKind.ORDINARY,
            exiling_controller=intent.actor,
        )
        if moved is None:
            continue
        exiled_refs.append(moved.ref)
        if moved.zone == "exile" and not _card_is_land(sink, moved):
            nonland_card = moved
            break
        # Fallback if a replacement redirected the nonland away from exile: check original card data.
        if not _card_is_land(sink, card):
            break

    if nonland_card is not None and nonland_card.zone == "exile":
        item.context[ENSNARED_MARA_EXILED_CONTEXT] = {
            "opponent": intent.opponent,
            "ref": nonland_card.ref,
            "logical_object_id": nonland_card.logical_object_id,
        }
    sink._log(
        intent.actor,
        "effect.exile_until_nonland",
        f"{intent.opponent} exiled {len(exiled_refs)} card(s) from the top of their library for {ENSNARED_MARA_NAME}.",
        {
            "opponent": intent.opponent,
            "exiled_count": len(exiled_refs),
            "exiled": list(exiled_refs),
            "nonland_ref": nonland_card.ref if nonland_card is not None else None,
        },
        importance=2,
    )
    return {
        "exiled_count": len(exiled_refs),
        "exiled_refs": tuple(exiled_refs),
        "nonland_ref": nonland_card.ref if nonland_card is not None else None,
    }


@dataclass(frozen=True, slots=True)
class EnsnaredMaraExileTopDamageIntent:
    actor: str
    opponent: str
    stack_ref: str
    count: int
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.opponent, self.stack_ref, self.reason)):
            raise SemanticNodeError("Ensnared by the Mara top-four damage intent requires nonempty identities")
        if type(self.count) is not int or self.count < 1:
            raise SemanticNodeError("Ensnared by the Mara exile count must be a positive integer")


def execute_ensnared_mara_exile_top_damage_intent(
    sink: Any,
    intent: EnsnaredMaraExileTopDamageIntent,
) -> dict[str, Any]:
    """Exile the top ``intent.count`` cards and deal total mana value as damage to ``intent.opponent``."""
    from ..damage import damage_proposal, resolve_damage_batch
    from ..zone_transitions import ZoneTransitionOwner
    from ..zone_trigger_events import ZoneTransitionKind

    item = _require_resolving_item(sink, intent.stack_ref, intent.actor, ENSNARED_MARA_NAME)
    if intent.opponent not in sink.active_seats:
        return {"exiled_count": 0, "total_mana_value": 0, "damage": 0}

    opp_state = sink.state.players[intent.opponent]
    owner = ZoneTransitionOwner(sink)
    exiled_refs: list[str] = []
    total_mv = 0

    for _ in range(intent.count):
        if not opp_state.zones["library"]:
            break
        oid = opp_state.zones["library"][-1]
        card = sink.state.cards.get(oid)
        if card is None or card.zone != "library":
            break
        moved = owner.move_card(
            oid,
            "exile",
            reason=intent.reason,
            semantic_events=True,
            transition_kind=ZoneTransitionKind.ORDINARY,
            exiling_controller=intent.actor,
        )
        if moved is not None and moved.zone == "exile":
            exiled_refs.append(moved.ref)
            total_mv += _card_mana_value(sink, moved)

    if total_mv > 0 and intent.opponent in sink.active_seats:
        source_override = _spell_damage_source_snapshot(sink, item, ENSNARED_MARA_NAME)
        proposal = damage_proposal(
            sink,
            proposal_id=f"damage.ensnared_mara:{sink.state.revision}:{sink.state.event_sequence + 1}:0",
            actor=intent.actor,
            source_ref=source_override.ref,
            target=intent.opponent,
            amount=total_mv,
            combat=False,
            reason=intent.reason,
            source_override=source_override,
        )
        resolve_damage_batch(sink, (proposal,))

    sink._log(
        intent.actor,
        "effect.exile_top_damage",
        f"{intent.opponent} exiled {len(exiled_refs)} card(s) (total MV {total_mv}) for {ENSNARED_MARA_NAME}.",
        {
            "opponent": intent.opponent,
            "exiled_count": len(exiled_refs),
            "exiled": list(exiled_refs),
            "total_mana_value": total_mv,
        },
        importance=2,
    )
    return {
        "exiled_count": len(exiled_refs),
        "exiled_refs": tuple(exiled_refs),
        "total_mana_value": total_mv,
        "damage": total_mv,
    }


@dataclass(frozen=True, slots=True)
class EnsnaredMaraFreeCastIntent:
    actor: str
    stack_ref: str
    card_ref: str
    expected_logical_object_id: str
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (self.actor, self.stack_ref, self.card_ref, self.expected_logical_object_id, self.reason)
        ):
            raise SemanticNodeError("Ensnared by the Mara free-cast intent requires nonempty identities")


def execute_ensnared_mara_free_cast_intent(
    sink: Any,
    intent: EnsnaredMaraFreeCastIntent,
) -> dict[str, Any]:
    _require_resolving_item(sink, intent.stack_ref, intent.actor, ENSNARED_MARA_NAME)
    return _commit_selected_free_cast(
        sink,
        actor=intent.actor,
        stack_ref=intent.stack_ref,
        card_ref=intent.card_ref,
        expected_logical_object_id=intent.expected_logical_object_id,
        origin="exile",
        id_prefix="p2-b2-13-mara",
        payment_tag="ensnared-mara",
    )


# ---------------------------------------------------------------------------
# 2. Great Intelligence's Plan intents & executors
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GreatIntelligenceDiscardIntent:
    actor: str
    stack_ref: str
    card_refs: tuple[str, ...]
    expected_logical_ids: tuple[str, ...]
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Great Intelligence discard intent requires nonempty identities")
        if len(self.card_refs) != len(self.expected_logical_ids):
            raise SemanticNodeError("Great Intelligence discard card_refs and logical ids must align")
        if len(set(self.card_refs)) != len(self.card_refs):
            raise SemanticNodeError("Great Intelligence discard card_refs must be unique")


def execute_great_intelligence_discard_intent(
    sink: Any,
    intent: GreatIntelligenceDiscardIntent,
) -> tuple[str, ...]:
    """Discard the opponent's chosen cards from hand with ``ZoneTransitionKind.DISCARD``."""
    from ..zone_transitions import ZoneTransitionOwner
    from ..zone_trigger_events import ZoneTransitionKind

    item = next(
        (
            entry
            for entry in reversed(sink.state.stack)
            if entry.ref == intent.stack_ref
            and entry.context.get("currently_resolving") is True
        ),
        None,
    )
    if item is None:
        raise SemanticNodeError(f"{GREAT_INTELLIGENCE_NAME} discard requires its current resolving stack item")
    if intent.actor not in sink.active_seats:
        return ()

    owner = ZoneTransitionOwner(sink)
    discarded: list[str] = []
    for ref, expected_logical in zip(intent.card_refs, intent.expected_logical_ids):
        card = sink._resolve_object(intent.actor, ref, zones={"hand"})
        if (
            card is None
            or card.zone != "hand"
            or card.owner != intent.actor
            or card.logical_object_id != expected_logical
        ):
            continue
        owner.move_card(
            card.object_id,
            "graveyard",
            reason=intent.reason,
            semantic_events=True,
            transition_kind=ZoneTransitionKind.DISCARD,
        )
        discarded.append(ref)
    return tuple(discarded)


@dataclass(frozen=True, slots=True)
class GreatIntelligenceFreeCastIntent:
    actor: str
    stack_ref: str
    card_ref: str
    expected_logical_object_id: str
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (self.actor, self.stack_ref, self.card_ref, self.expected_logical_object_id, self.reason)
        ):
            raise SemanticNodeError("Great Intelligence free-cast intent requires nonempty identities")


def execute_great_intelligence_free_cast_intent(
    sink: Any,
    intent: GreatIntelligenceFreeCastIntent,
) -> dict[str, Any]:
    _require_resolving_item(sink, intent.stack_ref, intent.actor, GREAT_INTELLIGENCE_NAME)
    return _commit_selected_free_cast(
        sink,
        actor=intent.actor,
        stack_ref=intent.stack_ref,
        card_ref=intent.card_ref,
        expected_logical_object_id=intent.expected_logical_object_id,
        origin="hand",
        id_prefix="p2-b2-13-gip",
        payment_tag="gip-hand",
    )


# ---------------------------------------------------------------------------
# 3. Hunted by The Family intents & executors
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class HuntedByTheFamilyTransformIntent:
    actor: str
    stack_ref: str
    target_ref: str
    expected_logical_object_id: str
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (self.actor, self.stack_ref, self.target_ref, self.expected_logical_object_id, self.reason)
        ):
            raise SemanticNodeError("Hunted by The Family transform intent requires nonempty identities")


def execute_hunted_by_the_family_transform_intent(
    sink: Any,
    intent: HuntedByTheFamilyTransformIntent,
) -> bool:
    """Make target creature a 1/1 white Human creature with no abilities (Layers 4, 5, 6, 7b)."""
    from ..continuous_effect_model import ContinuousEffectDuration, ContinuousOperation, Layer
    from ..continuous_effect_state import (
        ResolutionContinuousComponent,
        ResolutionEffectSource,
        create_resolution_continuous_effect_components,
    )

    item = _require_resolving_item(sink, intent.stack_ref, intent.actor, HUNTED_FAMILY_NAME)
    target = sink._resolve_object(intent.actor, intent.target_ref, zones={"battlefield"})
    if (
        target is None
        or target.zone != "battlefield"
        or target.phased_out
        or target.logical_object_id != intent.expected_logical_object_id
    ):
        return False

    source = ResolutionEffectSource(
        stack_ref=item.ref,
        object_id=item.source_object_id,
        logical_object_id=item.context.get("source_logical_object_id"),
    )
    components = (
        ResolutionContinuousComponent(
            Layer.TYPE,
            "4",
            (
                ContinuousOperation("set_types", ("Creature",), field="card_types"),
                ContinuousOperation("set_creature_subtypes", ("human",)),
            ),
        ),
        ResolutionContinuousComponent(
            Layer.COLOR,
            "5",
            (ContinuousOperation("set_colors", ("W",)),),
        ),
        ResolutionContinuousComponent(
            Layer.ABILITY,
            "6",
            (ContinuousOperation("remove_all_abilities"),),
        ),
        ResolutionContinuousComponent(
            Layer.POWER_TOUGHNESS,
            "7b",
            (ContinuousOperation("set_power_toughness", (1, 1)),),
        ),
    )
    create_resolution_continuous_effect_components(
        sink,
        source=source,
        targets=(target,),
        components=components,
        duration=ContinuousEffectDuration.ZONE_OBJECT,
    )
    sink._log(
        intent.actor,
        "effect.characteristics_set",
        f"{target.printed_name} became a 1/1 white Human creature and lost all abilities ({HUNTED_FAMILY_NAME}).",
        {"target": target.ref, "reason": intent.reason},
        importance=2,
    )
    return True


@dataclass(frozen=True, slots=True)
class HuntedByTheFamilyCopyTokenIntent:
    actor: str
    stack_ref: str
    target_ref: str
    expected_logical_object_id: str
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (self.actor, self.stack_ref, self.target_ref, self.expected_logical_object_id, self.reason)
        ):
            raise SemanticNodeError("Hunted by The Family copy-token intent requires nonempty identities")


def execute_hunted_by_the_family_copy_token_intent(
    sink: Any,
    intent: HuntedByTheFamilyCopyTokenIntent,
) -> tuple[str, ...]:
    """Create a token copy of ``intent.target_ref`` under the spell controller's control (CR 707.2)."""
    from ..token_creation import create_tokens
    from ..token_creation_identity import token_copy_snapshot

    _require_resolving_item(sink, intent.stack_ref, intent.actor, HUNTED_FAMILY_NAME)
    target = sink._resolve_object(intent.actor, intent.target_ref, zones={"battlefield"})
    if (
        target is None
        or target.zone != "battlefield"
        or target.phased_out
        or target.logical_object_id != intent.expected_logical_object_id
    ):
        return ()

    snapshot = token_copy_snapshot(sink, target)
    created = create_tokens(
        sink,
        intent.actor,
        name="",
        quantity=1,
        tapped=False,
        copy_of=target.ref,
        copy_snapshot=thaw_value(snapshot),
        reason=intent.reason,
    )
    return tuple(created)


# ---------------------------------------------------------------------------
# Intent registry & dispatcher
# ---------------------------------------------------------------------------

P2_B2_13_INTENT_TYPES = (
    EnsnaredMaraExileUntilNonlandIntent,
    EnsnaredMaraExileTopDamageIntent,
    EnsnaredMaraFreeCastIntent,
    GreatIntelligenceDiscardIntent,
    GreatIntelligenceFreeCastIntent,
    HuntedByTheFamilyTransformIntent,
    HuntedByTheFamilyCopyTokenIntent,
)


def execute_p2_b2_13_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, EnsnaredMaraExileUntilNonlandIntent):
        return intent.actor, execute_ensnared_mara_exile_until_nonland_intent(sink, intent)
    if isinstance(intent, EnsnaredMaraExileTopDamageIntent):
        return intent.actor, execute_ensnared_mara_exile_top_damage_intent(sink, intent)
    if isinstance(intent, EnsnaredMaraFreeCastIntent):
        return intent.actor, execute_ensnared_mara_free_cast_intent(sink, intent)
    if isinstance(intent, GreatIntelligenceDiscardIntent):
        return intent.actor, execute_great_intelligence_discard_intent(sink, intent)
    if isinstance(intent, GreatIntelligenceFreeCastIntent):
        return intent.actor, execute_great_intelligence_free_cast_intent(sink, intent)
    if isinstance(intent, HuntedByTheFamilyTransformIntent):
        return intent.actor, execute_hunted_by_the_family_transform_intent(sink, intent)
    if isinstance(intent, HuntedByTheFamilyCopyTokenIntent):
        return intent.actor, execute_hunted_by_the_family_copy_token_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b2_13 intent {type(intent).__name__}")


# === p2_b4_08_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

DARK_SALVATION_ORACLE_ID = "f5c2b700-da52-4436-b234-e32ba7759e17"
DARK_SALVATION_NAME = "Dark Salvation"
DARK_SALVATION_CAPABILITY = "spell.dark_salvation.create_zombies_and_minus_each_zombie"
DARK_SALVATION_TEMPLATE_ID = "p2-b4-08-dark-salvation-v1"
DARK_SALVATION_OP = "p2_b4_08_dark_salvation"
DARK_SALVATION_HANDLER_ID = "choice.p2_b4_08.dark_salvation.v1"
DARK_SALVATION_EVENT = "p2.b4_08.dark_salvation.resolved"

EMPTY_THE_LABORATORY_ORACLE_ID = "84f3736f-5b2a-40f9-8c3b-c18f8c637c22"
EMPTY_THE_LABORATORY_NAME = "Empty the Laboratory"
EMPTY_THE_LABORATORY_CAPABILITY = "spell.empty_the_laboratory.sacrifice_zombies_reveal_zombies"
EMPTY_THE_LABORATORY_TEMPLATE_ID = "p2-b4-08-empty-the-laboratory-v1"
EMPTY_THE_LABORATORY_OP = "p2_b4_08_empty_the_laboratory"
EMPTY_THE_LABORATORY_HANDLER_ID = "choice.p2_b4_08.empty_the_laboratory.v1"
EMPTY_THE_LABORATORY_EVENT = "p2.b4_08.empty_the_laboratory.resolved"

ZOMBIE_TOKEN_CHARACTERISTICS: dict[str, Any] = {
    "name": "Zombie",
    "type_line": "Token Creature — Zombie",
    "types": ["Creature"],
    "subtypes": ["Zombie"],
    "colors": ["B"],
    "power": 2,
    "toughness": 2,
    "keywords": [],
}

P2_B4_08_ORACLE_IDS: dict[str, str] = {
    DARK_SALVATION_NAME: DARK_SALVATION_ORACLE_ID,
    EMPTY_THE_LABORATORY_NAME: EMPTY_THE_LABORATORY_ORACLE_ID,
}

P2_B4_08_OPS: frozenset[str] = frozenset(
    {
        DARK_SALVATION_OP,
        EMPTY_THE_LABORATORY_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------





def _card_type_line(host_or_query: Any, card: Any) -> str:
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        data = eff(card)
        if isinstance(data, Mapping):
            tl = data.get("type_line")
            if isinstance(tl, str) and tl.strip():
                return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        tl = ann.get("type_line")
        if isinstance(tl, str) and tl.strip():
            return tl
    db = getattr(host_or_query, "db", None)
    if db is not None:
        printed = getattr(card, "printed_name", "")
        if printed:
            try:
                rec = db.lookup(printed)
                tl = getattr(rec, "type_line", "")
                if isinstance(tl, str) and tl.strip():
                    return tl
            except Exception:
                pass
    rec = getattr(card, "card_record", None)
    if rec is not None:
        tl = getattr(rec, "type_line", "")
        if isinstance(tl, str) and tl.strip():
            return tl
    return str(getattr(card, "type_line", "") or "")


def _card_extra_subtypes(card: Any) -> set[str]:
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        extra = ann.get("extra_subtypes")
        if isinstance(extra, (list, tuple, set, frozenset)):
            return {str(s).casefold() for s in extra}
    return set()


def is_creature_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    types, _, _ = type_parts(tl)
    return "creature" in types


def is_zombie_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    _, subtypes, _ = type_parts(tl)
    if "zombie" in subtypes:
        return True
    if "zombie" in _card_extra_subtypes(card):
        return True
    return False


def is_zombie_creature_card(host_or_query: Any, card: Any) -> bool:
    return is_creature_card(host_or_query, card) and is_zombie_card(host_or_query, card)


def legal_players(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    order = getattr(state, "turn_order", None)
    if order:
        seats = [str(s) for s in order if s in state.players]
        if seats:
            return tuple(seats)
    return tuple(str(s) for s in state.players.keys())


def legal_battlefield_creatures(host_or_query: Any) -> list[Any]:
    state = _resolve_state(host_or_query)
    creatures = [
        card
        for card in state.cards.values()
        if card.zone == "battlefield"
        and not getattr(card, "phased_out", False)
        and is_creature_card(host_or_query, card)
    ]
    creatures.sort(key=lambda c: str(c.ref))
    return creatures


def controlled_zombies(host_or_query: Any, player: str) -> list[Any]:
    state = _resolve_state(host_or_query)
    zombies = [
        card
        for card in state.cards.values()
        if card.zone == "battlefield"
        and not getattr(card, "phased_out", False)
        and card.controller == player
        and is_zombie_card(host_or_query, card)
    ]
    zombies.sort(key=lambda c: str(c.ref))
    return zombies


def _extract_x_value(item: Any, raw_effect: Mapping[str, Any] | None = None) -> int:
    if raw_effect is not None:
        for key in ("_x_value", "x_value", "chosen_x", "x"):
            val = raw_effect.get(key)
            if type(val) is int and val >= 0:
                return val
    ctx = getattr(item, "context", None)
    if isinstance(ctx, Mapping):
        for key in ("x_value", "chosen_x", "cast_x", "x"):
            val = ctx.get(key)
            if type(val) is int and val >= 0:
                return val
    for attr in ("x_value", "chosen_x"):
        val = getattr(item, attr, None)
        if type(val) is int and val >= 0:
            return val
    return 0


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
    *,
    changed_objects: list[str] | tuple[str, ...] = (),
) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        try:
            log_fn(actor, code, summary, dict(details), changed_objects=list(changed_objects))
            return
        except TypeError:
            log_fn(actor, code, summary, dict(details))
            return
    events = getattr(sink.state, "events", None)
    if isinstance(events, list):
        from ..entity_models import Event

        events.append(
            Event(
                code=code,
                summary=summary,
                details=dict(details),
                turn_sequence=getattr(sink.state, "turn_sequence", 0),
            )
        )


def _deterministic_shuffle(
    sink: Any,
    stack_ref: str,
    actor: str,
    card_ids: list[str],
) -> list[str]:
    if len(card_ids) <= 1:
        return list(card_ids)
    seed_val = getattr(sink.state, "rng_seed", 0)
    turn_seq = getattr(sink.state, "turn_sequence", 0)
    payload = f"p2_b4_08:empty_lab:{seed_val}:{turn_seq}:{stack_ref}:{actor}:{','.join(card_ids)}"
    digest = hashlib.sha256(payload.encode("utf-8")).digest()
    rng = random.Random(int.from_bytes(digest[:8], "big"))
    result = list(card_ids)
    rng.shuffle(result)
    return result


# ---------------------------------------------------------------------------
# Intent dataclasses
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DarkSalvationIntent:
    actor: str
    stack_ref: str
    source_ref: str
    target_player: str
    target_creature_ref: str
    x_value: int
    reason: str = DARK_SALVATION_NAME


@dataclass(frozen=True, slots=True)
class EmptyTheLaboratoryIntent:
    actor: str
    stack_ref: str
    source_ref: str
    sacrifice_refs: tuple[str, ...]
    x_value: int
    reason: str = EMPTY_THE_LABORATORY_NAME


P2_B4_08_INTENT_TYPES: tuple[type, ...] = (
    DarkSalvationIntent,
    EmptyTheLaboratoryIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b4_08_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_08_OPS:
        return None
    bound = dict(raw_effect)
    bound["_actor"] = str(getattr(item, "controller", "") or "")
    bound["_source_ref"] = str(getattr(item, "card_ref", "") or getattr(item, "ref", "") or "")
    bound["_stack_ref"] = str(getattr(item, "ref", "") or "")
    bound["_x_value"] = _extract_x_value(item, raw_effect)
    ctx = getattr(item, "context", None)
    if op == DARK_SALVATION_OP and isinstance(ctx, Mapping):
        if "_target_player" not in bound:
            tp = ctx.get("target_player")
            if isinstance(tp, str) and tp:
                bound["_target_player"] = tp
        if "_target_creature_chosen" not in bound and "target_creature_ref" in ctx:
            tc = ctx.get("target_creature_ref")
            bound["_target_creature_ref"] = str(tc or "")
            bound["_target_creature_chosen"] = True
    return bound


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def _execute_dark_salvation(
    sink: Any,
    intent: DarkSalvationIntent,
) -> tuple[str, dict[str, Any]]:
    state = sink.state
    if intent.target_player not in state.players:
        details = {
            "outcome": "invalid_target_player",
            "target_player": intent.target_player,
            "x_value": intent.x_value,
        }
        _log_event(
            sink,
            intent.actor,
            DARK_SALVATION_EVENT,
            f"{DARK_SALVATION_NAME}: invalid target player {intent.target_player}.",
            details,
        )
        return intent.actor, details

    created_token_refs: list[str] = []
    if intent.x_value > 0:
        from ..token_creation import create_tokens

        refs = create_tokens(
            sink,
            intent.target_player,
            name="Zombie",
            quantity=intent.x_value,
            tapped=False,
            characteristics=dict(ZOMBIE_TOKEN_CHARACTERISTICS),
            reason=intent.reason,
        )
        created_token_refs = [str(r) for r in refs]

    # CR 608.2c: count Zombies controlled by target player AFTER creating the tokens.
    zombie_count = len(controlled_zombies(sink, intent.target_player))

    applied_target_ref = ""
    power_delta = 0
    toughness_delta = 0
    changed_objects: list[str] = []
    if intent.target_creature_ref:
        target = _card_by_ref(sink, intent.target_creature_ref)
        if (
            target is not None
            and target.zone == "battlefield"
            and not getattr(target, "phased_out", False)
            and is_creature_card(sink, target)
            and zombie_count > 0
        ):
            source_card = _card_by_ref(sink, intent.source_ref)
            source = resolution_effect_source(sink, {}, fallback_card=source_card or target)
            power_delta = -zombie_count
            toughness_delta = -zombie_count
            create_resolution_continuous_effect(
                sink,
                source=source,
                targets=(target,),
                layer=Layer.POWER_TOUGHNESS,
                sublayer="7c",
                operations=(
                    ContinuousOperation(
                        "modify_power_toughness",
                        [power_delta, toughness_delta],
                    ),
                ),
                duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
            )
            applied_target_ref = target.ref
            changed_objects.append(target.object_id)

    details = {
        "outcome": "applied",
        "source_ref": intent.source_ref,
        "target_player": intent.target_player,
        "x_value": intent.x_value,
        "created_token_refs": created_token_refs,
        "zombie_count": zombie_count,
        "target_creature_ref": applied_target_ref or None,
        "power_delta": power_delta,
        "toughness_delta": toughness_delta,
    }
    summary = (
        f"{DARK_SALVATION_NAME}: {intent.target_player} created {len(created_token_refs)} "
        f"Zombie token(s)"
    )
    if applied_target_ref:
        summary += (
            f"; {applied_target_ref} got {power_delta}/{toughness_delta} until end of turn "
            f"({zombie_count} Zombie(s))"
        )
    else:
        summary += f" ({zombie_count} Zombie(s) controlled)."
    _log_event(
        sink,
        intent.actor,
        DARK_SALVATION_EVENT,
        summary,
        details,
        changed_objects=changed_objects,
    )
    return intent.actor, details


def _execute_empty_the_laboratory(
    sink: Any,
    intent: EmptyTheLaboratoryIntent,
) -> tuple[str, dict[str, Any]]:
    state = sink.state
    actor_state = state.players.get(intent.actor)
    if actor_state is None:
        details = {
            "outcome": "invalid_actor",
            "x_value": intent.x_value,
            "sacrificed_count": 0,
        }
        _log_event(
            sink,
            intent.actor,
            EMPTY_THE_LABORATORY_EVENT,
            f"{EMPTY_THE_LABORATORY_NAME}: invalid actor {intent.actor}.",
            details,
        )
        return intent.actor, details

    sacrificed_refs: list[str] = []
    changed_objects: list[str] = []
    for ref in intent.sacrifice_refs:
        card = _card_by_ref(sink, ref)
        if (
            card is None
            or card.zone != "battlefield"
            or getattr(card, "phased_out", False)
            or card.controller != intent.actor
            or not is_zombie_card(sink, card)
        ):
            continue
        sink.move_card(card.object_id, "graveyard", reason=intent.reason)
        sacrificed_refs.append(card.ref)
        changed_objects.append(card.object_id)

    sacrificed_count = len(sacrificed_refs)
    revealed_refs: list[str] = []
    zombie_hit_ids: list[str] = []
    zombie_hit_refs: list[str] = []
    rest_ids: list[str] = []
    rest_refs: list[str] = []

    if sacrificed_count > 0:
        library = actor_state.zones.get("library", [])
        # library[-1] is the top card; walk downward until we find enough Zombie creatures.
        for obj_id in reversed(list(library)):
            card = state.cards.get(obj_id)
            if card is None:
                continue
            revealed_refs.append(card.ref)
            if is_zombie_creature_card(sink, card):
                zombie_hit_ids.append(obj_id)
                zombie_hit_refs.append(card.ref)
                if len(zombie_hit_ids) == sacrificed_count:
                    break
            else:
                rest_ids.append(obj_id)
                rest_refs.append(card.ref)

        # Put revealed Zombie creature cards onto the battlefield.
        for obj_id in zombie_hit_ids:
            card = state.cards.get(obj_id)
            if card is not None and card.zone == "library":
                sink.move_card(
                    obj_id,
                    "battlefield",
                    controller=intent.actor,
                    reason=intent.reason,
                )
                changed_objects.append(obj_id)

        # Put the rest on the bottom of the library in a deterministic random order.
        if rest_ids:
            shuffled_rest_ids = _deterministic_shuffle(
                sink,
                intent.stack_ref,
                intent.actor,
                rest_ids,
            )
            lib = actor_state.zones.get("library")
            if isinstance(lib, list):
                rest_set = set(shuffled_rest_ids)
                remaining = [cid for cid in lib if cid not in rest_set]
                lib[:] = shuffled_rest_ids + remaining
            rest_refs = [
                state.cards[cid].ref for cid in shuffled_rest_ids if cid in state.cards
            ]

    details = {
        "outcome": "zero_sacrificed" if sacrificed_count == 0 else "applied",
        "source_ref": intent.source_ref,
        "x_value": intent.x_value,
        "sacrificed_refs": sacrificed_refs,
        "sacrificed_count": sacrificed_count,
        "revealed_refs": revealed_refs,
        "put_onto_battlefield_refs": zombie_hit_refs,
        "bottomed_refs": rest_refs,
    }
    summary = (
        f"{EMPTY_THE_LABORATORY_NAME}: sacrificed {sacrificed_count} Zombie(s), "
        f"revealed {len(revealed_refs)} card(s), put {len(zombie_hit_refs)} Zombie creature(s) "
        f"onto the battlefield, bottomed {len(rest_refs)} card(s)."
    )
    _log_event(
        sink,
        intent.actor,
        EMPTY_THE_LABORATORY_EVENT,
        summary,
        details,
        changed_objects=changed_objects,
    )
    return intent.actor, details


def execute_p2_b4_08_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, DarkSalvationIntent):
        return _execute_dark_salvation(sink, intent)
    if isinstance(intent, EmptyTheLaboratoryIntent):
        return _execute_empty_the_laboratory(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_08 intent: {type(intent).__name__}")


__all__ = [
    "ENSNARED_MARA_CAPABILITY",
    "ENSNARED_MARA_CAST_HANDLER_ID",
    "ENSNARED_MARA_CAST_OP",
    "ENSNARED_MARA_CHOICE_HANDLER_ID",
    "ENSNARED_MARA_CHOICE_OP",
    "ENSNARED_MARA_EXILED_CONTEXT",
    "ENSNARED_MARA_NAME",
    "ENSNARED_MARA_ORACLE_ID",
    "ENSNARED_MARA_RUNTIME_DEPS",
    "ENSNARED_MARA_TEMPLATE_ID",
    "EnsnaredMaraExileTopDamageIntent",
    "EnsnaredMaraExileUntilNonlandIntent",
    "EnsnaredMaraFreeCastIntent",
    "GREAT_INTELLIGENCE_CAPABILITY",
    "GREAT_INTELLIGENCE_CHOICE_HANDLER_ID",
    "GREAT_INTELLIGENCE_CHOICE_OP",
    "GREAT_INTELLIGENCE_DISCARD_HANDLER_ID",
    "GREAT_INTELLIGENCE_DISCARD_OP",
    "GREAT_INTELLIGENCE_HAND_CAST_HANDLER_ID",
    "GREAT_INTELLIGENCE_HAND_CAST_OP",
    "GREAT_INTELLIGENCE_NAME",
    "GREAT_INTELLIGENCE_ORACLE_ID",
    "GREAT_INTELLIGENCE_RUNTIME_DEPS",
    "GREAT_INTELLIGENCE_TEMPLATE_ID",
    "GreatIntelligenceDiscardIntent",
    "GreatIntelligenceFreeCastIntent",
    "HUNTED_FAMILY_CAPABILITY",
    "HUNTED_FAMILY_CHOICE_HANDLER_ID",
    "HUNTED_FAMILY_CHOICE_OP",
    "HUNTED_FAMILY_NAME",
    "HUNTED_FAMILY_ORACLE_ID",
    "HUNTED_FAMILY_RUNTIME_DEPS",
    "HUNTED_FAMILY_TEMPLATE_ID",
    "HuntedByTheFamilyCopyTokenIntent",
    "HuntedByTheFamilyTransformIntent",
    "P2_B2_13_CAPABILITIES",
    "P2_B2_13_INTENT_TYPES",
    "P2_B2_13_OPS",
    "bind_p2_b2_13_effect",
    "execute_ensnared_mara_exile_top_damage_intent",
    "execute_ensnared_mara_exile_until_nonland_intent",
    "execute_ensnared_mara_free_cast_intent",
    "execute_great_intelligence_discard_intent",
    "execute_great_intelligence_free_cast_intent",
    "execute_hunted_by_the_family_copy_token_intent",
    "execute_hunted_by_the_family_transform_intent",
    "execute_p2_b2_13_intent",
    "DARK_SALVATION_CAPABILITY",
    "DARK_SALVATION_EVENT",
    "DARK_SALVATION_HANDLER_ID",
    "DARK_SALVATION_NAME",
    "DARK_SALVATION_OP",
    "DARK_SALVATION_ORACLE_ID",
    "DARK_SALVATION_TEMPLATE_ID",
    "DarkSalvationIntent",
    "EMPTY_THE_LABORATORY_CAPABILITY",
    "EMPTY_THE_LABORATORY_EVENT",
    "EMPTY_THE_LABORATORY_HANDLER_ID",
    "EMPTY_THE_LABORATORY_NAME",
    "EMPTY_THE_LABORATORY_OP",
    "EMPTY_THE_LABORATORY_ORACLE_ID",
    "EMPTY_THE_LABORATORY_TEMPLATE_ID",
    "EmptyTheLaboratoryIntent",
    "P2_B4_08_INTENT_TYPES",
    "P2_B4_08_OPS",
    "P2_B4_08_ORACLE_IDS",
    "ZOMBIE_TOKEN_CHARACTERISTICS",
    "bind_p2_b4_08_effect",
    "controlled_zombies",
    "execute_p2_b4_08_intent",
    "is_creature_card",
    "is_zombie_card",
    "is_zombie_creature_card",
    "legal_battlefield_creatures",
    "legal_players",
]
