"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-156`` (``p2-b4-36``).

1. ``MoonlightBargainChoiceHandler`` — Looks at the top five cards of the
   controller's library in top-to-bottom order. For each card, if the
   controller has at least 2 remaining life (after previously chosen 2-life
   payments in this resolution), prompts via ``ScalarChoice`` with legal
   values ``("pay_life", "graveyard")``. Cards that cannot be paid for are
   automatically routed to the graveyard without prompting. When all looked-at
   cards are decided, emits ``MoonlightBargainIntent``.

2. ``MythUnboundDrawChoiceHandler`` — Auto-continues the triggered draw ability
   and emits ``MythUnboundDrawIntent`` for the controller.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_36_runtime import (
    MOONLIGHT_BARGAIN_HANDLER_ID,
    MOONLIGHT_BARGAIN_LIFE_COST,
    MOONLIGHT_BARGAIN_LOOK_COUNT,
    MOONLIGHT_BARGAIN_NAME,
    MOONLIGHT_BARGAIN_OP,
    MYTH_UNBOUND_DRAW_HANDLER_ID,
    MYTH_UNBOUND_DRAW_OP,
    MYTH_UNBOUND_NAME,
    MoonlightBargainIntent,
    MythUnboundDrawIntent,
    player_life,
    top_library_refs,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


# ---------------------------------------------------------------------------
# 1. Moonlight Bargain
# ---------------------------------------------------------------------------

def _bargain_state(
    effect: Mapping[str, Any],
    query: Any,
) -> tuple[str, str, tuple[str, ...], int, tuple[str, ...], tuple[str, ...]]:
    actor = effect.get("_actor") or effect.get("player")
    if type(actor) is not str or not actor:
        raise SemanticChoiceError(f"{MOONLIGHT_BARGAIN_NAME} requires a valid controller")
    source_ref = effect.get("_source_ref") or effect.get("_stack_ref") or "moonlight_bargain"
    raw_looked = effect.get("_looked_refs")
    if raw_looked is None:
        looked = top_library_refs(query, actor, MOONLIGHT_BARGAIN_LOOK_COUNT)
    elif isinstance(raw_looked, (list, tuple)):
        looked = tuple(str(r) for r in raw_looked if isinstance(r, str) and r)
    else:
        raise SemanticChoiceError(f"{MOONLIGHT_BARGAIN_NAME} continuation _looked_refs is malformed")
    index = effect.get("_index", 0)
    if type(index) is not int or index < 0:
        raise SemanticChoiceError(f"{MOONLIGHT_BARGAIN_NAME} continuation _index is malformed")
    raw_pay = effect.get("_pay_refs", ())
    raw_gy = effect.get("_graveyard_refs", ())
    if not isinstance(raw_pay, (list, tuple)) or not isinstance(raw_gy, (list, tuple)):
        raise SemanticChoiceError(f"{MOONLIGHT_BARGAIN_NAME} continuation card lists are malformed")
    return (
        actor,
        str(source_ref),
        looked,
        index,
        tuple(str(r) for r in raw_pay),
        tuple(str(r) for r in raw_gy),
    )


@dataclass(frozen=True, slots=True)
class MoonlightBargainChoiceHandler:
    operation: str = MOONLIGHT_BARGAIN_OP
    handler_id: str = MOONLIGHT_BARGAIN_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("119.4", "608.2", "701.18")
    capability_dependencies: tuple[str, ...] = ()
    continuation_fields: tuple[str, ...] = (
        "p2_b4_36_version",
        "player",
        "_actor",
        "_source_ref",
        "_stack_ref",
        "_looked_refs",
        "_index",
        "_pay_refs",
        "_graveyard_refs",
    )
    private_data: tuple[str, ...] = ("_looked_refs",)
    projected_fields: tuple[str, ...] = (
        "prompt",
        "current_card_ref",
        "remaining_count",
        "remaining_life",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = ("MoonlightBargainIntent",)
    replay_fixture: str = "moonlight_bargain"
    test_modules: tuple[str, ...] = ()

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_36_version") != 1:
            raise SemanticChoiceError(f"{MOONLIGHT_BARGAIN_NAME} requires p2_b4_36_version == 1")
        actor, source_ref, looked, index, pay_refs, gy_refs = _bargain_state(
            effect,
            context.query,
        )
        current_life = player_life(context.query, actor)
        while index < len(looked):
            remaining_life = current_life - (MOONLIGHT_BARGAIN_LIFE_COST * len(pay_refs))
            current_ref = looked[index]
            if remaining_life < MOONLIGHT_BARGAIN_LIFE_COST:
                # CR 119.4: cannot pay 2 life; must put into graveyard.
                gy_refs = gy_refs + (current_ref,)
                index += 1
                continue
            cont = dict(effect)
            cont["_actor"] = actor
            cont["_source_ref"] = source_ref
            cont["_looked_refs"] = looked
            cont["_index"] = index
            cont["_pay_refs"] = pay_refs
            cont["_graveyard_refs"] = gy_refs
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{MOONLIGHT_BARGAIN_NAME}: Pay {MOONLIGHT_BARGAIN_LIFE_COST} life "
                        f"to put this card into your hand, or put it into your graveyard."
                    ),
                    choice=ScalarChoice(
                        field_name="decision",
                        legal_values=("pay_life", "graveyard"),
                    ),
                    visibility="actor_private",
                    public_context=FrozenMap(
                        {
                            "card_name": MOONLIGHT_BARGAIN_NAME,
                            "source_ref": source_ref,
                            "current_card_ref": current_ref,
                            "remaining_count": len(looked) - index,
                            "remaining_life": remaining_life,
                        }
                    ),
                ),
                continuation_effect=FrozenMap(cont),
            )

        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            auto_continue=AutoContinue(
                reason=(
                    f"{MOONLIGHT_BARGAIN_NAME}: all looked-at cards decided "
                    f"(pay={len(pay_refs)}, graveyard={len(gy_refs)})."
                ),
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect if hasattr(continuation, "effect") else continuation
        actor, source_ref, looked, index, pay_refs, gy_refs = _bargain_state(effect, query)
        if index >= len(looked):
            return SemanticChoiceCompletion(
                intents=(
                    MoonlightBargainIntent(
                        actor=actor,
                        source_ref=source_ref,
                        pay_refs=pay_refs,
                        graveyard_refs=gy_refs,
                    ),
                ),
                prepend_effects=(),
            )

        decision = response.get("decision")
        if decision not in ("pay_life", "graveyard"):
            raise SemanticChoiceError(
                f"{MOONLIGHT_BARGAIN_NAME}: decision must be 'pay_life' or 'graveyard'"
            )
        current_ref = looked[index]
        current_life = player_life(query, actor)
        remaining_life = current_life - (MOONLIGHT_BARGAIN_LIFE_COST * len(pay_refs))
        if decision == "pay_life":
            if remaining_life < MOONLIGHT_BARGAIN_LIFE_COST:
                raise SemanticChoiceError(
                    f"{MOONLIGHT_BARGAIN_NAME}: insufficient life to pay {MOONLIGHT_BARGAIN_LIFE_COST}"
                )
            pay_refs = pay_refs + (current_ref,)
        else:
            gy_refs = gy_refs + (current_ref,)
        index += 1

        # Auto-advance any trailing cards that can no longer be paid for.
        while index < len(looked):
            rem = current_life - (MOONLIGHT_BARGAIN_LIFE_COST * len(pay_refs))
            if rem < MOONLIGHT_BARGAIN_LIFE_COST:
                gy_refs = gy_refs + (looked[index],)
                index += 1
            else:
                break

        if index < len(looked):
            next_effect = dict(effect)
            next_effect["_actor"] = actor
            next_effect["_source_ref"] = source_ref
            next_effect["_looked_refs"] = looked
            next_effect["_index"] = index
            next_effect["_pay_refs"] = pay_refs
            next_effect["_graveyard_refs"] = gy_refs
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(FrozenMap(next_effect),),
            )

        return SemanticChoiceCompletion(
            intents=(
                MoonlightBargainIntent(
                    actor=actor,
                    source_ref=source_ref,
                    pay_refs=pay_refs,
                    graveyard_refs=gy_refs,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Myth Unbound (command-zone draw trigger)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MythUnboundDrawChoiceHandler:
    operation: str = MYTH_UNBOUND_DRAW_OP
    handler_id: str = MYTH_UNBOUND_DRAW_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("603.2", "603.6c", "903.9")
    capability_dependencies: tuple[str, ...] = ()
    continuation_fields: tuple[str, ...] = (
        "p2_b4_36_version",
        "player",
        "_actor",
        "_source_ref",
        "_commander_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ()
    mutation_path: tuple[str, ...] = ("MythUnboundDrawIntent",)
    replay_fixture: str = "myth_unbound_draw"
    test_modules: tuple[str, ...] = ()

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        del context
        if effect.get("p2_b4_36_version") != 1:
            raise SemanticChoiceError(f"{MYTH_UNBOUND_NAME} requires p2_b4_36_version == 1")
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            auto_continue=AutoContinue(
                reason=f"{MYTH_UNBOUND_NAME}: draw a card when commander enters command zone.",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del response, query
        effect = continuation.effect if hasattr(continuation, "effect") else continuation
        actor = effect.get("_actor") or effect.get("player")
        if type(actor) is not str or not actor:
            raise SemanticChoiceError(f"{MYTH_UNBOUND_NAME} requires a valid controller")
        source_ref = str(effect.get("_source_ref") or "myth_unbound")
        commander_ref = str(effect.get("_commander_ref") or "")
        return SemanticChoiceCompletion(
            intents=(
                MythUnboundDrawIntent(
                    actor=actor,
                    source_ref=source_ref,
                    commander_ref=commander_ref,
                    count=1,
                ),
            ),
            prepend_effects=(),
        )


P2_B4_36_CHOICE_HANDLERS: tuple[Any, ...] = (
    MoonlightBargainChoiceHandler(),
    MythUnboundDrawChoiceHandler(),
)
