"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-173``
(``p2-b4-53``).

1. ``MysticBarrierChooseChoiceHandler`` — Prompts controller via
   ``ScalarChoice`` for ``"left"`` or ``"right"``, or auto-continues if
   pre-supplied; executes ``MysticBarrierChooseIntent``.
2. ``MysticBarrierRestrictionChoiceHandler`` — Static ability marker
   (auto-continue no-op; attack legality is queried via
   ``mystic_barrier_allowed_attack_defenders`` / ``mystic_barrier_can_attack``).
3. ``OrderOfSuccessionDirectionChoiceHandler`` — Prompts caster via
   ``ScalarChoice`` for ``"left"`` or ``"right"``; chains into sequential
   per-player creature choices (or resolves immediately if pre-supplied).
4. ``OrderOfSuccessionChooseChoiceHandler`` — Prompts each living player in
   turn in the chosen direction via ``ObjectChoice`` to pick a creature
   controlled by the next living player in that direction; when all players
   have chosen, emits ``OrderOfSuccessionResolveIntent`` to swap control
   simultaneously and indefinitely.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_53_runtime import (
    MYSTIC_BARRIER_CHOOSE_CAPABILITY,
    MYSTIC_BARRIER_CHOOSE_HANDLER_ID,
    MYSTIC_BARRIER_CHOOSE_OP,
    MYSTIC_BARRIER_NAME,
    MYSTIC_BARRIER_RESTRICTION_CAPABILITY,
    MYSTIC_BARRIER_RESTRICTION_HANDLER_ID,
    MYSTIC_BARRIER_RESTRICTION_OP,
    ORDER_OF_SUCCESSION_CAPABILITY,
    ORDER_OF_SUCCESSION_CHOOSE_HANDLER_ID,
    ORDER_OF_SUCCESSION_CHOOSE_OP,
    ORDER_OF_SUCCESSION_DIRECTION_HANDLER_ID,
    ORDER_OF_SUCCESSION_DIRECTION_OP,
    ORDER_OF_SUCCESSION_NAME,
    VALID_DIRECTIONS,
    MysticBarrierChooseIntent,
    OrderOfSuccessionResolveIntent,
    _card_by_object_id_or_ref,
    _current_turn_sequence,
    legal_creatures_for_controller,
    next_player_in_order,
    normalize_direction,
    seat_order_from,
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


def _extract_direction(response: Any) -> str:
    if isinstance(response, str):
        norm = normalize_direction(response)
        if norm is not None:
            return norm
    elif isinstance(response, Mapping):
        for key in ("direction", "value", "choice"):
            if key in response:
                norm = normalize_direction(response[key])
                if norm is not None:
                    return norm
    raise SemanticChoiceError(
        f"Direction choice must be 'left' or 'right', got: {response!r}"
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
            "chosen_ref",
            "object_ref",
            "selected_ref",
        ):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _resolve_source_ids(effect: Mapping[str, Any], context: Any) -> tuple[str, str]:
    source_ref = str(effect.get("_source_ref") or "")
    source_oid = str(effect.get("_source_object_id") or "")
    if source_ref and not source_oid:
        card = _card_by_object_id_or_ref(context, source_ref)
        if card is not None:
            source_oid = str(getattr(card, "object_id", "") or "")
    elif source_oid and not source_ref:
        card = _card_by_object_id_or_ref(context, source_oid)
        if card is not None:
            source_ref = str(getattr(card, "ref", "") or "")
    return source_oid, source_ref


def _resolve_actor(effect: Mapping[str, Any], context: Any) -> str:
    actor = str(effect.get("_actor") or effect.get("player") or getattr(context, "actor", "") or "")
    if actor == "$controller":
        return str(getattr(context, "actor", "") or "")
    return actor


def _build_next_order_effect(
    *,
    caster: str,
    source_oid: str,
    source_ref: str,
    direction: str,
    order: tuple[str, ...],
    step_index: int,
    chosen_map: Mapping[str, str],
) -> FrozenMap:
    return FrozenMap(
        {
            "op": ORDER_OF_SUCCESSION_CHOOSE_OP,
            "p2_b4_53_version": 1,
            "player": order[step_index],
            "_actor": order[step_index],
            "_caster": caster,
            "_source_object_id": source_oid,
            "_source_ref": source_ref,
            "direction": direction,
            "order": order,
            "step_index": step_index,
            "chosen_map": FrozenMap(dict(chosen_map)),
        }
    )


# ---------------------------------------------------------------------------
# 1. Mystic Barrier — choose left or right (ETB / upkeep trigger)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MysticBarrierChooseChoiceHandler:
    operation: str = MYSTIC_BARRIER_CHOOSE_OP
    handler_id: str = MYSTIC_BARRIER_CHOOSE_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.choose_direction_left_or_right"
    rule_references: tuple[str, ...] = ("400.7", "503.1", "603.2", "603.6a")
    capability_dependencies: tuple[str, ...] = (MYSTIC_BARRIER_CHOOSE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_53_version",
        "_actor",
        "_source_object_id",
        "_source_ref",
        "direction",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_directions",
    )
    mutation_path: tuple[str, ...] = ("cards.annotations", "players.stats")
    replay_fixture: str = "mystic_barrier_choose"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_173",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_53_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_53_version for Mystic Barrier")
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        turn_seq = _current_turn_sequence(context)

        if "direction" in effect and effect.get("direction") is not None:
            direction = _extract_direction(effect.get("direction"))
            intent = MysticBarrierChooseIntent(
                controller=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                direction=direction,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_direction",
                    prepend_effects=(),
                ),
            )

        choice = ScalarChoice(
            field_name="direction",
            legal_values=VALID_DIRECTIONS,
        )
        request = SemanticChoiceRequest(
            prompt=f"{MYSTIC_BARRIER_NAME}: Choose left or right.",
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": MYSTIC_BARRIER_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_directions": VALID_DIRECTIONS,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": MYSTIC_BARRIER_CHOOSE_OP,
                    "p2_b4_53_version": 1,
                    "_actor": actor,
                    "_source_object_id": source_oid,
                    "_source_ref": source_ref,
                }
            ),
            preparation_intents=(),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        turn_seq = _current_turn_sequence(context)
        direction = _extract_direction(response)
        intent = MysticBarrierChooseIntent(
            controller=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            direction=direction,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Mystic Barrier — static attack restriction marker
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MysticBarrierRestrictionChoiceHandler:
    operation: str = MYSTIC_BARRIER_RESTRICTION_OP
    handler_id: str = MYSTIC_BARRIER_RESTRICTION_HANDLER_ID
    schema_version: int = 1
    family: str = "static.attack_nearest_opponent_in_direction"
    rule_references: tuple[str, ...] = ("508.1c", "802.1")
    capability_dependencies: tuple[str, ...] = (MYSTIC_BARRIER_RESTRICTION_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_53_version",
        "_actor",
        "_source_object_id",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref")
    mutation_path: tuple[str, ...] = ()
    replay_fixture: str = "mystic_barrier_restriction"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_173",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_53_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_53_version for Mystic Barrier restriction"
            )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            preparation_intents=(),
            auto_continue=AutoContinue(
                reason="static_attack_restriction",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        return SemanticChoiceCompletion(intents=(), prepend_effects=())


# ---------------------------------------------------------------------------
# 3. Order of Succession — step 1: choose left or right
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class OrderOfSuccessionDirectionChoiceHandler:
    operation: str = ORDER_OF_SUCCESSION_DIRECTION_OP
    handler_id: str = ORDER_OF_SUCCESSION_DIRECTION_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.directional_creature_control_exchange"
    rule_references: tuple[str, ...] = ("101.4", "608.2", "613.1b", "801.1")
    capability_dependencies: tuple[str, ...] = (ORDER_OF_SUCCESSION_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_53_version",
        "_actor",
        "_source_object_id",
        "_source_ref",
        "direction",
        "choices",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "caster",
        "legal_directions",
    )
    mutation_path: tuple[str, ...] = ("cards.controller", "cards.annotations", "players.stats")
    replay_fixture: str = "order_of_succession_direction"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_173",)

    def _finish_direction(
        self,
        *,
        caster: str,
        source_oid: str,
        source_ref: str,
        direction: str,
        context: Any,
        presupplied_choices: Mapping[str, Any] | None = None,
    ) -> tuple[tuple[Any, ...], tuple[FrozenMap, ...]]:
        order = seat_order_from(context, caster, direction)
        turn_seq = _current_turn_sequence(context)
        if len(order) < 2:
            intent = OrderOfSuccessionResolveIntent(
                caster=caster,
                source_ref=source_ref,
                source_object_id=source_oid,
                direction=direction,
                seat_order=order,
                choices=(),
                turn_sequence=turn_seq,
            )
            return (intent,), ()

        if isinstance(presupplied_choices, Mapping):
            validated: list[tuple[str, str]] = []
            for idx, chooser in enumerate(order):
                raw_ref = presupplied_choices.get(chooser)
                if not raw_ref:
                    continue
                target_seat = next_player_in_order(order, idx)
                legal = legal_creatures_for_controller(context, target_seat or "")
                chosen_ref = str(raw_ref)
                if chosen_ref not in legal:
                    raise SemanticChoiceError(
                        f"Illegal creature choice for {chooser} from {target_seat}: {chosen_ref}"
                    )
                validated.append((chooser, chosen_ref))
            intent = OrderOfSuccessionResolveIntent(
                caster=caster,
                source_ref=source_ref,
                source_object_id=source_oid,
                direction=direction,
                seat_order=order,
                choices=tuple(validated),
                turn_sequence=turn_seq,
            )
            return (intent,), ()

        first_effect = _build_next_order_effect(
            caster=caster,
            source_oid=source_oid,
            source_ref=source_ref,
            direction=direction,
            order=order,
            step_index=0,
            chosen_map={},
        )
        return (), (first_effect,)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_53_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_53_version for Order of Succession"
            )
        caster = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)

        if "direction" in effect and effect.get("direction") is not None:
            direction = _extract_direction(effect.get("direction"))
            raw_choices = effect.get("choices")
            intents, prepend = self._finish_direction(
                caster=caster,
                source_oid=source_oid,
                source_ref=source_ref,
                direction=direction,
                context=context,
                presupplied_choices=raw_choices if isinstance(raw_choices, Mapping) else None,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=intents,
                auto_continue=AutoContinue(
                    reason="presupplied_direction",
                    prepend_effects=prepend,
                ),
            )

        choice = ScalarChoice(
            field_name="direction",
            legal_values=VALID_DIRECTIONS,
        )
        request = SemanticChoiceRequest(
            prompt=f"{ORDER_OF_SUCCESSION_NAME}: Choose left or right.",
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": ORDER_OF_SUCCESSION_NAME,
                    "source_ref": source_ref,
                    "caster": caster,
                    "legal_directions": VALID_DIRECTIONS,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": ORDER_OF_SUCCESSION_DIRECTION_OP,
                    "p2_b4_53_version": 1,
                    "_actor": caster,
                    "_source_object_id": source_oid,
                    "_source_ref": source_ref,
                }
            ),
            preparation_intents=(),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        caster = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        direction = _extract_direction(response)
        intents, prepend = self._finish_direction(
            caster=caster,
            source_oid=source_oid,
            source_ref=source_ref,
            direction=direction,
            context=context,
            presupplied_choices=None,
        )
        return SemanticChoiceCompletion(
            intents=intents,
            prepend_effects=prepend,
        )


