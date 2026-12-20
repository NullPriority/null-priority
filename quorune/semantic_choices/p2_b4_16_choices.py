"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-136``
(``p2-b4-16``).

1. ``RecklessEndeavorChoiceHandler`` — Rolls two deterministic d12 results via
   ``plan_fixed_die_roll``. If the two results differ, prompts controller via
   ``ScalarChoice`` to pick index ``0`` or ``1`` for the damage dealt to each
   creature (the other result creates Treasure tokens). Auto-continues when
   both dice show the same number.
2. ``RevivifyChoiceHandler`` — Rolls a deterministic d20 via
   ``plan_fixed_die_roll`` and auto-continues with ``RevivifyIntent`` to add
   the count of creature cards put into the controller's graveyard from the
   battlefield this turn and return them to hand (1-14) or battlefield (15+).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_16_runtime import (
    RECKLESS_ENDEAVOR_CAPABILITY,
    RECKLESS_ENDEAVOR_HANDLER_ID,
    RECKLESS_ENDEAVOR_NAME,
    RECKLESS_ENDEAVOR_OP,
    REVIVIFY_CAPABILITY,
    REVIVIFY_HANDLER_ID,
    REVIVIFY_NAME,
    REVIVIFY_OP,
    RecklessEndeavorIntent,
    RevivifyIntent,
    revivify_eligible_creatures,
    roll_reckless_endeavor_dice,
    roll_revivify_d20,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_chosen_index(response: Any) -> int:
    if isinstance(response, Mapping):
        raw = response.get("chosen_index")
    elif type(response) is int:
        raw = response
    else:
        raise SemanticChoiceError(
            f"Unsupported choice response for Reckless Endeavor: {type(response).__name__}"
        )
    if type(raw) is not int or raw not in (0, 1):
        raise SemanticChoiceError(
            f"Reckless Endeavor chosen_index must be 0 or 1; got {raw!r}"
        )
    return raw


def _validate_die_pair(raw: Any) -> tuple[int, int] | None:
    if (
        isinstance(raw, (list, tuple))
        and len(raw) == 2
        and all(type(v) is int and 1 <= v <= 12 for v in raw)
    ):
        return (raw[0], raw[1])
    return None


# ---------------------------------------------------------------------------
# 1. Reckless Endeavor
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RecklessEndeavorChoiceHandler:
    operation: str = RECKLESS_ENDEAVOR_OP
    handler_id: str = RECKLESS_ENDEAVOR_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.roll_two_d12_damage_creatures_treasures"
    rule_references: tuple[str, ...] = ("111.10a", "120.3", "706.2")
    capability_dependencies: tuple[str, ...] = (RECKLESS_ENDEAVOR_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_16_version",
        "_actor",
        "_source_ref",
        "_die_results",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "die_results",
        "sides",
    )
    mutation_path: tuple[str, ...] = (
        "zones.battlefield",
        "cards.marked_damage",
        "annotations",
    )
    replay_fixture: str = "reckless-endeavor-two-d12"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_136",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_16_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_16_version for Reckless Endeavor"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        if not actor:
            raise SemanticChoiceError("Reckless Endeavor requires an actor")

        pair = _validate_die_pair(effect.get("_die_results"))
        if pair is None:
            pair = roll_reckless_endeavor_dice(
                context, seat=actor, source_ref=source_ref
            )

        cont = dict(effect)
        cont["_die_results"] = list(pair)

        if pair[0] == pair[1]:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(cont),
                preparation_intents=(
                    RecklessEndeavorIntent(
                        actor=actor,
                        source_ref=source_ref,
                        die_results=pair,
                        chosen_index=0,
                    ),
                ),
                auto_continue=AutoContinue(reason="identical_d12_results"),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Reckless Endeavor: rolled {pair[0]} and {pair[1]} on two d12. "
                "Choose which result is dealt as damage to each creature "
                "(the other result creates Treasure tokens)."
            ),
            choice=ScalarChoice(
                field_name="chosen_index",
                legal_values=(0, 1),
            ),
            public_context=FrozenMap(
                {
                    "card_name": RECKLESS_ENDEAVOR_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "die_results": pair,
                    "sides": 12,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        context: Any,
        response: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_16_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_16_version for Reckless Endeavor"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        pair = _validate_die_pair(effect.get("_die_results"))
        if pair is None:
            raise SemanticChoiceError(
                "Reckless Endeavor continuation requires valid _die_results pair"
            )
        chosen_index = _extract_chosen_index(response)
        return SemanticChoiceCompletion(
            intents=(
                RecklessEndeavorIntent(
                    actor=actor,
                    source_ref=source_ref,
                    die_results=pair,
                    chosen_index=chosen_index,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# 2. Revivify
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RevivifyChoiceHandler:
    operation: str = REVIVIFY_OP
    handler_id: str = REVIVIFY_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.roll_d20_return_creatures_died_this_turn"
    rule_references: tuple[str, ...] = ("400.7", "608.2", "706.2")
    capability_dependencies: tuple[str, ...] = (REVIVIFY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_16_version",
        "_actor",
        "_source_ref",
        "_natural_roll",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "natural_roll",
        "died_this_turn_count",
        "sides",
    )
    mutation_path: tuple[str, ...] = (
        "zones.graveyard",
        "zones.hand",
        "zones.battlefield",
        "annotations",
    )
    replay_fixture: str = "revivify-d20-died-this-turn"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_136",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_16_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_16_version for Revivify")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        if not actor:
            raise SemanticChoiceError("Revivify requires an actor")

        raw_roll = effect.get("_natural_roll")
        if type(raw_roll) is int and 1 <= raw_roll <= 20:
            natural_roll = raw_roll
        else:
            natural_roll = roll_revivify_d20(
                context, seat=actor, source_ref=source_ref
            )

        cont = dict(effect)
        cont["_natural_roll"] = natural_roll
        eligible_count = len(revivify_eligible_creatures(context, actor))
        reason = (
            "revivify_return_to_battlefield"
            if (natural_roll + eligible_count) >= 15
            else "revivify_return_to_hand"
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(cont),
            preparation_intents=(
                RevivifyIntent(
                    actor=actor,
                    source_ref=source_ref,
                    natural_roll=natural_roll,
                ),
            ),
            auto_continue=AutoContinue(reason=reason),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        context: Any,
        response: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError("Revivify has no interactive choice step")


P2_B4_16_CHOICE_HANDLERS = (
    RecklessEndeavorChoiceHandler(),
    RevivifyChoiceHandler(),
)
