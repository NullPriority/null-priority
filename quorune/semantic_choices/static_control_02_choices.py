"""Consolidated P2 Stage B choices module: static_control_02_choices.

Bundles: p2_b4_53_choices, p2_b7_29_choices, p2_b7_31_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.static_control_mystic_order_runtime import (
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
from .semantic_choice_helpers_01 import shared_resolve_actor_d65c6cbd as _resolve_actor
from ..semantic_runtime.static_control_10_runtime import (
    FIRES_FREE_CAST_CAPABILITY,
    FIRES_FREE_CAST_HANDLER_ID,
    FIRES_FREE_CAST_OP,
    FIRES_OF_INVENTION_NAME,
    FIRES_RESTRICTION_CAPABILITY,
    FIRES_RESTRICTION_HANDLER_ID,
    FIRES_RESTRICTION_OP,
    LUCKY_CLOVER_CAPABILITY,
    LUCKY_CLOVER_HANDLER_ID,
    LUCKY_CLOVER_NAME,
    LUCKY_CLOVER_OP,
    FiresOfInventionFreeCastIntent,
    FiresOfInventionRestrictionIntent,
    LuckyCloverCopyIntent,
    _resolve_adventure_spell_info,
    _resolve_is_your_turn,
    _resolve_spell_mana_value,
    _resolve_spells_cast_this_turn,
    can_cast_free_with_fires_of_invention,
    can_cast_under_fires_of_invention,
    count_controlled_lands,
)
from ..semantic_runtime.static_control_15_runtime import (
    PACK_MASTIFF_CAPABILITY,
    PACK_MASTIFF_HANDLER_ID,
    PACK_MASTIFF_NAME,
    PACK_MASTIFF_OP,
    WAKEROOT_ELEMENTAL_CAPABILITY,
    WAKEROOT_ELEMENTAL_HANDLER_ID,
    WAKEROOT_ELEMENTAL_NAME,
    WAKEROOT_ELEMENTAL_OP,
    PackMastiffPumpIntent,
    WakerootElementalAnimateIntent,
    _card_by_ref,
    is_land_controlled_by,
    legal_controlled_land_refs,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


# === p2_b4_53_choices ===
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


# === p2_b7_29_choices ===
def _extract_bool(response: Any, field_name: str) -> bool:
    if isinstance(response, bool):
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "selected"):
            if key in response:
                return _extract_bool(response.get(key), field_name)
    raise SemanticChoiceError(
        f"Expected bool response for '{field_name}', got {response!r}"
    )


def _extract_ref_tuple(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)):
        if not all(isinstance(r, str) for r in response):
            raise SemanticChoiceError(
                f"Expected string refs for '{field_name}', got {response!r}"
            )
        return tuple(response)
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "value", "choice"):
            if key in response:
                return _extract_ref_tuple(response.get(key), field_name)
    raise SemanticChoiceError(
        f"Expected ref response for '{field_name}', got {type(response).__name__}"
    )


class FiresOfInventionRestrictionChoiceHandler:
    handler_id: str = FIRES_RESTRICTION_HANDLER_ID
    operation: str = FIRES_RESTRICTION_OP
    capability: str = FIRES_RESTRICTION_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 101.2", "CR 601.2", "CR 604.2", "CR 613.1")
    capability_dependencies: tuple[str, ...] = (FIRES_RESTRICTION_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        is_your_turn = _resolve_is_your_turn(host_or_query, controller, effect, item)
        spells_cast = _resolve_spells_cast_this_turn(host_or_query, controller, effect, item)
        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        cont["is_your_turn"] = is_your_turn
        cont["spells_cast_this_turn"] = spells_cast
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="static_cast_restriction_evaluated"),
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest | None,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        is_your_turn = _resolve_is_your_turn(host_or_query, controller, effect, item)
        spells_cast = _resolve_spells_cast_this_turn(host_or_query, controller, effect, item)
        can_cast, reason = can_cast_under_fires_of_invention(
            host_or_query,
            controller,
            is_your_turn=is_your_turn,
            spells_cast_this_turn=spells_cast,
        )
        return SemanticChoiceCompletion(
            intents=(
                FiresOfInventionRestrictionIntent(
                    controller=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                    is_your_turn=is_your_turn,
                    spells_cast_this_turn=spells_cast,
                    can_cast=can_cast,
                    reason=reason,
                ),
            ),
            prepend_effects=(),
        )


class FiresOfInventionFreeCastChoiceHandler:
    handler_id: str = FIRES_FREE_CAST_HANDLER_ID
    operation: str = FIRES_FREE_CAST_OP
    capability: str = FIRES_FREE_CAST_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 118.9", "CR 202.3", "CR 601.2b", "CR 604.2")
    capability_dependencies: tuple[str, ...] = (FIRES_FREE_CAST_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        ctx = getattr(item, "context", None)
        ctx_map = ctx if isinstance(ctx, Mapping) else {}
        card_ref = str(effect.get("card_ref") or ctx_map.get("card_ref") or "")
        mana_value = _resolve_spell_mana_value(host_or_query, effect, item)
        land_count = (
            int(effect["land_count"])
            if isinstance(effect.get("land_count"), int)
            and not isinstance(effect.get("land_count"), bool)
            else count_controlled_lands(host_or_query, controller)
        )
        is_your_turn = _resolve_is_your_turn(host_or_query, controller, effect, item)
        spells_cast = _resolve_spells_cast_this_turn(host_or_query, controller, effect, item)

        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        cont["card_ref"] = card_ref
        if mana_value is not None:
            cont["mana_value"] = mana_value
        cont["land_count"] = land_count
        cont["is_your_turn"] = is_your_turn
        cont["spells_cast_this_turn"] = spells_cast

        if mana_value is None:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_spell_candidate"),
                continuation_effect=FrozenMap(cont),
            )
        allowed, reason = can_cast_free_with_fires_of_invention(
            host_or_query,
            controller,
            mana_value,
            is_your_turn=is_your_turn,
            spells_cast_this_turn=spells_cast,
            land_count=land_count,
        )
        if not allowed:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason=str(reason or "not_eligible")),
                continuation_effect=FrozenMap(cont),
            )
        request = SemanticChoiceRequest(
            prompt=(
                f"{FIRES_OF_INVENTION_NAME}: cast {card_ref or 'spell'} "
                f"(MV {int(mana_value) if float(mana_value).is_integer() else mana_value} "
                f"<= {land_count} lands) without paying its mana cost?"
            ),
            choice=ScalarChoice(
                field_name="cast_without_paying",
                legal_values=(True, False),
            ),
            public_context=FrozenMap(
                {
                    "card_name": FIRES_OF_INVENTION_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "card_ref": card_ref,
                    "mana_value": mana_value,
                    "land_count": land_count,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest | None,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        ctx = getattr(item, "context", None)
        ctx_map = ctx if isinstance(ctx, Mapping) else {}
        card_ref = str(effect.get("card_ref") or ctx_map.get("card_ref") or "")
        mana_value = _resolve_spell_mana_value(host_or_query, effect, item)
        land_count = (
            int(effect["land_count"])
            if isinstance(effect.get("land_count"), int)
            and not isinstance(effect.get("land_count"), bool)
            else count_controlled_lands(host_or_query, controller)
        )
        is_your_turn = _resolve_is_your_turn(host_or_query, controller, effect, item)
        spells_cast = _resolve_spells_cast_this_turn(host_or_query, controller, effect, item)

        if mana_value is None:
            return SemanticChoiceCompletion(
                intents=(
                    FiresOfInventionFreeCastIntent(
                        controller=controller,
                        source_ref=source_ref,
                        source_object_id=source_object_id,
                        card_ref=card_ref,
                        mana_value=None,
                        land_count=land_count,
                        use_free_cast=False,
                        allowed=False,
                        reason="no_spell_candidate",
                    ),
                ),
                prepend_effects=(),
            )
        allowed, reason = can_cast_free_with_fires_of_invention(
            host_or_query,
            controller,
            mana_value,
            is_your_turn=is_your_turn,
            spells_cast_this_turn=spells_cast,
            land_count=land_count,
        )
        if request is None or not allowed:
            return SemanticChoiceCompletion(
                intents=(
                    FiresOfInventionFreeCastIntent(
                        controller=controller,
                        source_ref=source_ref,
                        source_object_id=source_object_id,
                        card_ref=card_ref,
                        mana_value=mana_value,
                        land_count=land_count,
                        use_free_cast=False,
                        allowed=allowed,
                        reason=reason,
                    ),
                ),
                prepend_effects=(),
            )
        use_free_cast = _extract_bool(response, "cast_without_paying")
        return SemanticChoiceCompletion(
            intents=(
                FiresOfInventionFreeCastIntent(
                    controller=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                    card_ref=card_ref,
                    mana_value=mana_value,
                    land_count=land_count,
                    use_free_cast=use_free_cast,
                    allowed=True,
                    reason=None,
                ),
            ),
            prepend_effects=(),
        )


class LuckyCloverChoiceHandler:
    handler_id: str = LUCKY_CLOVER_HANDLER_ID
    operation: str = LUCKY_CLOVER_OP
    capability: str = LUCKY_CLOVER_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 603.2", "CR 707.10", "CR 707.10c", "CR 715.3")
    capability_dependencies: tuple[str, ...] = (LUCKY_CLOVER_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        spell_ref, spell_label, eligible, orig_targets, legal_targets = (
            _resolve_adventure_spell_info(host_or_query, effect, item)
        )
        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        cont["spell_ref"] = spell_ref
        cont["spell_label"] = spell_label
        cont["is_adventure_eligible"] = eligible
        cont["original_targets"] = list(orig_targets)
        cont["legal_target_refs"] = list(legal_targets)

        if not eligible:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="not_adventure_instant_or_sorcery"),
                continuation_effect=FrozenMap(cont),
            )
        if not legal_targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_new_targets_available"),
                continuation_effect=FrozenMap(cont),
            )
        request = SemanticChoiceRequest(
            prompt=(
                f"{LUCKY_CLOVER_NAME}: you may choose a new target for the copy "
                f"of {spell_label}."
            ),
            choice=ObjectChoice(
                field_name="new_target_ref",
                zones=("battlefield", "stack", "graveyard", "exile", "hand"),
                legal_refs=legal_targets,
                minimum=0,
                maximum=min(1, len(legal_targets)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": LUCKY_CLOVER_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "spell_ref": spell_ref,
                    "spell_label": spell_label,
                    "original_targets": orig_targets,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest | None,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        spell_ref, spell_label, eligible, orig_targets, _legal_targets = (
            _resolve_adventure_spell_info(host_or_query, effect, item)
        )
        base_id = str(getattr(item, "stack_id", "") or source_ref or "clover")
        copy_stack_id = f"{base_id}:lucky_clover_copy"
        copy_ref = f"{source_ref or base_id}:copy"

        if not eligible:
            return SemanticChoiceCompletion(
                intents=(
                    LuckyCloverCopyIntent(
                        controller=controller,
                        source_ref=source_ref,
                        source_object_id=source_object_id,
                        spell_ref=spell_ref,
                        spell_label=spell_label,
                        copy_stack_id=copy_stack_id,
                        copy_ref=copy_ref,
                        original_targets=orig_targets,
                        chosen_targets=(),
                        changed_targets=False,
                        copied=False,
                        reason="not_adventure_instant_or_sorcery",
                    ),
                ),
                prepend_effects=(),
            )
        if request is None:
            return SemanticChoiceCompletion(
                intents=(
                    LuckyCloverCopyIntent(
                        controller=controller,
                        source_ref=source_ref,
                        source_object_id=source_object_id,
                        spell_ref=spell_ref,
                        spell_label=spell_label,
                        copy_stack_id=copy_stack_id,
                        copy_ref=copy_ref,
                        original_targets=orig_targets,
                        chosen_targets=orig_targets,
                        changed_targets=False,
                        copied=True,
                        reason="kept_original_targets",
                    ),
                ),
                prepend_effects=(),
            )
        legal_refs = tuple(request.choice.legal_refs)
        selected = _extract_ref_tuple(response, "new_target_ref")
        if len(selected) > 1:
            raise SemanticChoiceError(
                f"Too many target refs for {LUCKY_CLOVER_NAME}: {selected!r}"
            )
        for ref in selected:
            if ref not in legal_refs:
                raise SemanticChoiceError(
                    f"Illegal target ref for {LUCKY_CLOVER_NAME}: {ref!r}"
                )
        chosen_targets = selected if selected else orig_targets
        changed = bool(selected and selected != orig_targets)
        return SemanticChoiceCompletion(
            intents=(
                LuckyCloverCopyIntent(
                    controller=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                    spell_ref=spell_ref,
                    spell_label=spell_label,
                    copy_stack_id=copy_stack_id,
                    copy_ref=copy_ref,
                    original_targets=orig_targets,
                    chosen_targets=chosen_targets,
                    changed_targets=changed,
                    copied=True,
                    reason=None,
                ),
            ),
            prepend_effects=(),
        )


P2_B7_29_CHOICE_HANDLERS: tuple[Any, ...] = (
    FiresOfInventionRestrictionChoiceHandler(),
    FiresOfInventionFreeCastChoiceHandler(),
    LuckyCloverChoiceHandler(),
)


# === p2_b7_31_choices ===
def _extract_target_ref_response(response: Any) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in ("target_ref", "ref", "value", "choice"):
            if key in response:
                return _extract_target_ref_response(response[key])
    if isinstance(response, (list, tuple)) and len(response) == 1:
        return _extract_target_ref_response(response[0])
    raise SemanticChoiceError(
        f"Expected target land ref for '{WAKEROOT_ELEMENTAL_NAME}', got {response!r}"
    )


@dataclass(frozen=True)
class PackMastiffChoiceHandler:
    handler_id: str = PACK_MASTIFF_HANDLER_ID
    operation: str = PACK_MASTIFF_OP
    capability: str = PACK_MASTIFF_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 201.2",
        "CR 602.1",
        "CR 602.2",
        "CR 608.2g",
        "CR 613.4c",
    )
    capability_dependencies: tuple[str, ...] = (PACK_MASTIFF_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="pack_mastiff_pump_named_pack_mastiff"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                PackMastiffPumpIntent(
                    controller=controller,
                    source_ref=source_ref,
                    power_delta=1,
                    toughness_delta=0,
                ),
            ),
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
            f"{PACK_MASTIFF_NAME} has no interactive choice to complete"
        )


@dataclass(frozen=True)
class WakerootElementalChoiceHandler:
    handler_id: str = WAKEROOT_ELEMENTAL_HANDLER_ID
    operation: str = WAKEROOT_ELEMENTAL_OP
    capability: str = WAKEROOT_ELEMENTAL_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 205.1b",
        "CR 305.7",
        "CR 400.7",
        "CR 602.1",
        "CR 602.2",
        "CR 613.4b",
        "CR 702.10",
    )
    capability_dependencies: tuple[str, ...] = (WAKEROOT_ELEMENTAL_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = str(effect.get("target_ref") or "")

        if target_ref:
            target_card = _card_by_ref(host_or_query, target_ref)
            legal = is_land_controlled_by(host_or_query, target_card, controller)
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason=(
                        "wakeroot_elemental_animate_land"
                        if legal
                        else "wakeroot_elemental_illegal_or_missing_target"
                    )
                ),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    WakerootElementalAnimateIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                    ),
                ),
            )

        legal_refs = legal_controlled_land_refs(host_or_query, controller)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="wakeroot_elemental_no_legal_lands"
                ),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    WakerootElementalAnimateIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref="",
                    ),
                ),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        request = SemanticChoiceRequest(
            prompt=(
                f"{WAKEROOT_ELEMENTAL_NAME}: Choose target land you control to untap "
                f"and animate into a 5/5 Elemental creature with haste (still a land)."
            ),
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": WAKEROOT_ELEMENTAL_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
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
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = _extract_target_ref_response(response)
        if target_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal target land for {WAKEROOT_ELEMENTAL_NAME}: {target_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                WakerootElementalAnimateIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                ),
            ),
        )


P2_B7_31_CHOICE_HANDLERS = (
    PackMastiffChoiceHandler(),
    WakerootElementalChoiceHandler(),
)


__all__ = [
    "MysticBarrierChooseChoiceHandler",
    "MysticBarrierRestrictionChoiceHandler",
    "OrderOfSuccessionChooseChoiceHandler",
    "OrderOfSuccessionDirectionChoiceHandler",
    "P2_B4_53_CHOICE_HANDLERS",
]
