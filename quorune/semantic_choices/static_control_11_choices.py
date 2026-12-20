"""Consolidated P2 Stage B choices module: static_control_11_choices.

Bundles: p2_b3_03_choices, p2_b4_10_choices
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.static_control_twelfth_valeyard_runtime import (
    TWELFTH_DOCTOR_DEMONSTRATE_DEPS,
    TWELFTH_DOCTOR_DEMONSTRATE_HANDLER_ID,
    TWELFTH_DOCTOR_DEMONSTRATE_OP,
    TWELFTH_DOCTOR_NAME,
    TwelfthDoctorDemonstrateIntent,
    VALEYARD_NAME,
    VALEYARD_VOTE_DEPS,
    VALEYARD_VOTE_HANDLER_ID,
    VALEYARD_VOTE_OP,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.static_control_sigardian_undead_runtime import (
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


# === p2_b3_03_choices ===
def _active_opponents(query: Any, actor: str) -> tuple[str, ...]:
    seats = tuple(getattr(query, "active_seats", None) or getattr(query, "seats", ()) or ())
    return tuple(s for s in seats if s != actor)


@dataclass(frozen=True, slots=True)
class TwelfthDoctorDemonstrateChoiceHandler:
    requires_round_responder: bool = False
    operation: str = TWELFTH_DOCTOR_DEMONSTRATE_OP
    handler_id: str = TWELFTH_DOCTOR_DEMONSTRATE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("702.144", "707.10", "603.2")
    capability_dependencies: tuple[str, ...] = TWELFTH_DOCTOR_DEMONSTRATE_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_03_version",
        "player",
        "trigger_stack_ref",
        "original_stack_ref",
        "stage",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "choice.legal_values")
    mutation_path: tuple[str, ...] = ("TwelfthDoctorDemonstrateIntent",)
    replay_fixture: str = "twelfth-doctor-demonstrate"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_63",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        actor = str(effect.get("player") or context.actor)
        stage = str(effect.get("stage") or "self_copy")
        trigger_ref = str(effect.get("trigger_stack_ref") or context.stack_ref)
        original_ref = str(effect.get("original_stack_ref") or "")
        saved = FrozenMap(
            {
                **dict(effect),
                "player": actor,
                "trigger_stack_ref": trigger_ref,
                "original_stack_ref": original_ref,
                "stage": stage,
            }
        )
        if stage == "self_copy":
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=f"{TWELFTH_DOCTOR_NAME}: Copy this spell with demonstrate?",
                    choice=ScalarChoice(field_name="choice", legal_values=("copy", "decline")),
                    public_context=FrozenMap(
                        {
                            "stack": trigger_ref,
                            "original_stack_ref": original_ref,
                            "operation": TWELFTH_DOCTOR_DEMONSTRATE_OP,
                            "stage": "self_copy",
                        }
                    ),
                ),
                continuation_effect=saved,
            )
        if stage == "opponent_copy":
            opponents = _active_opponents(context.query, actor)
            if not opponents:
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=saved,
                    auto_continue=AutoContinue(
                        reason="No opponent remains to copy the spell with demonstrate.",
                        intents=(
                            TwelfthDoctorDemonstrateIntent(
                                actor=actor,
                                trigger_stack_ref=trigger_ref,
                                original_stack_ref=original_ref,
                                copy_spell=True,
                                opponent_seat=None,
                            ),
                        ),
                    ),
                )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=f"{TWELFTH_DOCTOR_NAME}: Choose an opponent to also copy this spell.",
                    choice=ScalarChoice(field_name="choice", legal_values=opponents),
                    public_context=FrozenMap(
                        {
                            "stack": trigger_ref,
                            "original_stack_ref": original_ref,
                            "operation": TWELFTH_DOCTOR_DEMONSTRATE_OP,
                            "stage": "opponent_copy",
                        }
                    ),
                ),
                continuation_effect=saved,
            )
        raise SemanticChoiceError(f"Unknown demonstrate stage: {stage!r}")

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> SemanticChoiceCompletion:
        eff = continuation.effect
        actor = str(eff.get("player") or "")
        stage = str(eff.get("stage") or "self_copy")
        trigger_ref = str(eff.get("trigger_stack_ref") or continuation.stack_ref)
        original_ref = str(eff.get("original_stack_ref") or "")
        choice = response.get("choice")

        if stage == "self_copy":
            if choice == "decline":
                return SemanticChoiceCompletion(
                    intents=(
                        TwelfthDoctorDemonstrateIntent(
                            actor=actor,
                            trigger_stack_ref=trigger_ref,
                            original_stack_ref=original_ref,
                            copy_spell=False,
                            opponent_seat=None,
                        ),
                    )
                )
            if choice != "copy":
                raise SemanticChoiceError("Demonstrate choice must be 'copy' or 'decline'")
            next_effect = FrozenMap({**dict(eff), "stage": "opponent_copy"})
            return SemanticChoiceCompletion(prepend_effects=(next_effect,))

        if stage == "opponent_copy":
            opponents = _active_opponents(query, actor)
            if choice not in opponents:
                raise SemanticChoiceError(f"Invalid demonstrate opponent seat: {choice!r}")
            return SemanticChoiceCompletion(
                intents=(
                    TwelfthDoctorDemonstrateIntent(
                        actor=actor,
                        trigger_stack_ref=trigger_ref,
                        original_stack_ref=original_ref,
                        copy_spell=True,
                        opponent_seat=str(choice),
                    ),
                )
            )

        raise SemanticChoiceError(f"Unknown demonstrate stage: {stage!r}")


@dataclass(frozen=True, slots=True)
class ValeyardExtraVoteChoiceHandler:
    requires_round_responder: bool = False
    operation: str = VALEYARD_VOTE_OP
    handler_id: str = VALEYARD_VOTE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("701.38",)
    capability_dependencies: tuple[str, ...] = VALEYARD_VOTE_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_03_version",
        "player",
        "bonus_votes",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "choice.legal_values")
    mutation_path: tuple[str, ...] = ("ValeyardVoteApplyIntent",)
    replay_fixture: str = "valeyard-extra-vote"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_63",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        actor = str(effect.get("player") or context.actor)
        bonus = max(0, int(effect.get("bonus_votes", 1)))
        saved = FrozenMap({**dict(effect), "player": actor, "bonus_votes": bonus})
        if bonus == 0:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=saved,
                auto_continue=AutoContinue(reason="No active The Valeyard grants additional votes."),
            )
        legal = tuple(str(i) for i in range(0, bonus + 1))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{VALEYARD_NAME}: Choose how many additional votes to cast (0-{bonus}).",
                choice=ScalarChoice(field_name="choice", legal_values=legal),
                public_context=FrozenMap(
                    {
                        "operation": VALEYARD_VOTE_OP,
                        "bonus_votes": bonus,
                    }
                ),
            ),
            continuation_effect=saved,
        )

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> SemanticChoiceCompletion:
        bonus = max(0, int(continuation.effect.get("bonus_votes", 1)))
        raw = response.get("choice")
        if str(raw) not in {str(i) for i in range(0, bonus + 1)}:
            raise SemanticChoiceError(f"Additional vote count must be in 0..{bonus}")
        return SemanticChoiceCompletion()


P2_B3_03_CHOICE_HANDLERS = (
    TwelfthDoctorDemonstrateChoiceHandler(),
    ValeyardExtraVoteChoiceHandler(),
)


# === p2_b4_10_choices ===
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
