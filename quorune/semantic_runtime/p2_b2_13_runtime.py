"""Stage B real runtime intents, binders, and executors for P2 Bundle ``p2-b2-13`` (``p2-sb-28``).

Covers 3 Doctor Who (WHO) villainous-choice sorceries (CR 701.55):
1. Ensnared by the Mara (``16090270-0ac5-404c-b0c8-a6c8a4b508a4``, ``{2}{R}{R}``)
   - Each opponent in APNAP order faces a villainous choice, performing each choice's
     full action before the next opponent chooses (Scryfall 2023-10-13):
       A) Exile cards from the top of their library until they exile a nonland card,
          then the spell's controller may cast that card without paying its mana cost.
       B) Exile the top four cards of their library and Ensnared by the Mara deals
          damage equal to the total mana value of those exiled cards to that player.
2. Great Intelligence's Plan (``cb9abc41-07f8-4a06-b7b9-9dd6be526e42``, ``{4}{U}{B}``)
   - Draw three cards (native ``draw`` op). Then target opponent faces a villainous choice:
       A) They discard three cards (actor-private selection when hand size > 3).
       B) You may cast a spell from your hand without paying its mana cost (actor-private).
3. Hunted by The Family (``7d178f1c-faf7-4efd-87a6-201a40c55ec8``, ``{5}{U}{U}``)
   - Choose up to four target creatures you don't control. For each in APNAP order of
     its current controller, that controller faces a villainous choice:
       A) That creature becomes a 1/1 white Human creature and loses all abilities
          (Layers 4, 5, 6, 7b, ``ZONE_OBJECT``).
       B) The spell's controller creates a token that's a copy of it (CR 707.2).

Choice handlers live in ``quorune.semantic_choices.p2_b2_13_choices``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap, thaw_value
from ..rules.p2_common import mana_value_from_cost
from .context import SemanticNodeError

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
]
