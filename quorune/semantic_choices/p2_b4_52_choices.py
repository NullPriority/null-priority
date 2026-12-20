"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-172``
(``p2-b4-52``).

1. ``MarathEtbCountersChoiceHandler`` — Auto-continues with the amount of mana
   spent to cast Marath so it enters with that many +1/+1 counters (CR 122.6,
   CR 614.1c).
2. ``MarathActivatedChoiceHandler`` — Handles Marath's modal ``{X}``, remove X
   +1/+1 counters ability (X >= 1): put X +1/+1 counters on target creature,
   deal X damage to any target, or create an X/X green Elemental creature token.
3. ``MayaelActivatedChoiceHandler`` — Looks at the top five cards of the
   controller's library and prompts to optionally put one creature card with
   power 5 or greater onto the battlefield, putting the rest on the bottom in
   any order.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_52_runtime import (
    MARATH_ACT_CAPABILITY,
    MARATH_ACT_HANDLER_ID,
    MARATH_ACT_OP,
    MARATH_ETB_CAPABILITY,
    MARATH_ETB_HANDLER_ID,
    MARATH_ETB_OP,
    MARATH_MODES,
    MARATH_NAME,
    MAYAEL_CAPABILITY,
    MAYAEL_HANDLER_ID,
    MAYAEL_NAME,
    MAYAEL_OP,
    MarathActivatedIntent,
    MarathEtbCountersIntent,
    MayaelActivatedIntent,
    _card_by_ref,
    _current_turn_sequence,
    legal_any_targets_for_marath,
    legal_creatures_for_marath,
    mayael_top_five_and_eligible,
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


def _extract_optional_ref(response: Any, field_name: str) -> str | None:
    if response is None:
        return None
    if isinstance(response, str):
        return response or None
    if isinstance(response, (list, tuple)):
        for item in response:
            if item is not None and str(item):
                return str(item)
        return None
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "selected_refs",
            "target_refs",
            "refs",
            "target_ref",
            "chosen_ref",
            "object_ref",
            "selected_ref",
        ):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _extract_mode(response: Any) -> str:
    if isinstance(response, str):
        mode = response.strip().lower()
        if mode in MARATH_MODES:
            return mode
        raise SemanticChoiceError(f"Illegal {MARATH_NAME} mode: {response!r}")
    if isinstance(response, Mapping):
        for key in ("mode", "value", "choice"):
            if key in response and response[key] is not None:
                return _extract_mode(response[key])
    raise SemanticChoiceError(f"Unsupported mode response: {type(response).__name__}")


def _extract_bottom_order(response: Any) -> tuple[str, ...]:
    if isinstance(response, Mapping):
        raw = response.get("bottom_order")
        if isinstance(raw, (list, tuple)):
            return tuple(str(x) for x in raw if x)
    return ()


def _resolve_mana_spent(effect: Mapping[str, Any], context: Any, source_ref: str) -> int:
    if "mana_spent" in effect and effect["mana_spent"] is not None:
        return max(0, int(effect["mana_spent"]))
    card = _card_by_ref(context, source_ref)
    if card is not None:
        anns = getattr(card, "annotations", None)
        if isinstance(anns, Mapping):
            for key in ("mana_spent_to_cast", "total_mana_spent", "mana_spent"):
                if key in anns and anns[key] is not None:
                    return max(0, int(anns[key]))
    return 0


