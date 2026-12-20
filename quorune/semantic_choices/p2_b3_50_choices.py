"""Stage B semantic choice handlers for P2 Batch 3 ``p2-sb-110``
(``p2-b3-50``).

1. ``ProtectionRacketChoiceHandler`` — For each opponent in turn order,
   reveals the top card of the controller's library and prompts via
   ``ScalarChoice`` whether that opponent pays life equal to its mana value
   to exile it (otherwise it goes into the controller's hand). Remaining
   opponents are chained sequentially via ``prepend_effects``.
2. ``SizzlingSoloistChoiceHandler`` — Prompts controller via ``ObjectChoice``
   to choose a target creature an opponent controls; on resolution it can't
   block this turn, and on the second resolution this turn it also must attack
   during its controller's next combat phase if able.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_50_runtime import (
    PROTECTION_RACKET_CAPABILITY,
    PROTECTION_RACKET_HANDLER_ID,
    PROTECTION_RACKET_NAME,
    PROTECTION_RACKET_OP,
    SIZZLING_SOLOIST_CAPABILITY,
    SIZZLING_SOLOIST_HANDLER_ID,
    SIZZLING_SOLOIST_NAME,
    SIZZLING_SOLOIST_OP,
    ProtectionRacketIntent,
    SizzlingSoloistIntent,
    card_mana_value,
    legal_opponent_creatures,
    protection_racket_opponents_in_turn_order,
    top_library_card,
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


def _player_life(context_or_query: Any, player: str) -> int:
    state = getattr(context_or_query, "state", context_or_query)
    ps = state.players.get(player)
    return int(getattr(ps, "life", 0)) if ps is not None else 0


def _library_len(context_or_query: Any, player: str) -> int:
    state = getattr(context_or_query, "state", context_or_query)
    ps = state.players.get(player)
    if ps is None:
        return 0
    return len(ps.zones.get("library", ()))


# ---------------------------------------------------------------------------
# 1. Protection Racket — upkeep reveal & opponent pay-life choice
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ProtectionRacketChoiceHandler:
    operation: str = PROTECTION_RACKET_OP
    handler_id: str = PROTECTION_RACKET_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.upkeep_reveal_pay_life_or_hand"
    rule_references: tuple[str, ...] = ("119.4", "603.2", "701.16")
    capability_dependencies: tuple[str, ...] = (PROTECTION_RACKET_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_50_version",
        "_actor",
        "_source_ref",
        "_opponent",
        "_revealed_card_ref",
        "_mana_value",
        "_remaining_opponents",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "opponent",
        "controller",
        "revealed_card_ref",
        "revealed_card_name",
        "mana_value",
        "remaining_opponents",
    )
    mutation_path: tuple[str, ...] = ("life", "zones.library", "zones.exile", "zones.hand")
    replay_fixture: str = "protection-racket-upkeep"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_110",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b3_50_version") != 1:
            raise SemanticChoiceError("Protection Racket effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Protection Racket requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Protection Racket requires a valid source_ref")

        if "_remaining_opponents" in effect and effect.get("_remaining_opponents") is not None:
            opponents = tuple(effect["_remaining_opponents"])
        else:
            opponents = protection_racket_opponents_in_turn_order(context, actor)

        if not opponents:
            return AutoContinue(
                reason=f"{PROTECTION_RACKET_NAME}: no opponents",
                prepend_effects=(),
            )

        top_card = top_library_card(context, actor)
        if top_card is None:
            return AutoContinue(
                reason=f"{PROTECTION_RACKET_NAME}: controller library is empty",
                prepend_effects=(),
            )

        current_opponent = opponents[0]
        remaining = opponents[1:]
        mv = card_mana_value(context, top_card)
        opp_life = _player_life(context, current_opponent)

        can_pay = mv == 0 or opp_life >= mv
        legal_values: tuple[str, ...] = ("pay", "decline") if can_pay else ("decline",)

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_ref": source_ref,
                "_opponent": current_opponent,
                "_revealed_card_ref": top_card.ref,
                "_mana_value": mv,
                "_remaining_opponents": tuple(remaining),
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{PROTECTION_RACKET_NAME}: {current_opponent}, pay {mv} life to exile "
                    f"{top_card.printed_name}? Otherwise put it into {actor}'s hand."
                    if can_pay
                    else (
                        f"{PROTECTION_RACKET_NAME}: {current_opponent} cannot pay {mv} life "
                        f"(life {opp_life}); {top_card.printed_name} must go into {actor}'s hand."
                    )
                ),
                choice=ScalarChoice(
                    field_name="pay_life",
                    legal_values=legal_values,
                    value_type="string",
                    nonempty=True,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": PROTECTION_RACKET_NAME,
                        "source_ref": source_ref,
                        "opponent": current_opponent,
                        "controller": actor,
                        "revealed_card_ref": top_card.ref,
                        "revealed_card_name": top_card.printed_name,
                        "mana_value": mv,
                        "remaining_opponents": remaining,
                    }
                ),
            ),
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        if not isinstance(response, Mapping) or "pay_life" not in response:
            raise SemanticChoiceError("Protection Racket requires a 'pay_life' response")
        decision = response["pay_life"]
        if decision not in ("pay", "decline"):
            raise SemanticChoiceError(
                f"Protection Racket 'pay_life' must be 'pay' or 'decline', got {decision!r}"
            )

        actor = continuation["_actor"]
        source_ref = continuation["_source_ref"]
        opponent = continuation["_opponent"]
        revealed_card_ref = continuation["_revealed_card_ref"]
        mv = int(continuation["_mana_value"])
        remaining = tuple(continuation.get("_remaining_opponents") or ())

        pay = decision == "pay"
        if pay and mv > 0 and _player_life(query, opponent) < mv:
            raise SemanticChoiceError(
                f"{opponent} does not have enough life ({_player_life(query, opponent)}) to pay {mv}"
            )

        intent = ProtectionRacketIntent(
            actor=actor,
            source_ref=source_ref,
            opponent=opponent,
            pay_life=pay,
            revealed_card_ref=revealed_card_ref,
            mana_value=mv,
        )

        prepend: tuple[dict[str, Any], ...] = ()
        if remaining and _library_len(query, actor) > 1:
            prepend = (
                {
                    "op": PROTECTION_RACKET_OP,
                    "p2_b3_50_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_remaining_opponents": list(remaining),
                },
            )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=prepend,
        )


# ---------------------------------------------------------------------------
# 2. Sizzling Soloist — Alliance trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class SizzlingSoloistChoiceHandler:
    operation: str = SIZZLING_SOLOIST_OP
    handler_id: str = SIZZLING_SOLOIST_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.alliance_cant_block_and_goad_second"
    rule_references: tuple[str, ...] = ("508.1d", "509.1b", "603.2")
    capability_dependencies: tuple[str, ...] = (SIZZLING_SOLOIST_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_50_version",
        "_actor",
        "_source_ref",
        "_legal_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "legal_refs")
    mutation_path: tuple[str, ...] = ("continuous_effects", "annotations")
    replay_fixture: str = "sizzling-soloist-alliance"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_110",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b3_50_version") != 1:
            raise SemanticChoiceError("Sizzling Soloist effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Sizzling Soloist requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Sizzling Soloist requires a valid source_ref")

        legal_refs = legal_opponent_creatures(context, actor)
        if not legal_refs:
            return AutoContinue(
                reason=f"{SIZZLING_SOLOIST_NAME}: no legal opponent creature",
                prepend_effects=(),
            )

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_ref": source_ref,
                "_legal_refs": legal_refs,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{SIZZLING_SOLOIST_NAME}: Choose target creature an opponent controls "
                    "(can't block this turn; must attack next combat if second resolution this turn)."
                ),
                choice=ObjectChoice(
                    field_name="target_creature",
                    legal_refs=legal_refs,
                    zones=("battlefield",),
                    visibility="public",
                    minimum=1,
                    maximum=1,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": SIZZLING_SOLOIST_NAME,
                        "source_ref": source_ref,
                        "legal_refs": legal_refs,
                    }
                ),
            ),
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        if not isinstance(response, Mapping) or "target_creature" not in response:
            raise SemanticChoiceError("Sizzling Soloist requires a 'target_creature' response")
        raw = response["target_creature"]
        if isinstance(raw, (list, tuple)):
            if len(raw) != 1:
                raise SemanticChoiceError("Sizzling Soloist requires exactly one target creature")
            chosen = raw[0]
        else:
            chosen = raw
        if type(chosen) is not str or not chosen:
            raise SemanticChoiceError("Sizzling Soloist target_creature must be a non-empty ref string")

        legal_refs = tuple(continuation.get("_legal_refs") or ())
        if chosen not in legal_refs:
            raise SemanticChoiceError(
                f"Sizzling Soloist target {chosen!r} is not in legal refs {legal_refs!r}"
            )

        return SemanticChoiceCompletion(
            intents=(
                SizzlingSoloistIntent(
                    actor=continuation["_actor"],
                    source_ref=continuation["_source_ref"],
                    target_ref=chosen,
                ),
            )
        )


P2_B3_50_CHOICE_HANDLERS = (
    ProtectionRacketChoiceHandler(),
    SizzlingSoloistChoiceHandler(),
)
