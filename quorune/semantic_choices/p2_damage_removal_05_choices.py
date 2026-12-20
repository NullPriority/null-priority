"""Consolidated P2 Stage B choices module: p2_damage_removal_05_choices.

Bundles: p2_b2_13_choices, p2_b5_01_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_damage_removal_01_runtime import (
    ENSNARED_MARA_CAST_HANDLER_ID,
    ENSNARED_MARA_CAST_OP,
    ENSNARED_MARA_CHOICE_HANDLER_ID,
    ENSNARED_MARA_CHOICE_OP,
    ENSNARED_MARA_NAME,
    ENSNARED_MARA_RUNTIME_DEPS,
    EnsnaredMaraExileTopDamageIntent,
    EnsnaredMaraExileUntilNonlandIntent,
    EnsnaredMaraFreeCastIntent,
    GREAT_INTELLIGENCE_CHOICE_HANDLER_ID,
    GREAT_INTELLIGENCE_CHOICE_OP,
    GREAT_INTELLIGENCE_DISCARD_HANDLER_ID,
    GREAT_INTELLIGENCE_DISCARD_OP,
    GREAT_INTELLIGENCE_HAND_CAST_HANDLER_ID,
    GREAT_INTELLIGENCE_HAND_CAST_OP,
    GREAT_INTELLIGENCE_NAME,
    GREAT_INTELLIGENCE_RUNTIME_DEPS,
    GreatIntelligenceDiscardIntent,
    GreatIntelligenceFreeCastIntent,
    HUNTED_FAMILY_CHOICE_HANDLER_ID,
    HUNTED_FAMILY_CHOICE_OP,
    HUNTED_FAMILY_NAME,
    HUNTED_FAMILY_RUNTIME_DEPS,
    HuntedByTheFamilyCopyTokenIntent,
    HuntedByTheFamilyTransformIntent,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.p2_damage_removal_03_runtime import (
    SCATTERING_STROKE_CAPABILITY,
    SCATTERING_STROKE_HANDLER_ID,
    SCATTERING_STROKE_MANA_HANDLER_ID,
    SCATTERING_STROKE_MANA_OP,
    SCATTERING_STROKE_NAME,
    SCATTERING_STROKE_OP,
    VENGEFUL_REBIRTH_CAPABILITY,
    VENGEFUL_REBIRTH_HANDLER_ID,
    VENGEFUL_REBIRTH_NAME,
    VENGEFUL_REBIRTH_OP,
    ScatteringStrokeIntent,
    ScatteringStrokeManaIntent,
    VengefulRebirthIntent,
    _current_turn_sequence,
    legal_damage_targets,
    legal_graveyard_cards_for_controller,
    legal_opponents,
    legal_spells_on_stack,
)


# === p2_b2_13_choices ===
# ---------------------------------------------------------------------------
# 1. Ensnared by the Mara
# ---------------------------------------------------------------------------

def _mara_options(stack_ref: str, opponent: str, controller: str) -> tuple[str, str]:
    return (
        f"A. Exile cards from the top of your library until you exile a nonland card; {controller} may cast it without paying its mana cost ({stack_ref}/{opponent})",
        f"B. Exile the top four cards of your library and take damage equal to their total mana value ({stack_ref}/{opponent})",
    )


@dataclass(frozen=True, slots=True)
class EnsnaredMaraVillainousChoiceHandler:
    requires_round_responder: bool = True
    operation: str = ENSNARED_MARA_CHOICE_OP
    handler_id: str = ENSNARED_MARA_CHOICE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("701.55a", "701.55b", "701.55c", "202.3e")
    capability_dependencies: tuple[str, ...] = ENSNARED_MARA_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_13_version",
        "player",
        "controller",
        "order",
        "current_player",
        "stack_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_values")
    mutation_path: tuple[str, ...] = ("EnsnaredMaraExileUntilNonlandIntent", "EnsnaredMaraExileTopDamageIntent")
    replay_fixture: str = "ensnared-by-the-mara"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_28",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = context.stack_controller
        if "order" not in effect:
            if context.actor != controller or controller not in context.query.active_seats:
                raise SemanticChoiceError("Only the resolving controller starts Ensnared by the Mara")
            opponents = tuple(p for p in context.query.apnap_order if p != controller)
            if not opponents:
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(dict(effect)),
                    auto_continue=AutoContinue(reason="No opponents face a villainous choice."),
                )
            first = FrozenMap({
                **dict(effect),
                "controller": controller,
                "order": opponents,
                "current_player": opponents[0],
                "player": opponents[0],
                "stack_ref": context.stack_ref,
            })
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="Order Ensnared by the Mara villainous choices", prepend_effects=(first,)),
            )

        order = tuple(effect["order"])
        current_player = effect["current_player"]
        if (
            not order
            or current_player not in order
            or effect.get("stack_ref") != context.stack_ref
            or context.actor != current_player
        ):
            raise SemanticChoiceError("Wrong actor for Ensnared by the Mara villainous choice")
        if current_player not in context.query.active_seats:
            remaining = tuple(
                p for p in order[order.index(current_player) + 1:] if p in context.query.active_seats
            )
            next_effects = (
                (FrozenMap({**dict(effect), "order": remaining, "current_player": remaining[0], "player": remaining[0]}),)
                if remaining
                else ()
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="Skip departed opponent", prepend_effects=next_effects),
            )
        options = _mara_options(context.stack_ref, current_player, str(effect["controller"]))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{ENSNARED_MARA_NAME}: Face a villainous choice — exile until a nonland card "
                    f"({effect['controller']} may cast it for free), or exile the top four cards and "
                    f"take damage equal to their total mana value."
                ),
                choice=ScalarChoice("value", options),
                public_context=FrozenMap({"opponent": current_player, "stack_ref": context.stack_ref}),
            ),
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> SemanticChoiceCompletion:
        effect = continuation.effect
        controller = str(effect["controller"])
        order = tuple(effect["order"])
        current_player = str(effect["current_player"])
        stack_ref = str(effect["stack_ref"])
        options = _mara_options(stack_ref, current_player, controller)
        choice = response.get("value")
        if choice not in options:
            raise SemanticChoiceError("Choose one of the two Ensnared by the Mara villainous options")

        idx = order.index(current_player)
        remaining = tuple(p for p in order[idx + 1:] if p in query.active_seats)
        prepended: list[FrozenMap] = []
        if choice == options[0]:
            intent: Any = EnsnaredMaraExileUntilNonlandIntent(
                actor=controller,
                opponent=current_player,
                stack_ref=stack_ref,
                reason=ENSNARED_MARA_NAME,
            )
            prepended.append(
                FrozenMap({
                    "op": ENSNARED_MARA_CAST_OP,
                    "p2_b2_13_version": 1,
                    "player": controller,
                    "opponent": current_player,
                    "stack_ref": stack_ref,
                })
            )
        else:
            intent = EnsnaredMaraExileTopDamageIntent(
                actor=controller,
                opponent=current_player,
                stack_ref=stack_ref,
                count=4,
                reason=ENSNARED_MARA_NAME,
            )
        if remaining:
            prepended.append(
                FrozenMap({
                    **dict(effect),
                    "order": remaining,
                    "current_player": remaining[0],
                    "player": remaining[0],
                })
            )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=tuple(prepended))


@dataclass(frozen=True, slots=True)
class EnsnaredMaraCastChoiceHandler:
    requires_round_responder: bool = True
    operation: str = ENSNARED_MARA_CAST_OP
    handler_id: str = ENSNARED_MARA_CAST_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("608.2g", "701.55b")
    capability_dependencies: tuple[str, ...] = ENSNARED_MARA_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_13_version",
        "player",
        "opponent",
        "stack_ref",
        "_card_ref",
        "_logical_object_id",
        "_card_name",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_values")
    mutation_path: tuple[str, ...] = ("EnsnaredMaraFreeCastIntent",)
    replay_fixture: str = "ensnared-by-the-mara"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_28",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = effect.get("player")
        if controller != context.stack_controller or context.actor != controller:
            raise SemanticChoiceError("Only Ensnared by the Mara's controller decides whether to cast")
        card_ref = effect.get("_card_ref")
        logical = effect.get("_logical_object_id")
        card_name = effect.get("_card_name") or "the exiled card"
        if not isinstance(card_ref, str) or not card_ref or not isinstance(logical, str) or not logical:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="No castable nonland card was exiled."),
            )
        options = (f"cast:{card_ref}", "decline")
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{ENSNARED_MARA_NAME}: Cast {card_name} without paying its mana cost?",
                choice=ScalarChoice("value", options),
                public_context=FrozenMap({"card": card_ref, "name": str(card_name)}),
            ),
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        card_ref = str(effect["_card_ref"])
        logical = str(effect["_logical_object_id"])
        controller = str(effect["player"])
        stack_ref = str(effect["stack_ref"])
        options = (f"cast:{card_ref}", "decline")
        choice = response.get("value")
        if choice not in options:
            raise SemanticChoiceError("Choose cast or decline for Ensnared by the Mara")
        if choice == "decline":
            return SemanticChoiceCompletion()
        return SemanticChoiceCompletion(
            intents=(
                EnsnaredMaraFreeCastIntent(
                    actor=controller,
                    stack_ref=stack_ref,
                    card_ref=card_ref,
                    expected_logical_object_id=logical,
                    reason=ENSNARED_MARA_NAME,
                ),
            )
        )


# ---------------------------------------------------------------------------
# 2. Great Intelligence's Plan
# ---------------------------------------------------------------------------

def _gip_options(stack_ref: str, opponent: str, controller: str) -> tuple[str, str]:
    return (
        f"A. Discard three cards ({stack_ref}/{opponent})",
        f"B. {controller} may cast a spell from their hand without paying its mana cost ({stack_ref}/{opponent})",
    )


@dataclass(frozen=True, slots=True)
class GreatIntelligenceVillainousChoiceHandler:
    requires_round_responder: bool = True
    operation: str = GREAT_INTELLIGENCE_CHOICE_OP
    handler_id: str = GREAT_INTELLIGENCE_CHOICE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("701.55a", "701.55b", "608.2b")
    capability_dependencies: tuple[str, ...] = GREAT_INTELLIGENCE_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_13_version",
        "player",
        "controller",
        "opponent",
        "started",
        "stack_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_values")
    mutation_path: tuple[str, ...] = (GREAT_INTELLIGENCE_DISCARD_OP, GREAT_INTELLIGENCE_HAND_CAST_OP)
    replay_fixture: str = "great-intelligences-plan"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_28",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = context.stack_controller
        opponent = effect.get("opponent")
        if "started" not in effect:
            if context.actor != controller or controller not in context.query.active_seats:
                raise SemanticChoiceError("Only the resolving controller starts Great Intelligence's Plan")
            if type(opponent) is not str or opponent not in context.query.active_seats or opponent == controller:
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(dict(effect)),
                    auto_continue=AutoContinue(reason="Target opponent is no longer in the game."),
                )
            round_eff = FrozenMap({
                **dict(effect),
                "controller": controller,
                "opponent": opponent,
                "player": opponent,
                "started": True,
                "stack_ref": context.stack_ref,
            })
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="Offer villainous choice to target opponent",
                    prepend_effects=(round_eff,),
                ),
            )

        if effect.get("stack_ref") != context.stack_ref or context.actor != opponent:
            raise SemanticChoiceError("Wrong actor for Great Intelligence's Plan villainous choice")
        if opponent not in context.query.active_seats:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="Target opponent departed."),
            )
        options = _gip_options(context.stack_ref, str(opponent), str(effect["controller"]))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{GREAT_INTELLIGENCE_NAME}: Face a villainous choice — discard three cards, "
                    f"or {effect['controller']} may cast a spell from their hand without paying its mana cost."
                ),
                choice=ScalarChoice("value", options),
                public_context=FrozenMap({"opponent": opponent, "stack_ref": context.stack_ref}),
            ),
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        controller = str(effect["controller"])
        opponent = str(effect["opponent"])
        stack_ref = str(effect["stack_ref"])
        options = _gip_options(stack_ref, opponent, controller)
        choice = response.get("value")
        if choice not in options:
            raise SemanticChoiceError("Choose one of the two Great Intelligence's Plan villainous options")
        if choice == options[0]:
            return SemanticChoiceCompletion(
                prepend_effects=(
                    FrozenMap({
                        "op": GREAT_INTELLIGENCE_DISCARD_OP,
                        "p2_b2_13_version": 1,
                        "player": opponent,
                        "count": 3,
                        "stack_ref": stack_ref,
                    }),
                )
            )
        return SemanticChoiceCompletion(
            prepend_effects=(
                FrozenMap({
                    "op": GREAT_INTELLIGENCE_HAND_CAST_OP,
                    "p2_b2_13_version": 1,
                    "player": controller,
                    "stack_ref": stack_ref,
                }),
            )
        )


@dataclass(frozen=True, slots=True)
class GreatIntelligenceDiscardChoiceHandler:
    requires_round_responder: bool = True
    operation: str = GREAT_INTELLIGENCE_DISCARD_OP
    handler_id: str = GREAT_INTELLIGENCE_DISCARD_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("701.8", "701.55b")
    capability_dependencies: tuple[str, ...] = GREAT_INTELLIGENCE_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_13_version",
        "player",
        "count",
        "stack_ref",
        "_candidates",
    )
    private_data: tuple[str, ...] = ("opponent hand cards",)
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("GreatIntelligenceDiscardIntent",)
    replay_fixture: str = "great-intelligences-plan"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_28",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        count = int(effect.get("count", 3))
        if type(player) is not str or player != context.actor:
            raise SemanticChoiceError("Wrong actor for Great Intelligence's Plan discard")
        if player not in context.query.active_seats:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="Discarding player departed."),
            )
        rows = sorted(
            context.query.objects(zones=("hand",), owner=player),
            key=lambda r: r.ref,
        )
        if not rows:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="No cards in hand to discard."),
            )
        if len(rows) <= count:
            intent = GreatIntelligenceDiscardIntent(
                actor=player,
                stack_ref=str(effect["stack_ref"]),
                card_refs=tuple(r.ref for r in rows),
                expected_logical_ids=tuple(r.logical_object_id for r in rows),
                reason=GREAT_INTELLIGENCE_NAME,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason=f"Discard all {len(rows)} card(s) in hand."),
                preparation_intents=(intent,),
            )
        candidates = FrozenMap({r.ref: r.logical_object_id for r in rows})
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{GREAT_INTELLIGENCE_NAME}: Discard {count} cards.",
                choice=ObjectChoice(
                    "cards",
                    tuple(sorted(candidates)),
                    ("hand",),
                    minimum=count,
                    maximum=count,
                    optional=False,
                    visibility="actor_private",
                    owner_relation="actor",
                ),
            ),
            continuation_effect=FrozenMap({**dict(effect), "_candidates": candidates}),
        )

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        player = str(effect["player"])
        count = int(effect.get("count", 3))
        candidates = effect.get("_candidates")
        if not isinstance(candidates, Mapping):
            raise SemanticChoiceError("Great Intelligence discard continuation is missing candidates")
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) != count:
            raise SemanticChoiceError(f"Choose exactly {count} cards to discard")
        seen: set[str] = set()
        refs: list[str] = []
        logical_ids: list[str] = []
        for ref in selected:
            if type(ref) is not str or ref in seen or ref not in candidates:
                raise SemanticChoiceError(f"Invalid discard selection {ref!r}")
            seen.add(ref)
            refs.append(ref)
            logical_ids.append(str(candidates[ref]))
        return SemanticChoiceCompletion(
            intents=(
                GreatIntelligenceDiscardIntent(
                    actor=player,
                    stack_ref=str(effect["stack_ref"]),
                    card_refs=tuple(refs),
                    expected_logical_ids=tuple(logical_ids),
                    reason=GREAT_INTELLIGENCE_NAME,
                ),
            )
        )


@dataclass(frozen=True, slots=True)
class GreatIntelligenceHandCastChoiceHandler:
    requires_round_responder: bool = True
    operation: str = GREAT_INTELLIGENCE_HAND_CAST_OP
    handler_id: str = GREAT_INTELLIGENCE_HAND_CAST_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("608.2g", "701.55b")
    capability_dependencies: tuple[str, ...] = GREAT_INTELLIGENCE_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_13_version",
        "player",
        "stack_ref",
        "_candidates",
    )
    private_data: tuple[str, ...] = ("controller hand cards",)
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("GreatIntelligenceFreeCastIntent",)
    replay_fixture: str = "great-intelligences-plan"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_28",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = effect.get("player")
        if controller != context.stack_controller or context.actor != controller:
            raise SemanticChoiceError("Only Great Intelligence's Plan controller may cast from hand")
        candidates = effect.get("_candidates")
        if not isinstance(candidates, Mapping) or not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="No castable spells in hand."),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{GREAT_INTELLIGENCE_NAME}: You may cast a spell from your hand without paying its mana cost.",
                choice=ObjectChoice(
                    "cards",
                    tuple(sorted(candidates)),
                    ("hand",),
                    minimum=0,
                    maximum=1,
                    optional=True,
                    visibility="actor_private",
                    owner_relation="actor",
                ),
            ),
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        controller = str(effect["player"])
        candidates = effect.get("_candidates")
        if not isinstance(candidates, Mapping):
            raise SemanticChoiceError("Great Intelligence hand-cast continuation is missing candidates")
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) > 1:
            raise SemanticChoiceError("Choose at most one spell from your hand")
        if not selected:
            return SemanticChoiceCompletion()
        ref = selected[0]
        if type(ref) is not str or ref not in candidates:
            raise SemanticChoiceError(f"Card {ref!r} is not a legal free-cast spell in hand")
        return SemanticChoiceCompletion(
            intents=(
                GreatIntelligenceFreeCastIntent(
                    actor=controller,
                    stack_ref=str(effect["stack_ref"]),
                    card_ref=ref,
                    expected_logical_object_id=str(candidates[ref]),
                    reason=GREAT_INTELLIGENCE_NAME,
                ),
            )
        )


# ---------------------------------------------------------------------------
# 3. Hunted by The Family
# ---------------------------------------------------------------------------

def _hunted_options(stack_ref: str, target_ref: str, target_controller: str, spell_controller: str) -> tuple[str, str]:
    return (
        f"A. {target_ref} becomes a 1/1 white Human creature and loses all abilities ({stack_ref}/{target_ref}/{target_controller})",
        f"B. {spell_controller} creates a token that's a copy of {target_ref} ({stack_ref}/{target_ref}/{target_controller})",
    )


def _next_hunted_target(
    entries: tuple[Mapping[str, Any], ...],
    query: Any,
    spell_controller: str,
) -> tuple[FrozenMap, str, tuple[FrozenMap, ...]] | None:
    """Select the next valid targeted creature in APNAP order of its current controller."""
    seat_rank = {seat: idx for idx, seat in enumerate(query.apnap_order)}
    valid: list[tuple[int, int, FrozenMap, str]] = []
    for pos, entry in enumerate(entries):
        ref = entry.get("ref")
        logical = entry.get("logical_object_id")
        if type(ref) is not str or type(logical) is not str:
            continue
        row = query.object(ref, zones=("battlefield",))
        if (
            row is None
            or row.phased_out
            or row.logical_object_id != logical
            or row.controller not in query.active_seats
            or row.controller == spell_controller
        ):
            continue
        rank = seat_rank.get(row.controller, len(seat_rank))
        valid.append((rank, pos, FrozenMap({"ref": ref, "logical_object_id": logical, "controller": row.controller}), row.controller))
    if not valid:
        return None
    valid.sort(key=lambda t: (t[0], t[1]))
    chosen_entry = valid[0][2]
    chosen_controller = valid[0][3]
    remaining = tuple(item[2] for item in valid[1:])
    return chosen_entry, chosen_controller, remaining


@dataclass(frozen=True, slots=True)
class HuntedByTheFamilyChoiceHandler:
    requires_round_responder: bool = True
    operation: str = HUNTED_FAMILY_CHOICE_OP
    handler_id: str = HUNTED_FAMILY_CHOICE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("701.55a", "701.55b", "701.55c", "613.1", "707.2")
    capability_dependencies: tuple[str, ...] = HUNTED_FAMILY_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_13_version",
        "player",
        "controller",
        "started",
        "stack_ref",
        "current_target",
        "remaining_targets",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_values")
    mutation_path: tuple[str, ...] = ("HuntedByTheFamilyTransformIntent", "HuntedByTheFamilyCopyTokenIntent")
    replay_fixture: str = "hunted-by-the-family"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_28",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = context.stack_controller
        if "started" not in effect:
            if context.actor != controller or controller not in context.query.active_seats:
                raise SemanticChoiceError("Only the resolving controller starts Hunted by The Family")
            raw_targets = tuple(effect.get("targets") or ())
            picked = _next_hunted_target(raw_targets, context.query, controller)
            if picked is None:
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(dict(effect)),
                    auto_continue=AutoContinue(reason="No legal target creatures remain for Hunted by The Family."),
                )
            current_target, target_controller, remaining = picked
            round_eff = FrozenMap({
                "op": HUNTED_FAMILY_CHOICE_OP,
                "p2_b2_13_version": 1,
                "controller": controller,
                "player": target_controller,
                "started": True,
                "stack_ref": context.stack_ref,
                "current_target": current_target,
                "remaining_targets": remaining,
            })
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="Order Hunted by The Family villainous choices in APNAP order",
                    prepend_effects=(round_eff,),
                ),
            )

        current_target = effect.get("current_target")
        target_controller = effect.get("player")
        remaining = tuple(effect.get("remaining_targets") or ())
        if (
            not isinstance(current_target, Mapping)
            or effect.get("stack_ref") != context.stack_ref
            or context.actor != target_controller
        ):
            raise SemanticChoiceError("Wrong actor for Hunted by The Family villainous choice")

        ref = str(current_target["ref"])
        logical = str(current_target["logical_object_id"])
        row = context.query.object(ref, zones=("battlefield",))
        if (
            row is None
            or row.phased_out
            or row.logical_object_id != logical
            or target_controller not in context.query.active_seats
        ):
            picked = _next_hunted_target(remaining, context.query, str(effect["controller"]))
            next_effects = (
                (FrozenMap({
                    **dict(effect),
                    "player": picked[1],
                    "current_target": picked[0],
                    "remaining_targets": picked[2],
                }),)
                if picked is not None
                else ()
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="Skip departed creature or controller", prepend_effects=next_effects),
            )

        options = _hunted_options(context.stack_ref, ref, str(target_controller), str(effect["controller"]))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{HUNTED_FAMILY_NAME}: For {row.printed_name} ({ref}), face a villainous choice — "
                    f"it becomes a 1/1 white Human creature and loses all abilities, or "
                    f"{effect['controller']} creates a token that's a copy of it."
                ),
                choice=ScalarChoice("value", options),
                public_context=FrozenMap({
                    "target": ref,
                    "controller": target_controller,
                    "stack_ref": context.stack_ref,
                }),
            ),
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> SemanticChoiceCompletion:
        effect = continuation.effect
        spell_controller = str(effect["controller"])
        target_controller = str(effect["player"])
        stack_ref = str(effect["stack_ref"])
        current_target = effect["current_target"]
        ref = str(current_target["ref"])
        logical = str(current_target["logical_object_id"])
        remaining = tuple(effect.get("remaining_targets") or ())
        options = _hunted_options(stack_ref, ref, target_controller, spell_controller)
        choice = response.get("value")
        if choice not in options:
            raise SemanticChoiceError("Choose one of the two Hunted by The Family villainous options")

        if choice == options[0]:
            intent: Any = HuntedByTheFamilyTransformIntent(
                actor=spell_controller,
                stack_ref=stack_ref,
                target_ref=ref,
                expected_logical_object_id=logical,
                reason=HUNTED_FAMILY_NAME,
            )
        else:
            intent = HuntedByTheFamilyCopyTokenIntent(
                actor=spell_controller,
                stack_ref=stack_ref,
                target_ref=ref,
                expected_logical_object_id=logical,
                reason=HUNTED_FAMILY_NAME,
            )

        picked = _next_hunted_target(remaining, query, spell_controller)
        prepend: tuple[FrozenMap, ...] = (
            (FrozenMap({
                **dict(effect),
                "player": picked[1],
                "current_target": picked[0],
                "remaining_targets": picked[2],
            }),)
            if picked is not None
            else ()
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=prepend)


# === p2_b5_01_choices ===
def _extract_optional_ref(response: Any, field_name: str) -> str | None:
    if response is None:
        return None
    if isinstance(response, str):
        return response or None
    if isinstance(response, (list, tuple)):
        for item in response:
            if item is not None and str(item):
                return str(item)
        return None
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "selected_refs",
            "target_refs",
            "refs",
            "target_ref",
            "target_stack_id",
            "graveyard_card_ref",
            "damage_target_ref",
            "card_ref",
            "chosen_ref",
            "object_ref",
            "selected_ref",
        ):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _extract_bool(response: Any, field_name: str, default: bool = False) -> bool:
    if response is None:
        return default
    if isinstance(response, bool):
        return response
    if isinstance(response, str):
        val = response.strip().lower()
        if val in ("yes", "true", "1", "accept"):
            return True
        if val in ("no", "false", "0", "decline"):
            return False
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "accepted"):
            if key in response:
                return _extract_bool(response[key], field_name, default=default)
    raise SemanticChoiceError(f"Unsupported boolean choice response: {response!r}")


# ---------------------------------------------------------------------------
# 1. Scattering Stroke — counter target spell, clash, arm delayed mana trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ScatteringStrokeChoiceHandler:
    operation: str = SCATTERING_STROKE_OP
    handler_id: str = SCATTERING_STROKE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.counter_clash_delayed_mana"
    rule_references: tuple[str, ...] = (
        "400.7",
        "603.7",
        "608.2b",
        "701.5",
        "701.23",
    )
    capability_dependencies: tuple[str, ...] = (SCATTERING_STROKE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_01_version",
        "_actor",
        "_source_ref",
        "target_stack_id",
        "opponent_seat",
        "actor_placement",
        "opponent_placement",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "state.stack",
        "players.zones.graveyard",
        "players.zones.library",
        "players.stats",
        "state.annotations",
    )
    replay_fixture: str = "scattering_stroke_counter_clash"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_01_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_01_version for {SCATTERING_STROKE_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        opps = legal_opponents(context, actor)
        opponent_seat = str(effect.get("opponent_seat") or (opps[0] if opps else "") or "") or None
        actor_placement = str(effect.get("actor_placement") or "top")
        opponent_placement = str(effect.get("opponent_placement") or "top")
        legal = legal_spells_on_stack(context, exclude_ref=source_ref)

        if "target_stack_id" in effect:
            raw_target = effect.get("target_stack_id")
            target_stack_id = str(raw_target) if raw_target else None
            if target_stack_id is not None and legal and target_stack_id not in legal:
                raise SemanticChoiceError(
                    f"Illegal spell target for {SCATTERING_STROKE_NAME}: {target_stack_id}"
                )
            intent = ScatteringStrokeIntent(
                actor=actor,
                source_ref=source_ref,
                target_stack_id=target_stack_id,
                opponent_seat=opponent_seat,
                actor_placement=actor_placement,
                opponent_placement=opponent_placement,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": SCATTERING_STROKE_OP,
                        "p2_b5_01_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_stack_id": target_stack_id,
                        "opponent_seat": opponent_seat,
                        "actor_placement": actor_placement,
                        "opponent_placement": opponent_placement,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_spell_target",
                    prepend_effects=(),
                ),
            )

        if not legal:
            intent = ScatteringStrokeIntent(
                actor=actor,
                source_ref=source_ref,
                target_stack_id=None,
                opponent_seat=opponent_seat,
                actor_placement=actor_placement,
                opponent_placement=opponent_placement,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": SCATTERING_STROKE_OP,
                        "p2_b5_01_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_stack_id": None,
                        "opponent_seat": opponent_seat,
                        "actor_placement": actor_placement,
                        "opponent_placement": opponent_placement,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_spell_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose target spell for {SCATTERING_STROKE_NAME}.",
            choice=ObjectChoice(
                field_name="target_stack_id",
                legal_refs=legal,
                zones=("stack",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": SCATTERING_STROKE_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": SCATTERING_STROKE_OP,
                    "p2_b5_01_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "opponent_seat": opponent_seat,
                    "actor_placement": actor_placement,
                    "opponent_placement": opponent_placement,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_01_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_01_version for {SCATTERING_STROKE_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        opps = legal_opponents(context, actor)
        opponent_seat = str(effect.get("opponent_seat") or (opps[0] if opps else "") or "") or None
        actor_placement = str(effect.get("actor_placement") or "top")
        opponent_placement = str(effect.get("opponent_placement") or "top")
        legal = legal_spells_on_stack(context, exclude_ref=source_ref)
        target_stack_id = _extract_optional_ref(response, "target_stack_id")
        if target_stack_id is None or (legal and target_stack_id not in legal):
            raise SemanticChoiceError(
                f"Illegal spell target for {SCATTERING_STROKE_NAME}: {target_stack_id}"
            )
        turn_seq = _current_turn_sequence(context)
        intent = ScatteringStrokeIntent(
            actor=actor,
            source_ref=source_ref,
            target_stack_id=target_stack_id,
            opponent_seat=opponent_seat,
            actor_placement=actor_placement,
            opponent_placement=opponent_placement,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Scattering Stroke delayed main-phase mana trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ScatteringStrokeManaChoiceHandler:
    operation: str = SCATTERING_STROKE_MANA_OP
    handler_id: str = SCATTERING_STROKE_MANA_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.delayed.scattering_stroke_mana"
    rule_references: tuple[str, ...] = (
        "400.7",
        "603.7",
    )
    capability_dependencies: tuple[str, ...] = (SCATTERING_STROKE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_01_version",
        "_actor",
        "_source_ref",
        "amount",
        "add_mana",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "amount",
    )
    mutation_path: tuple[str, ...] = ("players.mana_pool",)
    replay_fixture: str = "scattering_stroke_delayed_mana"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_01_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_01_version for {SCATTERING_STROKE_NAME} (mana)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        amount = max(0, int(effect.get("amount", 0) or 0))
        turn_seq = _current_turn_sequence(context)

        if "add_mana" in effect:
            add_mana = bool(effect.get("add_mana"))
            intent = ScatteringStrokeManaIntent(
                actor=actor,
                source_ref=source_ref,
                amount=amount,
                add_mana=add_mana,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": SCATTERING_STROKE_MANA_OP,
                        "p2_b5_01_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "amount": amount,
                        "add_mana": add_mana,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_mana_choice",
                    prepend_effects=(),
                ),
            )

        if amount <= 0:
            intent = ScatteringStrokeManaIntent(
                actor=actor,
                source_ref=source_ref,
                amount=0,
                add_mana=False,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": SCATTERING_STROKE_MANA_OP,
                        "p2_b5_01_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "amount": 0,
                        "add_mana": False,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="zero_mana_to_add",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Add {amount} {{C}} from {SCATTERING_STROKE_NAME}?",
            choice=ScalarChoice(field_name="add_mana", legal_values=(True, False)),
            public_context=FrozenMap(
                {
                    "card_name": SCATTERING_STROKE_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "amount": amount,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": SCATTERING_STROKE_MANA_OP,
                    "p2_b5_01_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "amount": amount,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_01_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_01_version for {SCATTERING_STROKE_NAME} (mana)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        amount = max(0, int(effect.get("amount", 0) or 0))
        add_mana = _extract_bool(response, "add_mana")
        turn_seq = _current_turn_sequence(context)
        intent = ScatteringStrokeManaIntent(
            actor=actor,
            source_ref=source_ref,
            amount=amount,
            add_mana=add_mana,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 3. Vengeful Rebirth — regrowth, conditional damage to any target, self-exile
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class VengefulRebirthChoiceHandler:
    operation: str = VENGEFUL_REBIRTH_OP
    handler_id: str = VENGEFUL_REBIRTH_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.regrowth_damage_self_exile"
    rule_references: tuple[str, ...] = (
        "120.3",
        "400.7",
        "608.2b",
        "608.2c",
    )
    capability_dependencies: tuple[str, ...] = (VENGEFUL_REBIRTH_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_01_version",
        "_actor",
        "_source_ref",
        "graveyard_card_ref",
        "damage_target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.graveyard",
        "players.zones.hand",
        "players.zones.exile",
        "players.life",
        "cards.marked_damage",
    )
    replay_fixture: str = "vengeful_rebirth_regrowth_damage"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_01_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_01_version for {VENGEFUL_REBIRTH_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal_gy = legal_graveyard_cards_for_controller(context, actor)
        damage_target_ref = (
            str(effect["damage_target_ref"])
            if effect.get("damage_target_ref")
            else None
        )
        if damage_target_ref is not None:
            legal_dmg = legal_damage_targets(context)
            if legal_dmg and damage_target_ref not in legal_dmg:
                raise SemanticChoiceError(
                    f"Illegal damage target for {VENGEFUL_REBIRTH_NAME}: {damage_target_ref}"
                )

        if "graveyard_card_ref" in effect:
            raw_gy = effect.get("graveyard_card_ref")
            gy_ref = str(raw_gy) if raw_gy else None
            if gy_ref is not None and gy_ref not in legal_gy:
                raise SemanticChoiceError(
                    f"Illegal graveyard target for {VENGEFUL_REBIRTH_NAME}: {gy_ref}"
                )
            intent = VengefulRebirthIntent(
                actor=actor,
                source_ref=source_ref,
                graveyard_card_ref=gy_ref,
                damage_target_ref=damage_target_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": VENGEFUL_REBIRTH_OP,
                        "p2_b5_01_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "graveyard_card_ref": gy_ref,
                        "damage_target_ref": damage_target_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_graveyard_target",
                    prepend_effects=(),
                ),
            )

        if not legal_gy:
            intent = VengefulRebirthIntent(
                actor=actor,
                source_ref=source_ref,
                graveyard_card_ref=None,
                damage_target_ref=damage_target_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": VENGEFUL_REBIRTH_OP,
                        "p2_b5_01_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "graveyard_card_ref": None,
                        "damage_target_ref": damage_target_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_graveyard_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose target card in your graveyard to return to your hand ({VENGEFUL_REBIRTH_NAME}).",
            choice=ObjectChoice(
                field_name="graveyard_card_ref",
                legal_refs=legal_gy,
                zones=("graveyard",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": VENGEFUL_REBIRTH_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal_gy,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": VENGEFUL_REBIRTH_OP,
                    "p2_b5_01_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "damage_target_ref": damage_target_ref,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_01_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_01_version for {VENGEFUL_REBIRTH_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        damage_target_ref = (
            str(effect["damage_target_ref"])
            if effect.get("damage_target_ref")
            else None
        )
        legal_gy = legal_graveyard_cards_for_controller(context, actor)
        gy_ref = _extract_optional_ref(response, "graveyard_card_ref")
        if gy_ref is None or gy_ref not in legal_gy:
            raise SemanticChoiceError(
                f"Illegal graveyard target for {VENGEFUL_REBIRTH_NAME}: {gy_ref}"
            )
        turn_seq = _current_turn_sequence(context)
        intent = VengefulRebirthIntent(
            actor=actor,
            source_ref=source_ref,
            graveyard_card_ref=gy_ref,
            damage_target_ref=damage_target_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B5_01_CHOICE_HANDLERS = (
    ScatteringStrokeChoiceHandler(),
    ScatteringStrokeManaChoiceHandler(),
    VengefulRebirthChoiceHandler(),
)


__all__ = [
    "EnsnaredMaraCastChoiceHandler",
    "EnsnaredMaraVillainousChoiceHandler",
    "GreatIntelligenceDiscardChoiceHandler",
    "GreatIntelligenceHandCastChoiceHandler",
    "GreatIntelligenceVillainousChoiceHandler",
    "HuntedByTheFamilyChoiceHandler",
]
