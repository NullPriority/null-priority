"""Stage B semantic choice handlers for P2 Bundle ``p2-b3-21`` (``p2-sb-81``).

1. ``WoodwurmAttackChoiceHandler`` — controller privately chooses up to one
   permanent card with mana value X or less from among the top X cards of their
   library (where X is the attacking creature's power) to put onto the
   battlefield; the rest are put on the bottom of their library in a random order.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_21_runtime import (
    EMERGENT_WOODWURM_NAME,
    WOODWURM_ATTACK_CHOICE_HANDLER_ID,
    WOODWURM_ATTACK_DEPS,
    WOODWURM_ATTACK_OP,
    WoodwurmAttackCommitIntent,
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
class WoodwurmAttackChoiceHandler:
    requires_round_responder: bool = False
    operation: str = WOODWURM_ATTACK_OP
    handler_id: str = WOODWURM_ATTACK_CHOICE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("508.1", "701.13", "202.3", "401.4")
    capability_dependencies: tuple[str, ...] = WOODWURM_ATTACK_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_21_version",
        "controller",
        "stack_ref",
        "source_ref",
        "max_mana_value",
        "looked_refs",
        "eligible_refs",
    )
    private_data: tuple[str, ...] = ("looked_refs", "eligible_refs")
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("WoodwurmAttackCommitIntent",)
    replay_fixture: str = "emergent-woodwurm-attack"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_81",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or context.stack_controller)
        if context.actor != controller or controller not in context.query.active_seats:
            raise SemanticChoiceError("Only the attacking creature's controller chooses from the looked cards")

        stack_ref = str(effect.get("stack_ref") or "")
        source_ref = str(effect.get("source_ref") or "") or None
        max_mv = int(effect.get("max_mana_value", 0))
        looked_refs = tuple(str(r) for r in (effect.get("looked_refs") or ()))
        eligible_refs = tuple(dict.fromkeys(str(r) for r in (effect.get("eligible_refs") or ())))

        cont = FrozenMap({
            "op": self.operation,
            "p2_b3_21_version": 1,
            "controller": controller,
            "stack_ref": stack_ref,
            "source_ref": source_ref or "",
            "max_mana_value": max_mv,
            "looked_refs": looked_refs,
            "eligible_refs": eligible_refs,
        })

        if max_mv <= 0 or not looked_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=cont,
                auto_continue=AutoContinue(reason=f"{EMERGENT_WOODWURM_NAME}: no cards to look at."),
            )

        if not eligible_refs:
            intent = WoodwurmAttackCommitIntent(
                actor=controller,
                stack_ref=stack_ref,
                looked_refs=looked_refs,
                chosen_ref=None,
                max_mana_value=max_mv,
                source_ref=source_ref,
                reason=EMERGENT_WOODWURM_NAME,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=cont,
                auto_continue=AutoContinue(
                    reason=f"{EMERGENT_WOODWURM_NAME}: no eligible permanent card with mana value {max_mv} or less; bottoming in random order.",
                ),
                preparation_intents=(intent,),
            )

        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{EMERGENT_WOODWURM_NAME}: You may put a permanent card with mana value "
                    f"{max_mv} or less from among the top {len(looked_refs)} card(s) of your "
                    f"library onto the battlefield. The rest go on the bottom in a random order."
                ),
                choice=ObjectChoice(
                    field_name="chosen_refs",
                    legal_refs=eligible_refs,
                    zones=("library",),
                    minimum=0,
                    maximum=1,
                    optional=True,
                    visibility="actor_private",
                    owner_relation="you",
                ),
            ),
            continuation_effect=cont,
        )

    def complete(self, continuation: Any, response: Mapping[str, Any], context: Any) -> SemanticChoiceCompletion:
        eff = dict(continuation.effect)
        controller = str(eff["controller"])
        stack_ref = str(eff["stack_ref"])
        source_ref = str(eff.get("source_ref") or "") or None
        max_mv = int(eff.get("max_mana_value", 0))
        looked_refs = tuple(str(r) for r in (eff.get("looked_refs") or ()))
        eligible_refs = set(str(r) for r in (eff.get("eligible_refs") or ()))

        raw = response.get("chosen_refs")
        if raw is None and "chosen_ref" in response:
            single = response.get("chosen_ref")
            raw = () if single in (None, "") else (single,)
        if raw is None and "value" in response:
            val = response.get("value")
            if isinstance(val, (list, tuple)):
                raw = val
            else:
                raw = () if val in (None, "") else (val,)
        if raw is None:
            raw = ()
        if not isinstance(raw, (list, tuple)):
            raise SemanticChoiceError(f"Expected sequence for chosen_refs, got {raw!r}")
        if len(raw) > 1:
            raise SemanticChoiceError(f"May choose at most one card, got {len(raw)}")
        chosen_ref = str(raw[0]) if raw else None
        if chosen_ref is not None and chosen_ref not in eligible_refs:
            raise SemanticChoiceError(f"Chosen card {chosen_ref!r} is not an eligible permanent card")

        intent = WoodwurmAttackCommitIntent(
            actor=controller,
            stack_ref=stack_ref,
            looked_refs=looked_refs,
            chosen_ref=chosen_ref,
            max_mana_value=max_mv,
            source_ref=source_ref,
            reason=EMERGENT_WOODWURM_NAME,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B3_21_CHOICE_HANDLERS: tuple[Any, ...] = (
    WoodwurmAttackChoiceHandler(),
)
