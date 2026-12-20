"""Stage B semantic choice handlers for P2 Bundles ``p2-b2-37`` + ``p2-b2-38`` (``p2-sb-52``).

1. ``MidnightCrusaderShuttleVillainousChoiceHandler``:
   - Step 1 (``requires_round_responder=True``): Defending player chooses between
     ``sacrifice_creature`` and ``gain_control_attacking``. Per Scryfall ruling 2023-10-13,
     defending player can ALWAYS choose either option even if they control no creatures.
   - Step 2 (if defending player controls at least one creature):
     - ``sacrifice_creature``: defending player selects a creature they control to sacrifice.
     - ``gain_control_attacking``: trigger controller selects a creature defending player
       controls to gain control of until end of turn, tap, and put attacking defending player.
   - If defending player controls 0 creatures: ``AutoContinue`` with a legal no-op intent.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b2_37_runtime import (
    MidnightCrusaderShuttleIntent,
    OPTION_GAIN_CONTROL,
    OPTION_SACRIFICE,
    SHUTTLE_CHOICE_OP,
    SHUTTLE_DEPS,
    SHUTTLE_HANDLER_ID,
    SHUTTLE_NAME,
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


def _legal_creatures_controlled_by(query: Any, player: str) -> list[Any]:
    rows = query.objects(zones=("battlefield",), controller=player)
    legal: list[Any] = []
    for row in rows:
        if getattr(row, "phased_out", False):
            continue
        types = {str(t).casefold() for t in (getattr(row, "types", ()) or ())}
        if "creature" not in types:
            continue
        legal.append(row)
    return sorted(legal, key=lambda r: r.ref)


def _build_intent(
    effect: Mapping[str, Any],
    *,
    choice: str,
    selected_ref: str = "",
    selected_logical_id: str = "",
) -> MidnightCrusaderShuttleIntent:
    return MidnightCrusaderShuttleIntent(
        actor=str(effect["controller"]),
        stack_ref=str(effect["stack_ref"]),
        defending_player=str(effect["defending_player"]),
        choice=choice,
        selected_ref=selected_ref,
        selected_logical_id=selected_logical_id,
        source_object_id=str(effect.get("source_object_id") or ""),
        source_logical_object_id=str(effect.get("source_logical_object_id") or ""),
        reason=SHUTTLE_NAME,
    )


@dataclass(frozen=True, slots=True)
class MidnightCrusaderShuttleVillainousChoiceHandler:
    requires_round_responder: bool = True
    operation: str = SHUTTLE_CHOICE_OP
    handler_id: str = SHUTTLE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("508.4", "508.4c", "603.2", "608.2b", "701.17a", "701.55a", "701.55b")
    capability_dependencies: tuple[str, ...] = SHUTTLE_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_37_version",
        "controller",
        "stack_ref",
        "defending_player",
        "source_object_id",
        "source_logical_object_id",
        "chosen_option",
        "step",
        "_candidate_pairs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema")
    mutation_path: tuple[str, ...] = ("MidnightCrusaderShuttleIntent",)
    replay_fixture: str = "midnight-crusader-shuttle-villainous"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_52",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or context.stack_controller)
        defending = str(effect.get("defending_player") or "")
        if not defending or defending not in context.query.active_seats:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({**dict(effect), "controller": controller}),
                auto_continue=AutoContinue(reason="Defending player is no longer in the game."),
                preparation_intents=(),
            )

        step = str(effect.get("step") or "villainous_option")
        chosen_option = str(effect.get("chosen_option") or "")

        if step == "villainous_option":
            # Ruling 2023-10-13: defending player can ALWAYS choose either option.
            base = {
                **dict(effect),
                "controller": controller,
                "defending_player": defending,
                "step": "villainous_option",
            }
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{SHUTTLE_NAME}: Face a villainous choice — "
                        "sacrifice a creature of your choice, or your opponent gains control "
                        "of a creature of their choice you control until end of turn, taps it, "
                        "and it's attacking you."
                    ),
                    choice=ScalarChoice(
                        field_name="option",
                        legal_values=(OPTION_SACRIFICE, OPTION_GAIN_CONTROL),
                    ),
                    public_context=FrozenMap({
                        "defending_player": defending,
                        "controller": controller,
                        "step": "villainous_option",
                    }),
                ),
                continuation_effect=FrozenMap(base),
            )

        # Step 2: select creature based on chosen_option.
        creatures = _legal_creatures_controlled_by(context.query, defending)
        if not creatures:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({**dict(effect), "controller": controller}),
                auto_continue=AutoContinue(
                    reason=f"{defending} controls no creatures; villainous choice {chosen_option} is a no-op."
                ),
                preparation_intents=(_build_intent(effect, choice=chosen_option),),
            )

        refs = tuple(r.ref for r in creatures)
        pairs = tuple((r.ref, str(r.logical_object_id)) for r in creatures)
        prompt = (
            f"{SHUTTLE_NAME}: Sacrifice a creature you control."
            if chosen_option == OPTION_SACRIFICE
            else f"{SHUTTLE_NAME}: Choose a creature {defending} controls to gain control of until end of turn, tap, and put attacking {defending}."
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=prompt,
                choice=ObjectChoice(
                    field_name="creature",
                    legal_refs=refs,
                    zones=("battlefield",),
                    minimum=1,
                    maximum=1,
                    controller_relation="self" if chosen_option == OPTION_SACRIFICE else "opponent",
                ),
                public_context=FrozenMap({
                    "defending_player": defending,
                    "controller": controller,
                    "chosen_option": chosen_option,
                    "step": "select_creature",
                }),
            ),
            continuation_effect=FrozenMap({
                **dict(effect),
                "controller": controller,
                "defending_player": defending,
                "chosen_option": chosen_option,
                "step": "select_creature",
                "_candidate_pairs": pairs,
            }),
        )

    def complete(self, continuation: Any, response: Mapping[str, Any], context: Any) -> SemanticChoiceCompletion:
        effect = continuation.effect
        step = str(effect.get("step") or "villainous_option")
        controller = str(effect.get("controller") or context.stack_controller)
        defending = str(effect.get("defending_player") or "")

        if step == "villainous_option":
            chosen_raw = response.get("option") if isinstance(response, Mapping) else response
            chosen_option = str(chosen_raw or "")
            if chosen_option not in (OPTION_SACRIFICE, OPTION_GAIN_CONTROL):
                raise SemanticChoiceError(
                    f"Must choose exactly one of {OPTION_SACRIFICE!r} or {OPTION_GAIN_CONTROL!r}"
                )
            creatures = _legal_creatures_controlled_by(context.query, defending)
            if not creatures:
                return SemanticChoiceCompletion(
                    intents=(_build_intent(effect, choice=chosen_option),),
                )
            return SemanticChoiceCompletion(
                prepend_effects=(
                    FrozenMap({
                        "op": self.operation,
                        "p2_b2_37_version": 1,
                        "controller": controller,
                        "stack_ref": str(effect["stack_ref"]),
                        "defending_player": defending,
                        "source_object_id": str(effect.get("source_object_id") or ""),
                        "source_logical_object_id": str(effect.get("source_logical_object_id") or ""),
                        "chosen_option": chosen_option,
                        "step": "select_creature",
                    }),
                ),
            )

        # step == "select_creature"
        chosen_option = str(effect.get("chosen_option") or "")
        chosen_raw = response.get("creature") if isinstance(response, Mapping) else response
        if isinstance(chosen_raw, (list, tuple)):
            if len(chosen_raw) != 1:
                raise SemanticChoiceError("Must choose exactly one creature")
            ref = str(chosen_raw[0])
        else:
            ref = str(chosen_raw or "")
        pairs = {str(p[0]): str(p[1]) for p in (effect.get("_candidate_pairs") or ())}
        if ref not in pairs:
            raise SemanticChoiceError(f"Chosen creature {ref!r} is not legal for {SHUTTLE_NAME}")
        return SemanticChoiceCompletion(
            intents=(
                _build_intent(
                    effect,
                    choice=chosen_option,
                    selected_ref=ref,
                    selected_logical_id=pairs[ref],
                ),
            ),
        )


P2_B2_37_CHOICE_HANDLERS = (
    MidnightCrusaderShuttleVillainousChoiceHandler(),
)


__all__ = [
    "MidnightCrusaderShuttleVillainousChoiceHandler",
    "P2_B2_37_CHOICE_HANDLERS",
]
