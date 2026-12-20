"""Consolidated P2 Stage B choices module: mana_casting_05_choices.

Bundles: p2_b3_02_choices, p2_b3_33_choices, p2_b5_47_choices, p2_b7_19_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.mana_casting_sixth_toymaker_runtime import (
    THE_TOYMAKERS_TRAP_DEPS,
    THE_TOYMAKERS_TRAP_GUESS_HANDLER_ID,
    THE_TOYMAKERS_TRAP_GUESS_OP,
    THE_TOYMAKERS_TRAP_NAME,
    THE_TOYMAKERS_TRAP_NUMBERS,
    THE_TOYMAKERS_TRAP_OPPONENT_HANDLER_ID,
    THE_TOYMAKERS_TRAP_PICK_OPPONENT_OP,
    THE_TOYMAKERS_TRAP_SECRET_HANDLER_ID,
    THE_TOYMAKERS_TRAP_UPKEEP_OP,
    ToymakersTrapOpponentPickedIntent,
    ToymakersTrapResolveGuessIntent,
    ToymakersTrapSecretChosenIntent,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.mana_casting_cryptek_epistolary_runtime import (
    CRYPTEK_ACTIVATE_OP,
    CRYPTEK_DEPS,
    CRYPTEK_NAME,
    CRYPTEK_TARGET_HANDLER_ID,
    CryptekRegisterDelayedReturnIntent,
    EPISTOLARY_LIBRARIAN_ATTACK_OP,
    EPISTOLARY_LIBRARIAN_CHOICE_HANDLER_ID,
    EPISTOLARY_LIBRARIAN_DEPS,
    EPISTOLARY_LIBRARIAN_NAME,
    EpistolaryLibrarianFreeCastIntent,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.mana_casting_turtle_desperate_runtime import (
    DESPERATE_PLEA_ADDITIONAL_COST_CAPABILITY,
    DESPERATE_PLEA_ADDITIONAL_COST_HANDLER_ID,
    DESPERATE_PLEA_ADDITIONAL_COST_OP,
    DESPERATE_PLEA_CAPABILITY,
    DESPERATE_PLEA_HANDLER_ID,
    DESPERATE_PLEA_NAME,
    DESPERATE_PLEA_OP,
    DP_MODE_BOTH,
    DP_MODE_DESTROY,
    DP_MODE_REANIMATE,
    TURTLE_DUCK_BASE_POWER,
    TURTLE_DUCK_CAPABILITY,
    TURTLE_DUCK_HANDLER_ID,
    TURTLE_DUCK_KEYWORD,
    TURTLE_DUCK_NAME,
    TURTLE_DUCK_OP,
    DesperatePleaAdditionalCostIntent,
    DesperatePleaIntent,
    TurtleDuckIntent,
    _current_turn_sequence,
    desperate_plea_sacrifice_record,
    legal_battlefield_creatures,
    legal_controlled_creatures,
    legal_desperate_plea_modes,
    legal_graveyard_creature_refs,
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
from ..semantic_runtime.mana_casting_experimental_pollywog_runtime import (
    EXPERIMENTAL_OVERLOAD_CAPABILITY,
    EXPERIMENTAL_OVERLOAD_HANDLER_ID,
    EXPERIMENTAL_OVERLOAD_NAME,
    EXPERIMENTAL_OVERLOAD_OP,
    POLLYWOG_SYMBIOTE_COST_CAPABILITY,
    POLLYWOG_SYMBIOTE_COST_HANDLER_ID,
    POLLYWOG_SYMBIOTE_COST_OP,
    POLLYWOG_SYMBIOTE_DISCARD_HANDLER_ID,
    POLLYWOG_SYMBIOTE_DISCARD_OP,
    POLLYWOG_SYMBIOTE_LOOT_CAPABILITY,
    POLLYWOG_SYMBIOTE_LOOT_HANDLER_ID,
    POLLYWOG_SYMBIOTE_LOOT_OP,
    POLLYWOG_SYMBIOTE_NAME,
    ExperimentalOverloadIntent,
    PollywogSymbioteCostReductionIntent,
    PollywogSymbioteDiscardIntent,
    PollywogSymbioteDrawIntent,
    _card_by_ref,
    graveyard_instant_sorcery_refs,
    legal_hand_refs,
    pollywog_symbiote_cost_reduction,
    pollywog_symbiote_should_trigger,
)


# === p2_b3_02_choices ===
def _extract_int_answer(response: Mapping[str, Any], field_name: str) -> int:
    raw = response.get(field_name)
    if raw is None and "value" in response:
        raw = response["value"]
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise SemanticChoiceError(f"Expected integer for {field_name!r}, got {raw!r}")
    return raw


def _extract_str_answer(response: Mapping[str, Any], field_name: str) -> str:
    raw = response.get(field_name)
    if raw is None and "value" in response:
        raw = response["value"]
    if not isinstance(raw, str) or not raw:
        raise SemanticChoiceError(f"Expected non-empty string for {field_name!r}, got {raw!r}")
    return raw


@dataclass(frozen=True, slots=True)
class ToymakersTrapSecretChoiceHandler:
    requires_round_responder: bool = False
    operation: str = THE_TOYMAKERS_TRAP_UPKEEP_OP
    handler_id: str = THE_TOYMAKERS_TRAP_SECRET_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("603.2", "608.2", "701.17")
    capability_dependencies: tuple[str, ...] = THE_TOYMAKERS_TRAP_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_02_version",
        "controller",
        "player",
        "stack_ref",
        "source_object_id",
        "source_logical_object_id",
        "source_ref",
        "available_numbers",
        "previously_revealed",
        "living_opponents",
    )
    private_data: tuple[str, ...] = ("secret_number",)
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_values")
    mutation_path: tuple[str, ...] = ("ToymakersTrapSecretChosenIntent",)
    replay_fixture: str = "toymakers-trap-secret-choice"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_62",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or context.stack_controller)
        if context.actor != controller or controller not in context.query.active_seats:
            raise SemanticChoiceError("Only the trigger controller secretly chooses a number")

        available = tuple(int(n) for n in (effect.get("available_numbers") or ()) if int(n) in THE_TOYMAKERS_TRAP_NUMBERS)
        if not available:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({**dict(effect), "controller": controller}),
                auto_continue=AutoContinue(reason="All numbers 1 through 5 have already been chosen for The Toymaker's Trap."),
            )

        cont = FrozenMap({
            "op": self.operation,
            "p2_b3_02_version": 1,
            "controller": controller,
            "player": controller,
            "stack_ref": str(effect["stack_ref"]),
            "source_object_id": str(effect.get("source_object_id") or ""),
            "source_logical_object_id": str(effect.get("source_logical_object_id") or ""),
            "source_ref": str(effect.get("source_ref") or ""),
            "available_numbers": available,
            "previously_revealed": tuple(int(n) for n in (effect.get("previously_revealed") or ())),
            "living_opponents": tuple(str(s) for s in (effect.get("living_opponents") or ())),
        })
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{THE_TOYMAKERS_TRAP_NAME}: Secretly choose a number between 1 and 5 that hasn't been chosen.",
                choice=ScalarChoice(
                    field_name="number",
                    legal_values=available,
                ),
            ),
            continuation_effect=cont,
        )

    def complete(self, continuation: Any, response: Mapping[str, Any], context: Any) -> SemanticChoiceCompletion:
        eff = dict(continuation.effect)
        controller = str(eff["controller"])
        available = tuple(int(n) for n in (eff.get("available_numbers") or ()))
        secret = _extract_int_answer(response, "number")
        if secret not in available:
            raise SemanticChoiceError(f"Secret number {secret} is not in available choices {available}")
        opponents = tuple(str(s) for s in (eff.get("living_opponents") or ()))
        intent = ToymakersTrapSecretChosenIntent(
            actor=controller,
            stack_ref=str(eff["stack_ref"]),
            source_object_id=str(eff.get("source_object_id") or ""),
            source_logical_object_id=str(eff.get("source_logical_object_id") or ""),
            secret_number=secret,
            available_numbers=available,
            living_opponents=opponents,
            reason=THE_TOYMAKERS_TRAP_NAME,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True, slots=True)
class ToymakersTrapOpponentChoiceHandler:
    requires_round_responder: bool = False
    operation: str = THE_TOYMAKERS_TRAP_PICK_OPPONENT_OP
    handler_id: str = THE_TOYMAKERS_TRAP_OPPONENT_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("603.2", "608.2")
    capability_dependencies: tuple[str, ...] = THE_TOYMAKERS_TRAP_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_02_version",
        "controller",
        "player",
        "stack_ref",
        "source_object_id",
        "source_logical_object_id",
        "source_ref",
        "living_opponents",
        "continuation",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_values")
    mutation_path: tuple[str, ...] = ("ToymakersTrapOpponentPickedIntent",)
    replay_fixture: str = "toymakers-trap-opponent-choice"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_62",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or context.stack_controller)
        opponents = tuple(str(s) for s in (effect.get("living_opponents") or ()) if str(s) != controller)
        if not opponents:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({**dict(effect), "controller": controller}),
                auto_continue=AutoContinue(reason="No living opponent to guess for The Toymaker's Trap."),
            )
        if len(opponents) == 1:
            sole_opp = opponents[0]
            intent = ToymakersTrapOpponentPickedIntent(
                actor=controller,
                stack_ref=str(effect["stack_ref"]),
                source_object_id=str(effect.get("source_object_id") or ""),
                source_logical_object_id=str(effect.get("source_logical_object_id") or ""),
                chosen_opponent=sole_opp,
                reason=THE_TOYMAKERS_TRAP_NAME,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({**dict(effect), "controller": controller}),
                auto_continue=AutoContinue(reason=f"Auto-selected sole opponent {sole_opp} for The Toymaker's Trap."),
                preparation_intents=(intent,),
            )

        cont = FrozenMap({
            "op": self.operation,
            "p2_b3_02_version": 1,
            "controller": controller,
            "player": controller,
            "stack_ref": str(effect["stack_ref"]),
            "source_object_id": str(effect.get("source_object_id") or ""),
            "source_logical_object_id": str(effect.get("source_logical_object_id") or ""),
            "source_ref": str(effect.get("source_ref") or ""),
            "living_opponents": opponents,
            "continuation": True,
        })
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{THE_TOYMAKERS_TRAP_NAME}: Choose an opponent to guess which number you chose.",
                choice=ScalarChoice(
                    field_name="player",
                    legal_values=opponents,
                ),
            ),
            continuation_effect=cont,
        )

    def complete(self, continuation: Any, response: Mapping[str, Any], context: Any) -> SemanticChoiceCompletion:
        eff = dict(continuation.effect)
        controller = str(eff["controller"])
        opponents = tuple(str(s) for s in (eff.get("living_opponents") or ()))
        chosen = _extract_str_answer(response, "player")
        if chosen not in opponents:
            raise SemanticChoiceError(f"Chosen opponent {chosen!r} is not in {opponents}")
        intent = ToymakersTrapOpponentPickedIntent(
            actor=controller,
            stack_ref=str(eff["stack_ref"]),
            source_object_id=str(eff.get("source_object_id") or ""),
            source_logical_object_id=str(eff.get("source_logical_object_id") or ""),
            chosen_opponent=chosen,
            reason=THE_TOYMAKERS_TRAP_NAME,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True, slots=True)
class ToymakersTrapGuessChoiceHandler:
    requires_round_responder: bool = False
    operation: str = THE_TOYMAKERS_TRAP_GUESS_OP
    handler_id: str = THE_TOYMAKERS_TRAP_GUESS_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("603.2", "608.2", "701.17")
    capability_dependencies: tuple[str, ...] = THE_TOYMAKERS_TRAP_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_02_version",
        "controller",
        "player",
        "guessing_opponent",
        "stack_ref",
        "source_object_id",
        "source_logical_object_id",
        "source_ref",
        "previously_revealed",
        "guess_options",
        "continuation",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_values")
    mutation_path: tuple[str, ...] = ("ToymakersTrapResolveGuessIntent",)
    replay_fixture: str = "toymakers-trap-opponent-guess"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_62",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or context.stack_controller)
        guessing_opp = str(effect.get("guessing_opponent") or effect.get("player") or "")
        if not guessing_opp or guessing_opp not in context.query.active_seats:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({**dict(effect), "controller": controller}),
                auto_continue=AutoContinue(reason="Guessing opponent is no longer in the game."),
            )

        revealed = tuple(int(n) for n in (effect.get("previously_revealed") or ()))
        options = THE_TOYMAKERS_TRAP_NUMBERS
        cont = FrozenMap({
            "op": self.operation,
            "p2_b3_02_version": 1,
            "controller": controller,
            "player": guessing_opp,
            "guessing_opponent": guessing_opp,
            "stack_ref": str(effect["stack_ref"]),
            "source_object_id": str(effect.get("source_object_id") or ""),
            "source_logical_object_id": str(effect.get("source_logical_object_id") or ""),
            "source_ref": str(effect.get("source_ref") or ""),
            "previously_revealed": revealed,
            "guess_options": options,
            "continuation": True,
        })
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{THE_TOYMAKERS_TRAP_NAME}: Guess which number {controller} secretly chose (1-5).",
                choice=ScalarChoice(
                    field_name="number",
                    legal_values=options,
                ),
            ),
            continuation_effect=cont,
        )

    def complete(self, continuation: Any, response: Mapping[str, Any], context: Any) -> SemanticChoiceCompletion:
        eff = dict(continuation.effect)
        controller = str(eff["controller"])
        guessing_opp = str(eff["guessing_opponent"])
        guess = _extract_int_answer(response, "number")
        if guess not in THE_TOYMAKERS_TRAP_NUMBERS:
            raise SemanticChoiceError(f"Guess {guess} must be between 1 and 5")
        intent = ToymakersTrapResolveGuessIntent(
            actor=guessing_opp,
            stack_ref=str(eff["stack_ref"]),
            controller=controller,
            guessing_opponent=guessing_opp,
            source_object_id=str(eff.get("source_object_id") or ""),
            source_logical_object_id=str(eff.get("source_logical_object_id") or ""),
            guessed_number=guess,
            reason=THE_TOYMAKERS_TRAP_NAME,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B3_02_CHOICE_HANDLERS = (
    ToymakersTrapSecretChoiceHandler(),
    ToymakersTrapOpponentChoiceHandler(),
    ToymakersTrapGuessChoiceHandler(),
)


# === p2_b3_33_choices ===
@dataclass(frozen=True, slots=True)
class CryptekTargetChoiceHandler:
    requires_round_responder: bool = False
    operation: str = CRYPTEK_ACTIVATE_OP
    handler_id: str = CRYPTEK_TARGET_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("602.2", "603.7", "700.4")
    capability_dependencies: tuple[str, ...] = CRYPTEK_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_33_version",
        "controller",
        "player",
        "stack_ref",
        "source_object_id",
        "source_ref",
        "target_object_id",
        "target_ref",
        "eligible_refs",
        "eligible_object_ids",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("CryptekRegisterDelayedReturnIntent",)
    replay_fixture: str = "cryptek-target-choice"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_93",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or effect.get("player") or context.stack_controller)
        if context.actor != controller or controller not in context.query.active_seats:
            raise SemanticChoiceError(f"Only the ability controller may resolve {CRYPTEK_NAME}")

        target_object_id = effect.get("target_object_id")
        target_ref = effect.get("target_ref")
        eligible_refs = tuple(str(r) for r in (effect.get("eligible_refs") or ()))
        eligible_object_ids = tuple(str(o) for o in (effect.get("eligible_object_ids") or ()))

        cont = FrozenMap({
            "p2_b3_33_version": 1,
            "controller": controller,
            "player": controller,
            "stack_ref": str(effect.get("stack_ref") or context.stack_ref),
            "source_object_id": effect.get("source_object_id"),
            "source_ref": effect.get("source_ref"),
            "target_object_id": target_object_id,
            "target_ref": target_ref,
            "eligible_refs": eligible_refs,
            "eligible_object_ids": eligible_object_ids,
        })

        if target_object_id or target_ref:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=cont,
                auto_continue=AutoContinue(reason=f"{CRYPTEK_NAME} target is already bound."),
            )

        if not eligible_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=cont,
                auto_continue=AutoContinue(reason=f"No eligible artifact creatures controlled by {controller}."),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose another target artifact creature you control for {CRYPTEK_NAME}.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=eligible_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                visibility="public",
                controller_relation="controller",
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
        eligible_oids = tuple(str(o) for o in (continuation_effect.get("eligible_object_ids") or ()))

        selected_ref = response.get("target_ref")
        if isinstance(selected_ref, (list, tuple)):
            selected_ref = selected_ref[0] if selected_ref else None
        if selected_ref is None:
            selected_ref = continuation_effect.get("target_ref")

        target_object_id = continuation_effect.get("target_object_id")
        if selected_ref is not None:
            selected_ref = str(selected_ref)
            if eligible_refs and selected_ref not in eligible_refs and not continuation_effect.get("target_ref"):
                raise SemanticChoiceError(f"Selected target {selected_ref!r} is not legal for {CRYPTEK_NAME}")
            if selected_ref in eligible_refs:
                idx = eligible_refs.index(selected_ref)
                if idx < len(eligible_oids):
                    target_object_id = eligible_oids[idx]

        if not selected_ref and not target_object_id:
            return SemanticChoiceCompletion(intents=())

        intent = CryptekRegisterDelayedReturnIntent(
            actor=controller,
            stack_ref=stack_ref,
            target_object_id=str(target_object_id or selected_ref),
            target_ref=str(selected_ref or target_object_id),
            source_object_id=continuation_effect.get("source_object_id"),
            source_ref=continuation_effect.get("source_ref"),
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True, slots=True)
class EpistolaryLibrarianCastChoiceHandler:
    requires_round_responder: bool = False
    operation: str = EPISTOLARY_LIBRARIAN_ATTACK_OP
    handler_id: str = EPISTOLARY_LIBRARIAN_CHOICE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("118.9", "508.1", "603.2", "608.2g")
    capability_dependencies: tuple[str, ...] = EPISTOLARY_LIBRARIAN_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_33_version",
        "controller",
        "player",
        "stack_ref",
        "source_object_id",
        "source_ref",
        "attacking_count",
        "eligible_refs",
        "eligible_logical_ids",
        "eligible_names",
    )
    private_data: tuple[str, ...] = ("hand",)
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("EpistolaryLibrarianFreeCastIntent",)
    replay_fixture: str = "epistolary-librarian-free-cast"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_93",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or effect.get("player") or context.stack_controller)
        if context.actor != controller or controller not in context.query.active_seats:
            raise SemanticChoiceError(f"Only the ability controller may resolve {EPISTOLARY_LIBRARIAN_NAME}")

        attacking_count = int(effect.get("attacking_count") or 0)
        eligible_refs = tuple(str(r) for r in (effect.get("eligible_refs") or ()))
        eligible_logical_ids = tuple(str(x) for x in (effect.get("eligible_logical_ids") or ()))
        eligible_names = tuple(str(x) for x in (effect.get("eligible_names") or ()))

        cont = FrozenMap({
            "p2_b3_33_version": 1,
            "controller": controller,
            "player": controller,
            "stack_ref": str(effect.get("stack_ref") or context.stack_ref),
            "source_object_id": effect.get("source_object_id"),
            "source_ref": effect.get("source_ref"),
            "attacking_count": attacking_count,
            "eligible_refs": eligible_refs,
            "eligible_logical_ids": eligible_logical_ids,
            "eligible_names": eligible_names,
        })

        if not eligible_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=cont,
                auto_continue=AutoContinue(
                    reason=f"No eligible spells in hand with mana value {attacking_count} or less."
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"You may cast a spell with mana value {attacking_count} or less "
                f"from your hand without paying its mana cost ({EPISTOLARY_LIBRARIAN_NAME})."
            ),
            choice=ObjectChoice(
                field_name="card_ref",
                legal_refs=eligible_refs,
                zones=("hand",),
                minimum=0,
                maximum=1,
                visibility="actor_private",
                controller_relation="controller",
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
        attacking_count = int(continuation_effect.get("attacking_count") or 0)
        eligible_refs = tuple(str(r) for r in (continuation_effect.get("eligible_refs") or ()))
        eligible_logical_ids = tuple(str(x) for x in (continuation_effect.get("eligible_logical_ids") or ()))

        selected = response.get("card_ref")
        if isinstance(selected, (list, tuple)):
            selected = selected[0] if selected else None

        if selected is None or str(selected) == "":
            intent = EpistolaryLibrarianFreeCastIntent(
                actor=controller,
                stack_ref=stack_ref,
                card_ref=None,
                expected_logical_object_id=None,
                attacking_count=attacking_count,
                source_object_id=continuation_effect.get("source_object_id"),
                source_ref=continuation_effect.get("source_ref"),
            )
            return SemanticChoiceCompletion(intents=(intent,))

        card_ref = str(selected)
        if card_ref not in eligible_refs:
            raise SemanticChoiceError(
                f"Selected card {card_ref!r} is not eligible for {EPISTOLARY_LIBRARIAN_NAME}"
            )
        idx = eligible_refs.index(card_ref)
        expected_logical = eligible_logical_ids[idx] if idx < len(eligible_logical_ids) else None

        intent = EpistolaryLibrarianFreeCastIntent(
            actor=controller,
            stack_ref=stack_ref,
            card_ref=card_ref,
            expected_logical_object_id=expected_logical or None,
            attacking_count=attacking_count,
            source_object_id=continuation_effect.get("source_object_id"),
            source_ref=continuation_effect.get("source_ref"),
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B3_33_CHOICE_HANDLERS: tuple[Any, ...] = (
    CryptekTargetChoiceHandler(),
    EpistolaryLibrarianCastChoiceHandler(),
)


# === p2_b5_47_choices ===
# ---------------------------------------------------------------------------
# 1. Turtle-Duck (activated ability: base power 4 + trample EOT)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TurtleDuckChoiceHandler:
    operation: str = TURTLE_DUCK_OP
    handler_id: str = TURTLE_DUCK_HANDLER_ID
    schema_version: int = 1
    family: str = "activated.set_base_power_gain_keyword_eot"
    rule_references: tuple[str, ...] = ("602.2", "613.1f", "613.4b", "702.19")
    capability_dependencies: tuple[str, ...] = (TURTLE_DUCK_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_47_version",
        "_actor",
        "_source_ref",
        "base_power",
        "keyword",
    )
    reads_paths: tuple[str, ...] = ("players.zones.battlefield", "players.stats")
    replay_fixture: str = "turtle_duck_base_power_trample_eot"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_47_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_47_version for {TURTLE_DUCK_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        base_power = int(effect.get("base_power", TURTLE_DUCK_BASE_POWER))
        keyword = str(effect.get("keyword") or TURTLE_DUCK_KEYWORD)
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))

        continuation = FrozenMap(
            {
                "op": TURTLE_DUCK_OP,
                "p2_b5_47_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "base_power": base_power,
                "keyword": keyword,
            }
        )
        intent = TurtleDuckIntent(
            source_ref=source_ref,
            controller=actor,
            base_power=base_power,
            keyword=keyword,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=continuation,
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="no_choice_required",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        base_power = int(effect.get("base_power", TURTLE_DUCK_BASE_POWER))
        keyword = str(effect.get("keyword") or TURTLE_DUCK_KEYWORD)
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        intent = TurtleDuckIntent(
            source_ref=source_ref,
            controller=actor,
            base_power=base_power,
            keyword=keyword,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. Desperate Plea additional cost (sacrifice a creature)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DesperatePleaAdditionalCostChoiceHandler:
    operation: str = DESPERATE_PLEA_ADDITIONAL_COST_OP
    handler_id: str = DESPERATE_PLEA_ADDITIONAL_COST_HANDLER_ID
    schema_version: int = 1
    family: str = "casting.additional_cost.sacrifice_creature"
    rule_references: tuple[str, ...] = ("118.8", "701.17")
    capability_dependencies: tuple[str, ...] = (DESPERATE_PLEA_ADDITIONAL_COST_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_47_version",
        "_actor",
        "_source_ref",
    )
    reads_paths: tuple[str, ...] = ("players.zones.battlefield",)
    replay_fixture: str = "desperate_plea_additional_cost_sacrifice"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_47_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_47_version for {DESPERATE_PLEA_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        raw_sac = effect.get("legal_sacrifice_refs")
        if raw_sac is not None:
            legal_sac = tuple(str(r) for r in raw_sac if r)
        else:
            legal_sac = legal_controlled_creatures(context, actor)

        continuation = FrozenMap(
            {
                "op": DESPERATE_PLEA_ADDITIONAL_COST_OP,
                "p2_b5_47_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
            }
        )

        if not legal_sac:
            intent = DesperatePleaAdditionalCostIntent(
                source_ref=source_ref,
                controller=actor,
                sacrificed_ref="",
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_creature_to_sacrifice",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose a creature you control to sacrifice for {DESPERATE_PLEA_NAME}.",
            choice=ObjectChoice(
                field_name="sacrificed_ref",
                legal_refs=legal_sac,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": DESPERATE_PLEA_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_sacrifice_refs": legal_sac,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=continuation,
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_47_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_47_version for {DESPERATE_PLEA_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        raw_sac = effect.get("legal_sacrifice_refs")
        if raw_sac is not None:
            legal_sac = {str(r) for r in raw_sac if r}
        else:
            legal_sac = set(legal_controlled_creatures(context, actor))

        if not isinstance(response, Mapping):
            raise SemanticChoiceError(
                f"{DESPERATE_PLEA_NAME}: expected mapping response, got {type(response).__name__}"
            )
        sac_ref = str(response.get("sacrificed_ref") or "")
        if not sac_ref or sac_ref not in legal_sac:
            raise SemanticChoiceError(
                f"{DESPERATE_PLEA_NAME}: illegal sacrifice creature {sac_ref!r}"
            )

        intent = DesperatePleaAdditionalCostIntent(
            source_ref=source_ref,
            controller=actor,
            sacrificed_ref=sac_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 3. Desperate Plea (modal: reanimate / destroy / both)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DesperatePleaChoiceHandler:
    operation: str = DESPERATE_PLEA_OP
    handler_id: str = DESPERATE_PLEA_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.modal_reanimate_or_destroy"
    rule_references: tuple[str, ...] = ("115.1", "118.8", "400.7", "608.2", "700.2", "701.7")
    capability_dependencies: tuple[str, ...] = (DESPERATE_PLEA_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_47_version",
        "_actor",
        "_source_ref",
        "sacrifice_paid",
        "sacrificed_power",
    )
    reads_paths: tuple[str, ...] = (
        "players.zones.graveyard",
        "players.zones.battlefield",
        "players.stats",
    )
    replay_fixture: str = "desperate_plea_modal_resolution"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_47_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_47_version for {DESPERATE_PLEA_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))

        rider = desperate_plea_sacrifice_record(context, actor, source_ref)
        sacrifice_paid = bool(effect.get("sacrifice_paid", rider.get("paid", False) if rider else False))
        sacrificed_power = int(
            effect.get("sacrificed_power", rider.get("sacrificed_power", 0) if rider else 0)
        )

        raw_gy = effect.get("legal_graveyard_refs")
        gy_refs = (
            tuple(str(r) for r in raw_gy if r)
            if raw_gy is not None
            else legal_graveyard_creature_refs(context, actor)
        )
        raw_bf = effect.get("legal_battlefield_refs")
        bf_refs = (
            tuple(str(r) for r in raw_bf if r)
            if raw_bf is not None
            else legal_battlefield_creatures(context)
        )
        raw_modes = effect.get("legal_modes")
        if raw_modes is not None:
            legal_modes = tuple(str(m) for m in raw_modes if m)
        else:
            legal_modes = legal_desperate_plea_modes(
                context,
                actor,
                graveyard_refs=gy_refs,
                battlefield_refs=bf_refs,
            )

        continuation = FrozenMap(
            {
                "op": DESPERATE_PLEA_OP,
                "p2_b5_47_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "sacrifice_paid": sacrifice_paid,
                "sacrificed_power": sacrificed_power,
            }
        )

        if not legal_modes:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                auto_continue=AutoContinue(
                    reason="no_legal_modes",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose one or both modes for {DESPERATE_PLEA_NAME}.",
            choice=ScalarChoice(
                field_name="mode",
                legal_values=legal_modes,
            ),
            public_context=FrozenMap(
                {
                    "card_name": DESPERATE_PLEA_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "sacrifice_paid": sacrifice_paid,
                    "sacrificed_power": sacrificed_power,
                    "legal_modes": legal_modes,
                    "legal_graveyard_refs": gy_refs,
                    "legal_battlefield_refs": bf_refs,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=continuation,
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_47_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_47_version for {DESPERATE_PLEA_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))

        rider = desperate_plea_sacrifice_record(context, actor, source_ref)
        sacrifice_paid = bool(effect.get("sacrifice_paid", rider.get("paid", False) if rider else False))
        sacrificed_power = int(
            effect.get("sacrificed_power", rider.get("sacrificed_power", 0) if rider else 0)
        )

        raw_gy = effect.get("legal_graveyard_refs")
        gy_refs = (
            tuple(str(r) for r in raw_gy if r)
            if raw_gy is not None
            else legal_graveyard_creature_refs(context, actor)
        )
        raw_bf = effect.get("legal_battlefield_refs")
        bf_refs = (
            tuple(str(r) for r in raw_bf if r)
            if raw_bf is not None
            else legal_battlefield_creatures(context)
        )
        legal_modes = set(
            legal_desperate_plea_modes(
                context,
                actor,
                graveyard_refs=gy_refs,
                battlefield_refs=bf_refs,
            )
        )

        if not isinstance(response, Mapping):
            raise SemanticChoiceError(
                f"{DESPERATE_PLEA_NAME}: expected mapping response, got {type(response).__name__}"
            )

        mode = str(response.get("mode") or "")
        if mode not in legal_modes:
            raise SemanticChoiceError(
                f"{DESPERATE_PLEA_NAME}: illegal mode {mode!r}"
            )

        reanimate_target_ref = str(response.get("reanimate_target_ref") or "")
        if mode in (DP_MODE_REANIMATE, DP_MODE_BOTH):
            if not reanimate_target_ref or reanimate_target_ref not in set(gy_refs):
                raise SemanticChoiceError(
                    f"{DESPERATE_PLEA_NAME}: mode {mode!r} requires a legal graveyard creature target_ref"
                )
        else:
            reanimate_target_ref = ""

        destroy_target_ref = str(response.get("destroy_target_ref") or "")
        if mode in (DP_MODE_DESTROY, DP_MODE_BOTH):
            if not destroy_target_ref or destroy_target_ref not in set(bf_refs):
                raise SemanticChoiceError(
                    f"{DESPERATE_PLEA_NAME}: mode {mode!r} requires a legal battlefield creature target_ref"
                )
        else:
            destroy_target_ref = ""

        intent = DesperatePleaIntent(
            source_ref=source_ref,
            controller=actor,
            mode=mode,
            reanimate_target_ref=reanimate_target_ref,
            destroy_target_ref=destroy_target_ref,
            sacrifice_paid=sacrifice_paid,
            sacrificed_power=sacrificed_power,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_47_CHOICE_HANDLERS: tuple[Any, ...] = (
    TurtleDuckChoiceHandler(),
    DesperatePleaAdditionalCostChoiceHandler(),
    DesperatePleaChoiceHandler(),
)


# === p2_b7_19_choices ===
def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected single object ref for '{field_name}', got {response!r}"
    )


def _extract_optional_ref(response: Any, field_name: str) -> str | None:
    if response is None:
        return None
    if isinstance(response, str):
        cleaned = response.strip()
        return cleaned if cleaned else None
    if isinstance(response, (list, tuple)):
        if len(response) == 0:
            return None
        if len(response) == 1 and isinstance(response[0], str):
            cleaned = response[0].strip()
            return cleaned if cleaned else None
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        return None
    raise SemanticChoiceError(
        f"Expected optional object ref for '{field_name}', got {response!r}"
    )


@dataclass(frozen=True)
class ExperimentalOverloadChoiceHandler:
    handler_id: str = EXPERIMENTAL_OVERLOAD_HANDLER_ID
    operation: str = EXPERIMENTAL_OVERLOAD_OP
    capability: str = EXPERIMENTAL_OVERLOAD_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 111.3",
        "CR 404.1",
        "CR 406.1",
        "CR 608.2",
        "CR 701.10",
    )
    capability_dependencies: tuple[str, ...] = (EXPERIMENTAL_OVERLOAD_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_oid = str(
            effect.get("source_object_id")
            or getattr(item, "card_object_id", None)
            or getattr(item, "source_object_id", "")
            or ""
        )
        gy_refs = graveyard_instant_sorcery_refs(host_or_query, controller)
        if not gy_refs:
            intent = ExperimentalOverloadIntent(
                controller=controller,
                source_ref=source_ref,
                return_card_ref=None,
                source_object_id=source_oid,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_instant_or_sorcery_in_graveyard"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["source_object_id"] = source_oid
        request = SemanticChoiceRequest(
            prompt=(
                f"{EXPERIMENTAL_OVERLOAD_NAME}: You may return an instant or sorcery card "
                "from your graveyard to your hand."
            ),
            choice=ObjectChoice(
                field_name="return_card_ref",
                zones=("graveyard",),
                legal_refs=gy_refs,
                minimum=0,
                maximum=min(1, len(gy_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": EXPERIMENTAL_OVERLOAD_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "x_value": len(gy_refs),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(continuation),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_oid = str(
            effect.get("source_object_id")
            or getattr(item, "card_object_id", None)
            or getattr(item, "source_object_id", "")
            or ""
        )
        chosen_ref = _extract_optional_ref(response, "return_card_ref")
        if chosen_ref is not None and chosen_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal graveyard card choice for {EXPERIMENTAL_OVERLOAD_NAME}: {chosen_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                ExperimentalOverloadIntent(
                    controller=controller,
                    source_ref=source_ref,
                    return_card_ref=chosen_ref,
                    source_object_id=source_oid,
                ),
            ),
        )


@dataclass(frozen=True)
class PollywogSymbioteCostReductionChoiceHandler:
    handler_id: str = POLLYWOG_SYMBIOTE_COST_HANDLER_ID
    operation: str = POLLYWOG_SYMBIOTE_COST_OP
    capability: str = POLLYWOG_SYMBIOTE_COST_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 601.2f",
        "CR 702.140a",
    )
    capability_dependencies: tuple[str, ...] = (POLLYWOG_SYMBIOTE_COST_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        spell_ref = str(effect.get("spell_ref") or "")
        spell_card = _card_by_ref(host_or_query, spell_ref) if spell_ref else None
        if "qualifying_spell" in effect:
            qualifying = bool(effect["qualifying_spell"])
            reduction = 1 if qualifying else 0
        else:
            reduction = pollywog_symbiote_cost_reduction(
                host_or_query,
                controller,
                spell_card,
                spell_types=tuple(effect.get("spell_types") or ()),
                has_mutate=effect.get("has_mutate"),
                per_source=True,
            )
            qualifying = reduction > 0
        intent = PollywogSymbioteCostReductionIntent(
            controller=controller,
            source_ref=source_ref,
            spell_ref=spell_ref,
            reduction=reduction,
            qualifying_spell=qualifying,
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(
                reason="mutate_cost_reduced" if qualifying else "not_mutate_creature_spell"
            ),
            continuation_effect=FrozenMap({}),
            preparation_intents=(intent,),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError(
            f"{POLLYWOG_SYMBIOTE_NAME} cost reduction has no interactive choice to complete"
        )


@dataclass(frozen=True)
class PollywogSymbioteLootChoiceHandler:
    handler_id: str = POLLYWOG_SYMBIOTE_LOOT_HANDLER_ID
    operation: str = POLLYWOG_SYMBIOTE_LOOT_OP
    capability: str = POLLYWOG_SYMBIOTE_LOOT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 121.1",
        "CR 603.2",
        "CR 603.4",
        "CR 701.8",
        "CR 702.140a",
    )
    capability_dependencies: tuple[str, ...] = (POLLYWOG_SYMBIOTE_LOOT_CAPABILITY,)

    def _is_qualifying(
        self,
        host_or_query: Any,
        controller: str,
        effect: Mapping[str, Any],
    ) -> bool:
        if "qualifying_spell" in effect:
            return bool(effect["qualifying_spell"])
        spell_ref = str(effect.get("spell_ref") or "")
        if not spell_ref:
            return True
        spell_card = _card_by_ref(host_or_query, spell_ref)
        return pollywog_symbiote_should_trigger(
            host_or_query,
            controller,
            spell_card,
            spell_controller=effect.get("spell_controller"),
            spell_types=tuple(effect.get("spell_types") or ()),
            has_mutate=effect.get("has_mutate"),
        )

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        spell_ref = str(effect.get("spell_ref") or "")
        qualifying = self._is_qualifying(host_or_query, controller, effect)
        if not qualifying:
            intent = PollywogSymbioteDrawIntent(
                controller=controller,
                source_ref=source_ref,
                spell_ref=spell_ref,
                qualifying_spell=False,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="pollywog_intervening_if_not_met"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )
        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["spell_ref"] = spell_ref
        request = SemanticChoiceRequest(
            prompt=f"{POLLYWOG_SYMBIOTE_NAME}: Draw a card, then discard a card.",
            choice=ScalarChoice(
                field_name="action",
                legal_values=("resolve",),
            ),
            public_context=FrozenMap(
                {
                    "card_name": POLLYWOG_SYMBIOTE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "spell_ref": spell_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(continuation),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        spell_ref = str(effect.get("spell_ref") or "")
        next_effect = FrozenMap(
            {
                "op": POLLYWOG_SYMBIOTE_DISCARD_OP,
                "controller": controller,
                "source_ref": source_ref,
            }
        )
        return SemanticChoiceCompletion(
            intents=(
                PollywogSymbioteDrawIntent(
                    controller=controller,
                    source_ref=source_ref,
                    spell_ref=spell_ref,
                    qualifying_spell=True,
                ),
            ),
            prepend_effects=(next_effect,),
        )


@dataclass(frozen=True)
class PollywogSymbioteDiscardChoiceHandler:
    handler_id: str = POLLYWOG_SYMBIOTE_DISCARD_HANDLER_ID
    operation: str = POLLYWOG_SYMBIOTE_DISCARD_OP
    capability: str = POLLYWOG_SYMBIOTE_LOOT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 121.1",
        "CR 603.2",
        "CR 603.4",
        "CR 701.8",
        "CR 702.140a",
    )
    capability_dependencies: tuple[str, ...] = (POLLYWOG_SYMBIOTE_LOOT_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        hand_refs = legal_hand_refs(host_or_query, controller)
        if not hand_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="empty_hand_no_discard"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{POLLYWOG_SYMBIOTE_NAME}: Discard a card.",
            choice=ObjectChoice(
                field_name="discard_ref",
                zones=("hand",),
                legal_refs=hand_refs,
                minimum=1,
                maximum=min(1, len(hand_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": POLLYWOG_SYMBIOTE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        discard_ref = _extract_single_ref(response, "discard_ref")
        if discard_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal discard choice for {POLLYWOG_SYMBIOTE_NAME}: {discard_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                PollywogSymbioteDiscardIntent(
                    controller=controller,
                    source_ref=source_ref,
                    discard_ref=discard_ref,
                ),
            ),
        )


P2_B7_19_CHOICE_HANDLERS = (
    ExperimentalOverloadChoiceHandler(),
    PollywogSymbioteCostReductionChoiceHandler(),
    PollywogSymbioteLootChoiceHandler(),
    PollywogSymbioteDiscardChoiceHandler(),
)


__all__ = [
    "P2_B3_02_CHOICE_HANDLERS",
    "ToymakersTrapGuessChoiceHandler",
    "ToymakersTrapOpponentChoiceHandler",
    "ToymakersTrapSecretChoiceHandler",
    "CryptekTargetChoiceHandler",
    "EpistolaryLibrarianCastChoiceHandler",
    "P2_B3_33_CHOICE_HANDLERS",
]