# ---------------------------------------------------------------------------
# 4. Order of Succession — step 2: each player chooses a creature
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class OrderOfSuccessionChooseChoiceHandler:
    operation: str = ORDER_OF_SUCCESSION_CHOOSE_OP
    handler_id: str = ORDER_OF_SUCCESSION_CHOOSE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.directional_creature_control_exchange_step"
    rule_references: tuple[str, ...] = ("101.4", "608.2", "613.1b", "801.1")
    capability_dependencies: tuple[str, ...] = (ORDER_OF_SUCCESSION_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_53_version",
        "_actor",
        "_caster",
        "_source_object_id",
        "_source_ref",
        "direction",
        "order",
        "step_index",
        "chosen_map",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "chooser",
        "target_player",
        "direction",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = ("cards.controller", "cards.annotations", "players.stats")
    replay_fixture: str = "order_of_succession_choose"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_173",)

    def _advance(
        self,
        *,
        effect: Mapping[str, Any],
        chooser: str,
        chosen_ref: str | None,
        context: Any,
    ) -> tuple[tuple[Any, ...], tuple[FrozenMap, ...]]:
        caster = str(effect.get("_caster") or chooser)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        direction = _extract_direction(effect.get("direction"))
        order = tuple(str(s) for s in (effect.get("order") or ()))
        step_index = int(effect.get("step_index", 0) or 0)
        raw_map = effect.get("chosen_map")
        chosen_map: dict[str, str] = (
            {str(k): str(v) for k, v in raw_map.items() if v}
            if isinstance(raw_map, Mapping)
            else {}
        )
        if chosen_ref:
            chosen_map[chooser] = chosen_ref

        next_index = step_index + 1
        if next_index < len(order):
            next_effect = _build_next_order_effect(
                caster=caster,
                source_oid=source_oid,
                source_ref=source_ref,
                direction=direction,
                order=order,
                step_index=next_index,
                chosen_map=chosen_map,
            )
            return (), (next_effect,)

        ordered_choices = tuple(
            (seat, chosen_map[seat]) for seat in order if seat in chosen_map
        )
        intent = OrderOfSuccessionResolveIntent(
            caster=caster,
            source_ref=source_ref,
            source_object_id=source_oid,
            direction=direction,
            seat_order=order,
            choices=ordered_choices,
            turn_sequence=_current_turn_sequence(context),
        )
        return (intent,), ()

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_53_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_53_version for Order of Succession choice"
            )
        chooser = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        caster = str(effect.get("_caster") or chooser)
        direction = _extract_direction(effect.get("direction"))
        order = tuple(str(s) for s in (effect.get("order") or ()))
        step_index = int(effect.get("step_index", 0) or 0)
        target_player = next_player_in_order(order, step_index)

        if target_player is None:
            intents, prepend = self._advance(
                effect=effect,
                chooser=chooser,
                chosen_ref=None,
                context=context,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=intents,
                auto_continue=AutoContinue(
                    reason="no_next_player",
                    prepend_effects=prepend,
                ),
            )

        legal = legal_creatures_for_controller(context, target_player)
        if not legal:
            intents, prepend = self._advance(
                effect=effect,
                chooser=chooser,
                chosen_ref=None,
                context=context,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=intents,
                auto_continue=AutoContinue(
                    reason="next_player_controls_no_creatures",
                    prepend_effects=prepend,
                ),
            )

        if "chosen_ref" in effect and effect.get("chosen_ref") is not None:
            chosen_ref = str(effect.get("chosen_ref"))
            if chosen_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal creature choice for {chooser} from {target_player}: {chosen_ref}"
                )
            intents, prepend = self._advance(
                effect=effect,
                chooser=chooser,
                chosen_ref=chosen_ref,
                context=context,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=intents,
                auto_continue=AutoContinue(
                    reason="presupplied_creature_choice",
                    prepend_effects=prepend,
                ),
            )

        raw_map = effect.get("chosen_map")
        chosen_map = FrozenMap(
            {str(k): str(v) for k, v in raw_map.items() if v}
            if isinstance(raw_map, Mapping)
            else {}
        )
        choice = ObjectChoice(
            field_name="chosen_ref",
            legal_refs=legal,
            zones=("battlefield",),
            minimum=1,
            maximum=1,
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"{ORDER_OF_SUCCESSION_NAME}: Choose a creature controlled by "
                f"{target_player}."
            ),
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": ORDER_OF_SUCCESSION_NAME,
                    "source_ref": source_ref,
                    "chooser": chooser,
                    "target_player": target_player,
                    "direction": direction,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": ORDER_OF_SUCCESSION_CHOOSE_OP,
                    "p2_b4_53_version": 1,
                    "_actor": chooser,
                    "_caster": caster,
                    "_source_object_id": source_oid,
                    "_source_ref": source_ref,
                    "direction": direction,
                    "order": order,
                    "step_index": step_index,
                    "chosen_map": chosen_map,
                }
            ),
            preparation_intents=(),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        chooser = _resolve_actor(effect, context)
        order = tuple(str(s) for s in (effect.get("order") or ()))
        step_index = int(effect.get("step_index", 0) or 0)
        target_player = next_player_in_order(order, step_index)
        legal = legal_creatures_for_controller(context, target_player or "")
        chosen_ref = _extract_optional_ref(response, "chosen_ref")
        if chosen_ref is None or chosen_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal creature choice for {chooser} from {target_player}: {chosen_ref!r}"
            )
        intents, prepend = self._advance(
            effect=effect,
            chooser=chooser,
            chosen_ref=chosen_ref,
            context=context,
        )
        return SemanticChoiceCompletion(
            intents=intents,
            prepend_effects=prepend,
        )


P2_B4_53_CHOICE_HANDLERS = (
    MysticBarrierChooseChoiceHandler(),
    MysticBarrierRestrictionChoiceHandler(),
    OrderOfSuccessionDirectionChoiceHandler(),
    OrderOfSuccessionChooseChoiceHandler(),
)

__all__ = [
    "MysticBarrierChooseChoiceHandler",
    "MysticBarrierRestrictionChoiceHandler",
    "OrderOfSuccessionChooseChoiceHandler",
    "OrderOfSuccessionDirectionChoiceHandler",
    "P2_B4_53_CHOICE_HANDLERS",
]
