"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-130``
(``p2-b4-10``).

1. ``SigardianZealotCombatChoiceHandler`` — prompts the controller to choose
   any number of creatures with pairwise distinct powers to receive +X/+X and
   vigilance until end of turn, where X is Sigardian Zealot's power.
2. ``UndeadAlchemistCombatMillChoiceHandler`` — auto-continues to emit
   ``UndeadAlchemistCombatMillIntent``.
3. ``UndeadAlchemistExileZombieChoiceHandler`` — auto-continues to emit
   ``UndeadAlchemistExileZombieIntent``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_10_runtime import (
    SIGARDIAN_ZEALOT_DEPS,
    SIGARDIAN_ZEALOT_HANDLER_ID,
    SIGARDIAN_ZEALOT_NAME,
    SIGARDIAN_ZEALOT_OP,
    UNDEAD_ALCHEMIST_COMBAT_MILL_DEPS,
    UNDEAD_ALCHEMIST_COMBAT_MILL_HANDLER_ID,
    UNDEAD_ALCHEMIST_COMBAT_MILL_OP,
    UNDEAD_ALCHEMIST_EXILE_ZOMBIE_DEPS,
    UNDEAD_ALCHEMIST_EXILE_ZOMBIE_HANDLER_ID,
    UNDEAD_ALCHEMIST_EXILE_ZOMBIE_OP,
    UNDEAD_ALCHEMIST_NAME,
    SigardianZealotCombatIntent,
    UndeadAlchemistCombatMillIntent,
    UndeadAlchemistExileZombieIntent,
    validate_distinct_powers,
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
class SigardianZealotCombatChoiceHandler:
    requires_round_responder: bool = False
    operation: str = SIGARDIAN_ZEALOT_OP
    handler_id: str = SIGARDIAN_ZEALOT_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.beginning_of_combat.distinct_power_buff"
    rule_references: tuple[str, ...] = ("507.1", "603.2", "613.1f", "613.4c", "702.20")
    capability_dependencies: tuple[str, ...] = SIGARDIAN_ZEALOT_DEPS
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_10_version",
        "controller",
        "source_object_id",
        "source_ref",
        "stack_ref",
        "is_own_turn",
        "x_power",
        "eligible_refs",
        "eligible_object_ids",
        "eligible_powers",
        "chosen_refs",
        "chosen_object_ids",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("SigardianZealotCombatIntent",)
    replay_fixture: str = "sigardian-zealot-combat"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_130",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_10_version") != 1:
            raise SemanticChoiceError(f"{SIGARDIAN_ZEALOT_NAME} effect version is invalid")
        controller = str(
            effect.get("controller") or effect.get("_actor") or context.stack_controller
        )
        if context.actor != controller or controller not in context.query.active_seats:
            raise SemanticChoiceError(
                f"Only the trigger controller may choose creatures for {SIGARDIAN_ZEALOT_NAME}"
            )

        is_own_turn = bool(effect.get("is_own_turn", True))
        eligible_refs = tuple(str(r) for r in (effect.get("eligible_refs") or ()))
        eligible_oids = tuple(str(o) for o in (effect.get("eligible_object_ids") or ()))
        raw_powers = effect.get("eligible_powers")
        eligible_powers = (
            tuple(int(p) for p in raw_powers) if isinstance(raw_powers, (list, tuple)) else ()
        )
        chosen_refs = tuple(str(r) for r in (effect.get("chosen_refs") or ()))
        chosen_oids = tuple(str(o) for o in (effect.get("chosen_object_ids") or ()))
        x_power = int(effect["x_power"]) if effect.get("x_power") is not None else None

        cont = FrozenMap(
            {
                "op": SIGARDIAN_ZEALOT_OP,
                "p2_b4_10_version": 1,
                "controller": controller,
                "source_object_id": str(effect.get("source_object_id") or ""),
                "source_ref": str(effect.get("source_ref") or ""),
                "stack_ref": str(effect.get("stack_ref") or context.stack_ref),
                "is_own_turn": is_own_turn,
                "x_power": x_power,
                "eligible_refs": eligible_refs,
                "eligible_object_ids": eligible_oids,
                "eligible_powers": eligible_powers,
                "chosen_refs": chosen_refs,
                "chosen_object_ids": chosen_oids,
            }
        )

        if not is_own_turn:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=cont,
                auto_continue=AutoContinue(
                    reason=f"{SIGARDIAN_ZEALOT_NAME} only triggers on your turn."
                ),
            )

        if chosen_refs or chosen_oids:
            intent = SigardianZealotCombatIntent(
                actor=controller,
                source_object_id=cont["source_object_id"],
                source_ref=cont["source_ref"],
                stack_ref=cont["stack_ref"],
                chosen_refs=chosen_refs,
                chosen_object_ids=chosen_oids,
                x_power=x_power,
                reason=SIGARDIAN_ZEALOT_NAME,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=cont,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason=f"{SIGARDIAN_ZEALOT_NAME} creatures are already chosen."
                ),
            )

        if not eligible_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=cont,
                auto_continue=AutoContinue(
                    reason=f"No creatures on the battlefield for {SIGARDIAN_ZEALOT_NAME}."
                ),
            )

        max_distinct = len(set(eligible_powers)) if eligible_powers else len(eligible_refs)
        request = SemanticChoiceRequest(
            prompt=(
                f"Choose any number of creatures with different powers for "
                f"{SIGARDIAN_ZEALOT_NAME} (+X/+X and vigilance until end of turn)."
            ),
            choice=ObjectChoice(
                field_name="chosen_refs",
                legal_refs=eligible_refs,
                zones=("battlefield",),
                minimum=0,
                maximum=max_distinct,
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
        eligible_refs = tuple(str(r) for r in (continuation_effect.get("eligible_refs") or ()))
        eligible_oids = tuple(
            str(o) for o in (continuation_effect.get("eligible_object_ids") or ())
        )
        raw_powers = continuation_effect.get("eligible_powers")
        eligible_powers = (
            tuple(int(p) for p in raw_powers) if isinstance(raw_powers, (list, tuple)) else ()
        )

        raw_choice = response.get("chosen_refs")
        if raw_choice is None:
            chosen_refs: tuple[str, ...] = ()
        elif isinstance(raw_choice, (list, tuple)):
            chosen_refs = tuple(str(r) for r in raw_choice)
        elif isinstance(raw_choice, str) and raw_choice:
            chosen_refs = (raw_choice,)
        else:
            raise SemanticChoiceError(
                f"Invalid chosen_refs response for {SIGARDIAN_ZEALOT_NAME}: {raw_choice!r}"
            )

        if eligible_powers and len(eligible_powers) == len(eligible_refs):
            power_by_ref = {ref: pwr for ref, pwr in zip(eligible_refs, eligible_powers)}
            try:
                validate_distinct_powers(power_by_ref, chosen_refs)
            except ValueError as exc:
                raise SemanticChoiceError(str(exc)) from exc
        else:
            seen: set[str] = set()
            for ref in chosen_refs:
                if ref not in eligible_refs:
                    raise SemanticChoiceError(
                        f"Illegal {SIGARDIAN_ZEALOT_NAME} creature choice: {ref!r}"
                    )
                if ref in seen:
                    raise SemanticChoiceError(
                        f"Duplicate {SIGARDIAN_ZEALOT_NAME} creature choice: {ref!r}"
                    )
                seen.add(ref)

        ref_to_oid = {
            ref: eligible_oids[i] for i, ref in enumerate(eligible_refs) if i < len(eligible_oids)
        }
        chosen_oids = tuple(ref_to_oid[r] for r in chosen_refs if r in ref_to_oid)
        x_power = (
            int(continuation_effect["x_power"])
            if continuation_effect.get("x_power") is not None
            else None
        )

        intent = SigardianZealotCombatIntent(
            actor=controller,
            source_object_id=str(continuation_effect.get("source_object_id") or ""),
            source_ref=str(continuation_effect.get("source_ref") or ""),
            stack_ref=stack_ref,
            chosen_refs=chosen_refs,
            chosen_object_ids=chosen_oids,
            x_power=x_power,
            reason=SIGARDIAN_ZEALOT_NAME,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True, slots=True)
class UndeadAlchemistCombatMillChoiceHandler:
    operation: str = UNDEAD_ALCHEMIST_COMBAT_MILL_OP
    handler_id: str = UNDEAD_ALCHEMIST_COMBAT_MILL_HANDLER_ID
    schema_version: int = 1
    family: str = "damage.replacement.zombie_combat_mill"
    rule_references: tuple[str, ...] = ("120.1", "614.1a", "701.13")
    capability_dependencies: tuple[str, ...] = UNDEAD_ALCHEMIST_COMBAT_MILL_DEPS
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_10_version",
        "controller",
        "source_object_id",
        "source_ref",
        "zombie_object_id",
        "zombie_ref",
        "damaged_player",
        "amount",
        "is_combat",
        "target_kind",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref")
    mutation_path: tuple[str, ...] = ("library", "graveyard")
    replay_fixture: str = "undead-alchemist-combat-mill"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_130",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_10_version") != 1:
            raise SemanticChoiceError(f"{UNDEAD_ALCHEMIST_NAME} effect version is invalid")
        actor = effect.get("controller") or effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError(f"{UNDEAD_ALCHEMIST_NAME} requires a valid actor")
        intent = UndeadAlchemistCombatMillIntent(
            actor=actor,
            source_object_id=str(effect.get("source_object_id") or ""),
            source_ref=str(effect.get("source_ref") or ""),
            zombie_object_id=str(effect.get("zombie_object_id") or ""),
            zombie_ref=str(effect.get("zombie_ref") or ""),
            damaged_player=str(effect.get("damaged_player") or ""),
            amount=int(effect.get("amount", 0)),
            is_combat=bool(effect.get("is_combat", True)),
            target_kind=str(effect.get("target_kind") or "player"),
            reason=UNDEAD_ALCHEMIST_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=f"{UNDEAD_ALCHEMIST_NAME}: replace Zombie combat damage with mill"
            ),
        )

    def complete(self, continuation: Any, response: Mapping[str, Any], context: Any) -> Any:
        raise SemanticChoiceError(
            f"{UNDEAD_ALCHEMIST_NAME} combat mill replacement does not pause for a player choice"
        )


