"""Stage B semantic choice handlers for P2 Batch ``p2-b3-39`` (``p2-sb-99``).

1. ``ManaCannonsTargetChoiceHandler`` — prompts the controller to choose any
   target (creature, planeswalker, battle, or player) when Mana Cannons triggers
   off a multicolored spell.
2. ``ArchpriestOfIonaCombatChoiceHandler`` — checks intervening-if full party
   on the controller's beginning-of-combat step and prompts the controller to
   choose a target creature for +1/+1 and flying until end of turn.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_39_runtime import (
    ARCHPRIEST_COMBAT_DEPS,
    ARCHPRIEST_COMBAT_HANDLER_ID,
    ARCHPRIEST_COMBAT_OP,
    ARCHPRIEST_NAME,
    ArchpriestCombatBuffIntent,
    MANA_CANNONS_DEPS,
    MANA_CANNONS_NAME,
    MANA_CANNONS_TARGET_HANDLER_ID,
    MANA_CANNONS_TRIGGER_OP,
    ManaCannonsDamageIntent,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


@dataclass(frozen=True, slots=True)
class ManaCannonsTargetChoiceHandler:
    requires_round_responder: bool = False
    operation: str = MANA_CANNONS_TRIGGER_OP
    handler_id: str = MANA_CANNONS_TARGET_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("105.2", "115.4", "120.3", "603.2")
    capability_dependencies: tuple[str, ...] = MANA_CANNONS_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_39_version",
        "controller",
        "player",
        "stack_ref",
        "source_object_id",
        "source_ref",
        "spell_ref",
        "spell_name",
        "damage_amount",
        "target_object_id",
        "target_ref",
        "target_player",
        "eligible_refs",
        "eligible_object_ids",
        "eligible_players",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("ManaCannonsDamageIntent",)
    replay_fixture: str = "mana-cannons-target-choice"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_99",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or effect.get("player") or context.stack_controller)
        if context.actor != controller or controller not in context.query.active_seats:
            raise SemanticChoiceError("Only the trigger controller may choose a target for Mana Cannons")

        damage_amount = int(effect.get("damage_amount", 0))
        target_object_id = effect.get("target_object_id")
        target_ref = effect.get("target_ref")
        target_player = effect.get("target_player")
        eligible_refs = tuple(str(r) for r in (effect.get("eligible_refs") or ()))
        eligible_oids = tuple(str(o) for o in (effect.get("eligible_object_ids") or ()))
        eligible_players = tuple(str(p) for p in (effect.get("eligible_players") or ()))

        cont = FrozenMap({
            "p2_b3_39_version": 1,
            "controller": controller,
            "player": controller,
            "stack_ref": str(effect.get("stack_ref") or context.stack_ref),
            "source_object_id": effect.get("source_object_id"),
            "source_ref": effect.get("source_ref"),
            "spell_ref": effect.get("spell_ref"),
            "spell_name": effect.get("spell_name"),
            "damage_amount": damage_amount,
            "target_object_id": target_object_id,
            "target_ref": target_ref,
            "target_player": target_player,
            "eligible_refs": eligible_refs,
            "eligible_object_ids": eligible_oids,
            "eligible_players": eligible_players,
        })

        if damage_amount <= 0:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=cont,
                auto_continue=AutoContinue(reason=f"{MANA_CANNONS_NAME} damage amount is 0."),
            )

        if target_player or target_object_id or target_ref:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=cont,
                auto_continue=AutoContinue(reason=f"{MANA_CANNONS_NAME} target is already bound."),
            )

        combined_refs = (*eligible_refs, *eligible_players)
        if not combined_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=cont,
                auto_continue=AutoContinue(reason=f"No legal targets for {MANA_CANNONS_NAME}."),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose any target for {MANA_CANNONS_NAME} ({damage_amount} damage).",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=combined_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                visibility="public",
                controller_relation="any",
            ),
        )
        return SemanticChoicePreparation(request=request, continuation_effect=cont)

    def complete(
        self,
        continuation_effect: Mapping[str, Any],
        response: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(continuation_effect.get("controller") or context.stack_controller)
        stack_ref = str(continuation_effect.get("stack_ref") or context.stack_ref)
        damage_amount = int(continuation_effect.get("damage_amount", 0))
        target_object_id = continuation_effect.get("target_object_id")
        target_ref = continuation_effect.get("target_ref")
        target_player = continuation_effect.get("target_player")

        if damage_amount > 0 and not target_player and not target_object_id and not target_ref:
            eligible_refs = tuple(str(r) for r in (continuation_effect.get("eligible_refs") or ()))
            eligible_oids = tuple(str(o) for o in (continuation_effect.get("eligible_object_ids") or ()))
            eligible_players = tuple(str(p) for p in (continuation_effect.get("eligible_players") or ()))
            combined = (*eligible_refs, *eligible_players)
            if combined:
                raw_choice = response.get("target_ref")
                if raw_choice is None:
                    raw_choice = response.get("target_player")
                if isinstance(raw_choice, (list, tuple)):
                    chosen = str(raw_choice[0]) if raw_choice else ""
                else:
                    chosen = str(raw_choice or "")
                if chosen not in combined:
                    raise SemanticChoiceError(f"Illegal {MANA_CANNONS_NAME} target: {chosen!r}")
                if chosen in eligible_players:
                    target_player = chosen
                else:
                    target_ref = chosen
                    idx = eligible_refs.index(chosen)
                    if idx < len(eligible_oids):
                        target_object_id = eligible_oids[idx]

        intent = ManaCannonsDamageIntent(
            actor=controller,
            stack_ref=stack_ref,
            damage_amount=damage_amount,
            source_object_id=continuation_effect.get("source_object_id"),
            source_ref=continuation_effect.get("source_ref"),
            spell_ref=continuation_effect.get("spell_ref"),
            spell_name=continuation_effect.get("spell_name"),
            target_object_id=target_object_id,
            target_ref=target_ref,
            target_player=target_player,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True, slots=True)
class ArchpriestOfIonaCombatChoiceHandler:
    requires_round_responder: bool = False
    operation: str = ARCHPRIEST_COMBAT_OP
    handler_id: str = ARCHPRIEST_COMBAT_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("507.1", "603.4", "613.1f", "613.4c", "700.8")
    capability_dependencies: tuple[str, ...] = ARCHPRIEST_COMBAT_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_39_version",
        "controller",
        "player",
        "stack_ref",
        "source_object_id",
        "source_ref",
        "is_own_turn",
        "party_size",
        "has_full_party",
        "target_object_id",
        "target_ref",
        "eligible_refs",
        "eligible_object_ids",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("ArchpriestCombatBuffIntent",)
    replay_fixture: str = "archpriest-of-iona-combat-target-choice"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_99",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or effect.get("player") or context.stack_controller)
        if context.actor != controller or controller not in context.query.active_seats:
            raise SemanticChoiceError("Only the trigger controller may choose a target for Archpriest of Iona")

        is_own_turn = bool(effect.get("is_own_turn", True))
        has_full_party = bool(effect.get("has_full_party", False))
        target_object_id = effect.get("target_object_id")
        target_ref = effect.get("target_ref")
        eligible_refs = tuple(str(r) for r in (effect.get("eligible_refs") or ()))
        eligible_oids = tuple(str(o) for o in (effect.get("eligible_object_ids") or ()))

        cont = FrozenMap({
            "p2_b3_39_version": 1,
            "controller": controller,
            "player": controller,
            "stack_ref": str(effect.get("stack_ref") or context.stack_ref),
            "source_object_id": effect.get("source_object_id"),
            "source_ref": effect.get("source_ref"),
            "is_own_turn": is_own_turn,
            "party_size": int(effect.get("party_size", 0)),
            "has_full_party": has_full_party,
            "target_object_id": target_object_id,
            "target_ref": target_ref,
            "eligible_refs": eligible_refs,
            "eligible_object_ids": eligible_oids,
        })

        if not is_own_turn:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=cont,
                auto_continue=AutoContinue(reason=f"{ARCHPRIEST_NAME} only triggers on your turn."),
            )

        if not has_full_party:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=cont,
                auto_continue=AutoContinue(reason=f"{ARCHPRIEST_NAME} intervening-if failed: controller lacks a full party."),
            )

        if target_object_id or target_ref:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=cont,
                auto_continue=AutoContinue(reason=f"{ARCHPRIEST_NAME} target is already bound."),
            )

        if not eligible_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=cont,
                auto_continue=AutoContinue(reason=f"No legal creature targets for {ARCHPRIEST_NAME}."),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose a target creature for {ARCHPRIEST_NAME} (+1/+1 and flying until end of turn).",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=eligible_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                visibility="public",
                controller_relation="any",
            ),
        )
        return SemanticChoicePreparation(request=request, continuation_effect=cont)

    def complete(
        self,
        continuation_effect: Mapping[str, Any],
        response: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(continuation_effect.get("controller") or context.stack_controller)
        stack_ref = str(continuation_effect.get("stack_ref") or context.stack_ref)
        has_full_party = bool(continuation_effect.get("has_full_party", False))
        target_object_id = continuation_effect.get("target_object_id")
        target_ref = continuation_effect.get("target_ref")

        if has_full_party and not target_object_id and not target_ref:
            eligible_refs = tuple(str(r) for r in (continuation_effect.get("eligible_refs") or ()))
            eligible_oids = tuple(str(o) for o in (continuation_effect.get("eligible_object_ids") or ()))
            if eligible_refs:
                raw_choice = response.get("target_ref")
                if isinstance(raw_choice, (list, tuple)):
                    chosen = str(raw_choice[0]) if raw_choice else ""
                else:
                    chosen = str(raw_choice or "")
                if chosen not in eligible_refs:
                    raise SemanticChoiceError(f"Illegal {ARCHPRIEST_NAME} target: {chosen!r}")
                target_ref = chosen
                idx = eligible_refs.index(chosen)
                if idx < len(eligible_oids):
                    target_object_id = eligible_oids[idx]

        intent = ArchpriestCombatBuffIntent(
            actor=controller,
            stack_ref=stack_ref,
            source_object_id=continuation_effect.get("source_object_id"),
            source_ref=continuation_effect.get("source_ref"),
            target_object_id=target_object_id,
            target_ref=target_ref,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B3_39_CHOICE_HANDLERS: tuple[Any, ...] = (
    ManaCannonsTargetChoiceHandler(),
    ArchpriestOfIonaCombatChoiceHandler(),
)

__all__ = [
    "ArchpriestOfIonaCombatChoiceHandler",
    "ManaCannonsTargetChoiceHandler",
    "P2_B3_39_CHOICE_HANDLERS",
]
