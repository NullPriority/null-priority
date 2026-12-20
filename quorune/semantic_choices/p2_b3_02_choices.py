"""Stage B semantic choice handlers for P2 Batch ``p2-b3-02`` (``p2-sb-62``).

1. ``ToymakersTrapSecretChoiceHandler`` — controller secretly chooses a number
   between 1 and 5 that hasn't been chosen yet for this permanent object.
   Auto-continues if all 5 numbers have already been chosen.
2. ``ToymakersTrapOpponentChoiceHandler`` — in multiplayer (2+ living opponents),
   controller chooses which living opponent will guess. Auto-continues if 0 or 1.
3. ``ToymakersTrapGuessChoiceHandler`` — chosen opponent guesses a number
   between 1 and 5. Strictly hidden-info safe: the secret number is NEVER
   present in the handler's effect, continuation, prompt, or payload.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_02_runtime import (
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

__all__ = [
    "P2_B3_02_CHOICE_HANDLERS",
    "ToymakersTrapGuessChoiceHandler",
    "ToymakersTrapOpponentChoiceHandler",
    "ToymakersTrapSecretChoiceHandler",
]