@dataclass(frozen=True, slots=True)
class UndeadAlchemistExileZombieChoiceHandler:
    operation: str = UNDEAD_ALCHEMIST_EXILE_ZOMBIE_OP
    handler_id: str = UNDEAD_ALCHEMIST_EXILE_ZOMBIE_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.library_to_graveyard.exile_and_zombie"
    rule_references: tuple[str, ...] = ("111.1", "400.7", "603.2", "701.10")
    capability_dependencies: tuple[str, ...] = UNDEAD_ALCHEMIST_EXILE_ZOMBIE_DEPS
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_10_version",
        "controller",
        "source_object_id",
        "source_ref",
        "stack_ref",
        "card_object_id",
        "card_ref",
        "card_owner",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref")
    mutation_path: tuple[str, ...] = ("graveyard", "exile", "battlefield")
    replay_fixture: str = "undead-alchemist-exile-zombie"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_130",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_10_version") != 1:
            raise SemanticChoiceError(f"{UNDEAD_ALCHEMIST_NAME} effect version is invalid")
        actor = effect.get("controller") or effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError(f"{UNDEAD_ALCHEMIST_NAME} requires a valid actor")
        intent = UndeadAlchemistExileZombieIntent(
            actor=actor,
            source_object_id=str(effect.get("source_object_id") or ""),
            source_ref=str(effect.get("source_ref") or ""),
            stack_ref=str(effect.get("stack_ref") or getattr(context, "stack_ref", "") or ""),
            card_object_id=str(effect.get("card_object_id") or ""),
            card_ref=str(effect.get("card_ref") or ""),
            card_owner=str(effect.get("card_owner") or ""),
            reason=UNDEAD_ALCHEMIST_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=f"{UNDEAD_ALCHEMIST_NAME}: exile milled creature card and create a 2/2 Zombie token"
            ),
        )

    def complete(self, continuation: Any, response: Mapping[str, Any], context: Any) -> Any:
        raise SemanticChoiceError(
            f"{UNDEAD_ALCHEMIST_NAME} exile-and-Zombie trigger does not pause for a player choice"
        )


P2_B4_10_CHOICE_HANDLERS: tuple[Any, ...] = (
    SigardianZealotCombatChoiceHandler(),
    UndeadAlchemistCombatMillChoiceHandler(),
    UndeadAlchemistExileZombieChoiceHandler(),
)

__all__ = [
    "P2_B4_10_CHOICE_HANDLERS",
    "SigardianZealotCombatChoiceHandler",
    "UndeadAlchemistCombatMillChoiceHandler",
    "UndeadAlchemistExileZombieChoiceHandler",
]