# ---------------------------------------------------------------------------
# 1. Marath, Will of the Wild — ETB counters equal to mana spent to cast it
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MarathEtbCountersChoiceHandler:
    operation: str = MARATH_ETB_OP
    handler_id: str = MARATH_ETB_HANDLER_ID
    schema_version: int = 1
    family: str = "static.etb.counters_equal_mana_spent"
    rule_references: tuple[str, ...] = (
        "107.3",
        "122.6",
        "601.2f",
        "614.1c",
    )
    capability_dependencies: tuple[str, ...] = (MARATH_ETB_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_52_version",
        "_actor",
        "_source_ref",
        "mana_spent",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "mana_spent",
    )
    mutation_path: tuple[str, ...] = ("state.cards.counters", "players.stats")
    replay_fixture: str = "marath_etb_counters_mana_spent"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_52_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b4_52_version for {MARATH_NAME} (ETB)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        mana_spent = _resolve_mana_spent(effect, context, source_ref)
        turn_seq = _current_turn_sequence(context)
        intent = MarathEtbCountersIntent(
            actor=actor,
            source_ref=source_ref,
            mana_spent=mana_spent,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": MARATH_ETB_OP,
                    "p2_b4_52_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "mana_spent": mana_spent,
                }
            ),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="deterministic_etb_counters",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_52_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b4_52_version for {MARATH_NAME} (ETB)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        mana_spent = _resolve_mana_spent(effect, context, source_ref)
        turn_seq = _current_turn_sequence(context)
        return SemanticChoiceCompletion(
            intents=(
                MarathEtbCountersIntent(
                    actor=actor,
                    source_ref=source_ref,
                    mana_spent=mana_spent,
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Marath, Will of the Wild — {X}, Remove X +1/+1 counters modal ability
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MarathActivatedChoiceHandler:
    operation: str = MARATH_ACT_OP
    handler_id: str = MARATH_ACT_HANDLER_ID
    schema_version: int = 1
    family: str = "activated.remove_x_counters_modal"
    rule_references: tuple[str, ...] = (
        "107.3",
        "111.1",
        "120.3",
        "122.1a",
        "602.2",
        "700.2",
    )
    capability_dependencies: tuple[str, ...] = (MARATH_ACT_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_52_version",
        "_actor",
        "_source_ref",
        "mode",
        "x_value",
        "target_ref",
        "cost_already_paid",
        "pay_mana_from_pool",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "mode",
        "x_value",
        "legal_modes",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "state.cards.counters",
        "state.cards.marked_damage",
        "players.life",
        "players.mana_pool",
        "players.zones.battlefield",
        "players.stats",
    )
    replay_fixture: str = "marath_activated_modal_x"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_52_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b4_52_version for {MARATH_NAME} (activated)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        x_value = int(effect.get("x_value", 0) or 0)
        if x_value < 1:
            raise SemanticChoiceError(f"{MARATH_NAME}: X can't be 0")
        cost_already_paid = bool(effect.get("cost_already_paid", False))
        pay_mana_from_pool = bool(effect.get("pay_mana_from_pool", True))
        turn_seq = _current_turn_sequence(context)

        raw_mode = effect.get("mode")
        if raw_mode is None:
            request = SemanticChoiceRequest(
                prompt=f"Choose a mode for {MARATH_NAME} (X={x_value}).",
                choice=ScalarChoice(
                    field_name="mode",
                    legal_values=MARATH_MODES,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": MARATH_NAME,
                        "source_ref": source_ref,
                        "controller": actor,
                        "x_value": x_value,
                        "legal_modes": MARATH_MODES,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(
                    {
                        "op": MARATH_ACT_OP,
                        "p2_b4_52_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "x_value": x_value,
                        "cost_already_paid": cost_already_paid,
                        "pay_mana_from_pool": pay_mana_from_pool,
                    }
                ),
                auto_continue=None,
            )

        mode = _extract_mode(raw_mode)
        if mode == "token":
            intent = MarathActivatedIntent(
                actor=actor,
                source_ref=source_ref,
                mode=mode,
                x_value=x_value,
                target_ref=None,
                cost_already_paid=cost_already_paid,
                pay_mana_from_pool=pay_mana_from_pool,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": MARATH_ACT_OP,
                        "p2_b4_52_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "mode": mode,
                        "x_value": x_value,
                        "target_ref": None,
                        "cost_already_paid": cost_already_paid,
                        "pay_mana_from_pool": pay_mana_from_pool,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="token_mode_no_target",
                    prepend_effects=(),
                ),
            )

        legal = (
            legal_creatures_for_marath(context)
            if mode == "counters"
            else legal_any_targets_for_marath(context)
        )
        if "target_ref" in effect and effect.get("target_ref"):
            target_ref = str(effect["target_ref"])
            if target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal target for {MARATH_NAME} ({mode}): {target_ref}"
                )
            intent = MarathActivatedIntent(
                actor=actor,
                source_ref=source_ref,
                mode=mode,
                x_value=x_value,
                target_ref=target_ref,
                cost_already_paid=cost_already_paid,
                pay_mana_from_pool=pay_mana_from_pool,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": MARATH_ACT_OP,
                        "p2_b4_52_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "mode": mode,
                        "x_value": x_value,
                        "target_ref": target_ref,
                        "cost_already_paid": cost_already_paid,
                        "pay_mana_from_pool": pay_mana_from_pool,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_target",
                    prepend_effects=(),
                ),
            )

        prompt = (
            f"Choose target creature to put {x_value} +1/+1 counter(s) on ({MARATH_NAME})."
            if mode == "counters"
            else f"Choose any target for {MARATH_NAME} to deal {x_value} damage to."
        )
        request = SemanticChoiceRequest(
            prompt=prompt,
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal,
                zones=("battlefield",) if mode == "counters" else ("battlefield", "players"),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": MARATH_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "mode": mode,
                    "x_value": x_value,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": MARATH_ACT_OP,
                    "p2_b4_52_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "mode": mode,
                    "x_value": x_value,
                    "cost_already_paid": cost_already_paid,
                    "pay_mana_from_pool": pay_mana_from_pool,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_52_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b4_52_version for {MARATH_NAME} (activated)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        x_value = int(effect.get("x_value", 0) or 0)
        if x_value < 1:
            raise SemanticChoiceError(f"{MARATH_NAME}: X can't be 0")
        cost_already_paid = bool(effect.get("cost_already_paid", False))
        pay_mana_from_pool = bool(effect.get("pay_mana_from_pool", True))
        turn_seq = _current_turn_sequence(context)

        if effect.get("mode") is None:
            mode = _extract_mode(response)
            target_ref = _extract_optional_ref(response, "target_ref") if mode != "token" else None
            if mode != "token" and target_ref is None:
                return SemanticChoiceCompletion(
                    intents=(),
                    prepend_effects=(
                        FrozenMap(
                            {
                                "op": MARATH_ACT_OP,
                                "p2_b4_52_version": 1,
                                "_actor": actor,
                                "_source_ref": source_ref,
                                "mode": mode,
                                "x_value": x_value,
                                "cost_already_paid": cost_already_paid,
                                "pay_mana_from_pool": pay_mana_from_pool,
                            }
                        ),
                    ),
                )
        else:
            mode = _extract_mode(effect["mode"])
            target_ref = _extract_optional_ref(response, "target_ref") if mode != "token" else None

        if mode != "token":
            legal = (
                legal_creatures_for_marath(context)
                if mode == "counters"
                else legal_any_targets_for_marath(context)
            )
            if target_ref is None or target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal target for {MARATH_NAME} ({mode}): {target_ref}"
                )

        return SemanticChoiceCompletion(
            intents=(
                MarathActivatedIntent(
                    actor=actor,
                    source_ref=source_ref,
                    mode=mode,
                    x_value=x_value,
                    target_ref=target_ref,
                    cost_already_paid=cost_already_paid,
                    pay_mana_from_pool=pay_mana_from_pool,
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 3. Mayael the Anima — top 5, optional creature with power >= 5 to BF
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MayaelActivatedChoiceHandler:
    operation: str = MAYAEL_OP
    handler_id: str = MAYAEL_HANDLER_ID
    schema_version: int = 1
    family: str = "activated.top_five_creature_power5"
    rule_references: tuple[str, ...] = (
        "401.2",
        "602.2",
        "608.2c",
        "701.1",
        "701.17",
    )
    capability_dependencies: tuple[str, ...] = (MAYAEL_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_52_version",
        "_actor",
        "_source_ref",
        "chosen_ref",
        "bottom_order",
        "cost_already_paid",
        "pay_mana_from_pool",
    )
    private_data: tuple[str, ...] = ("looked_refs",)
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "looked_count",
        "eligible_count",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.library",
        "players.zones.battlefield",
        "players.mana_pool",
        "players.stats",
    )
    replay_fixture: str = "mayael_top_five_creature_power5"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_52_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b4_52_version for {MAYAEL_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        cost_already_paid = bool(effect.get("cost_already_paid", False))
        pay_mana_from_pool = bool(effect.get("pay_mana_from_pool", True))
        raw_bottom = effect.get("bottom_order")
        bottom_order = tuple(str(x) for x in raw_bottom) if isinstance(raw_bottom, (list, tuple)) else ()
        turn_seq = _current_turn_sequence(context)

        top_refs, eligible_refs = mayael_top_five_and_eligible(context, actor)

        if "chosen_ref" in effect:
            raw_chosen = effect.get("chosen_ref")
            chosen_ref = str(raw_chosen) if raw_chosen else None
            if chosen_ref is not None and chosen_ref not in eligible_refs:
                raise SemanticChoiceError(
                    f"Illegal creature card for {MAYAEL_NAME}: {chosen_ref}"
                )
            intent = MayaelActivatedIntent(
                actor=actor,
                source_ref=source_ref,
                chosen_ref=chosen_ref,
                bottom_order=bottom_order,
                cost_already_paid=cost_already_paid,
                pay_mana_from_pool=pay_mana_from_pool,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": MAYAEL_OP,
                        "p2_b4_52_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "chosen_ref": chosen_ref,
                        "bottom_order": bottom_order,
                        "cost_already_paid": cost_already_paid,
                        "pay_mana_from_pool": pay_mana_from_pool,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_mayael_choice",
                    prepend_effects=(),
                ),
            )

        if not eligible_refs:
            intent = MayaelActivatedIntent(
                actor=actor,
                source_ref=source_ref,
                chosen_ref=None,
                bottom_order=bottom_order,
                cost_already_paid=cost_already_paid,
                pay_mana_from_pool=pay_mana_from_pool,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": MAYAEL_OP,
                        "p2_b4_52_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "chosen_ref": None,
                        "bottom_order": bottom_order,
                        "cost_already_paid": cost_already_paid,
                        "pay_mana_from_pool": pay_mana_from_pool,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_eligible_power5_creatures",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"You may choose a creature card with power 5 or greater to put "
                f"onto the battlefield ({MAYAEL_NAME})."
            ),
            choice=ObjectChoice(
                field_name="chosen_ref",
                legal_refs=eligible_refs,
                zones=("library",),
                minimum=0,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": MAYAEL_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "looked_count": len(top_refs),
                    "eligible_count": len(eligible_refs),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": MAYAEL_OP,
                    "p2_b4_52_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "bottom_order": bottom_order,
                    "cost_already_paid": cost_already_paid,
                    "pay_mana_from_pool": pay_mana_from_pool,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_52_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b4_52_version for {MAYAEL_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        cost_already_paid = bool(effect.get("cost_already_paid", False))
        pay_mana_from_pool = bool(effect.get("pay_mana_from_pool", True))
        _, eligible_refs = mayael_top_five_and_eligible(context, actor)
        chosen_ref = _extract_optional_ref(response, "chosen_ref")
        if chosen_ref is not None and chosen_ref not in eligible_refs:
            raise SemanticChoiceError(
                f"Illegal creature card for {MAYAEL_NAME}: {chosen_ref}"
            )
        bottom_order = _extract_bottom_order(response)
        if not bottom_order:
            raw_bottom = effect.get("bottom_order")
            if isinstance(raw_bottom, (list, tuple)):
                bottom_order = tuple(str(x) for x in raw_bottom if x)
        turn_seq = _current_turn_sequence(context)
        return SemanticChoiceCompletion(
            intents=(
                MayaelActivatedIntent(
                    actor=actor,
                    source_ref=source_ref,
                    chosen_ref=chosen_ref,
                    bottom_order=bottom_order,
                    cost_already_paid=cost_already_paid,
                    pay_mana_from_pool=pay_mana_from_pool,
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
        )


P2_B4_52_CHOICE_HANDLERS = (
    MarathEtbCountersChoiceHandler(),
    MarathActivatedChoiceHandler(),
    MayaelActivatedChoiceHandler(),
)
