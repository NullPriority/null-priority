"""Consolidated P2 Stage B choices module: p2_draw_library_05_choices.

Bundles: p2_b3_59_choices, p2_b5_51_choices, p2_b6_55_choices, p2_b7_37_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_draw_library_09_runtime import (
    COLLISION_OF_REALMS_CAPABILITY,
    COLLISION_OF_REALMS_HANDLER_ID,
    COLLISION_OF_REALMS_NAME,
    COLLISION_OF_REALMS_OP,
    STITCH_IN_TIME_CAPABILITY,
    STITCH_IN_TIME_HANDLER_ID,
    STITCH_IN_TIME_NAME,
    STITCH_IN_TIME_OP,
    CollisionOfRealmsIntent,
    StitchInTimeIntent,
)
from .model import (
    AutoContinue,
    SemanticChoiceError,
    SemanticChoicePreparation,
)
from ..semantic_runtime.p2_draw_library_07_runtime import (
    KATARA_TOPH_CAPABILITY,
    KATARA_TOPH_COUNTER_AMOUNT,
    KATARA_TOPH_COUNTER_TYPE,
    KATARA_TOPH_HANDLER_ID,
    KATARA_TOPH_NAME,
    KATARA_TOPH_OP,
    TALE_OF_MOMO_CAPABILITY,
    TALE_OF_MOMO_COST_CAPABILITY,
    TALE_OF_MOMO_COST_HANDLER_ID,
    TALE_OF_MOMO_COST_OP,
    TALE_OF_MOMO_GENERIC_REDUCTION,
    TALE_OF_MOMO_HANDLER_ID,
    TALE_OF_MOMO_NAME,
    TALE_OF_MOMO_OP,
    TALE_OF_MOMO_SEARCH_MODES,
    TaleOfKataraAndTophIntent,
    TaleOfMomoCostReductionIntent,
    TaleOfMomoIntent,
    _current_turn_sequence,
    creature_left_battlefield_this_turn,
    legal_tale_of_momo_candidates,
    tale_of_momo_cost_reduction,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from .p2_choice_helpers_1 import shared_extract_str_01e289f5 as _extract_str
from ..semantic_runtime.p2_draw_library_04_runtime import (
    CRY_CAPABILITY,
    CRY_HANDLER_ID,
    CRY_NAME,
    CRY_OP,
    TEST_CAPABILITY,
    TEST_EXILE_HANDLER_ID,
    TEST_EXILE_OP,
    TEST_HANDLER_ID,
    TEST_NAME,
    TEST_OP,
    CryOfTheCarnariumIntent,
    TestOfTalentsCounterIntent,
    TestOfTalentsExileIntent,
    _card_by_object_id_or_ref,
    _find_stack_item_by_ref,
    legal_instant_or_sorcery_spell_refs,
    matching_name_refs_for_player,
)
from ..semantic_runtime.p2_draw_library_06_runtime import (
    MOMIR_VIG_BLUE_CAPABILITY,
    MOMIR_VIG_BLUE_HANDLER_ID,
    MOMIR_VIG_BLUE_OP,
    MOMIR_VIG_GREEN_CAPABILITY,
    MOMIR_VIG_GREEN_HANDLER_ID,
    MOMIR_VIG_GREEN_OP,
    MOMIR_VIG_NAME,
    ORZHOV_PONTIFF_HAUNT_CAPABILITY,
    ORZHOV_PONTIFF_HAUNT_HANDLER_ID,
    ORZHOV_PONTIFF_HAUNT_OP,
    ORZHOV_PONTIFF_MODAL_CAPABILITY,
    ORZHOV_PONTIFF_MODAL_HANDLER_ID,
    ORZHOV_PONTIFF_MODAL_OP,
    ORZHOV_PONTIFF_MODE_DEBUFF_OTHERS,
    ORZHOV_PONTIFF_MODE_PUMP_OWN,
    ORZHOV_PONTIFF_NAME,
    MomirVigBlueRevealIntent,
    MomirVigGreenTutorIntent,
    OrzhovPontiffHauntIntent,
    OrzhovPontiffModalIntent,
    _battlefield_creature_refs,
    _library_creature_refs,
    _resolve_pontiff_mode,
    _resolve_spell_ref,
    _resolve_target_ref,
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


# === p2_b3_59_choices ===
@dataclass(frozen=True, slots=True)
class StitchInTimeChoiceHandler:
    operation: str = STITCH_IN_TIME_OP
    handler_id: str = STITCH_IN_TIME_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.coin_flip_extra_turn"
    rule_references: tuple[str, ...] = ("500.7", "705.1")
    capability_dependencies: tuple[str, ...] = (STITCH_IN_TIME_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_59_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref")
    mutation_path: tuple[str, ...] = ("turn_queue", "annotations")
    replay_fixture: str = "stitch-in-time"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_119",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_59_version") != 1:
            raise SemanticChoiceError("Stitch in Time effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Stitch in Time requires a valid actor")
        source_ref = effect.get("_source_ref")
        if not isinstance(source_ref, str):
            source_ref = ""
        intent = StitchInTimeIntent(
            actor=actor,
            source_ref=source_ref,
            reason=STITCH_IN_TIME_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=f"{STITCH_IN_TIME_NAME}: flip a coin for an extra turn",
            ),
        )

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        raise SemanticChoiceError("Stitch in Time does not pause for a player choice")


@dataclass(frozen=True, slots=True)
class CollisionOfRealmsChoiceHandler:
    operation: str = COLLISION_OF_REALMS_OP
    handler_id: str = COLLISION_OF_REALMS_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.shuffle_creatures_and_reveal_into_play"
    rule_references: tuple[str, ...] = ("701.20", "701.16", "101.4")
    capability_dependencies: tuple[str, ...] = (COLLISION_OF_REALMS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_59_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref")
    mutation_path: tuple[str, ...] = ("zones", "library")
    replay_fixture: str = "collision-of-realms"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_119",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_59_version") != 1:
            raise SemanticChoiceError("Collision of Realms effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Collision of Realms requires a valid actor")
        source_ref = effect.get("_source_ref")
        if not isinstance(source_ref, str):
            source_ref = ""
        intent = CollisionOfRealmsIntent(
            actor=actor,
            source_ref=source_ref,
            reason=COLLISION_OF_REALMS_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=f"{COLLISION_OF_REALMS_NAME}: shuffle owned creatures and reveal creature cards",
            ),
        )

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        raise SemanticChoiceError("Collision of Realms does not pause for a player choice")


P2_B3_59_CHOICE_HANDLERS = (
    StitchInTimeChoiceHandler(),
    CollisionOfRealmsChoiceHandler(),
)


# === p2_b5_51_choices ===
def _resolve_search_mode(effect: Mapping[str, Any], response: Mapping[str, Any] | None = None) -> str:
    raw = None
    if response is not None and "search_mode" in response:
        raw = response.get("search_mode")
    elif "search_mode" in effect:
        raw = effect.get("search_mode")
    if raw is None:
        return "library_and_graveyard"
    mode = str(raw).strip().lower()
    if mode not in TALE_OF_MOMO_SEARCH_MODES:
        raise SemanticChoiceError(
            f"Illegal search_mode for {TALE_OF_MOMO_NAME}: {raw!r} "
            f"(expected one of {', '.join(TALE_OF_MOMO_SEARCH_MODES)})"
        )
    return mode


def _searched_library_for_mode(
    search_mode: str,
    override: Any = None,
) -> bool:
    if isinstance(override, bool):
        if search_mode == "library" and not override:
            return True
        if search_mode == "graveyard" and override:
            return False
        return override
    return search_mode in ("library_and_graveyard", "library")


def _zones_for_mode(search_mode: str) -> tuple[str, ...]:
    if search_mode == "library":
        return ("library",)
    if search_mode == "graveyard":
        return ("graveyard",)
    return ("library", "graveyard")


# ---------------------------------------------------------------------------
# 1. Tale of Katara and Toph — granted first-tap +1/+1 counter trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TaleOfKataraAndTophChoiceHandler:
    operation: str = KATARA_TOPH_OP
    handler_id: str = KATARA_TOPH_HANDLER_ID
    schema_version: int = 1
    family: str = "static.grant_first_tap_counter_trigger"
    rule_references: tuple[str, ...] = ("122.1", "603.2", "613.1f", "701.21")
    capability_dependencies: tuple[str, ...] = (KATARA_TOPH_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_51_version",
        "_actor",
        "_source_ref",
        "creature_ref",
        "counter_type",
        "amount",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "creature_ref",
        "counter_type",
        "amount",
    )
    mutation_path: tuple[str, ...] = ("cards.counters",)
    replay_fixture: str = "tale_of_katara_and_toph_first_tap_counter"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_51_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_51_version for {KATARA_TOPH_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        creature_ref = _extract_str(effect, "creature_ref", "target_ref")
        counter_type = str(effect.get("counter_type") or KATARA_TOPH_COUNTER_TYPE)
        amount = int(effect.get("amount", KATARA_TOPH_COUNTER_AMOUNT) or KATARA_TOPH_COUNTER_AMOUNT)
        turn_seq = _current_turn_sequence(context)

        intent = TaleOfKataraAndTophIntent(
            actor=actor,
            source_ref=source_ref,
            creature_ref=creature_ref,
            counter_type=counter_type,
            amount=amount,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": KATARA_TOPH_OP,
                    "p2_b5_51_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "creature_ref": creature_ref,
                    "counter_type": counter_type,
                    "amount": amount,
                }
            ),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="mandatory_counter_trigger",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_51_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_51_version for {KATARA_TOPH_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        creature_ref = _extract_str(effect, "creature_ref", "target_ref") or _extract_str(
            response, "creature_ref", "target_ref"
        )
        counter_type = str(effect.get("counter_type") or KATARA_TOPH_COUNTER_TYPE)
        amount = int(effect.get("amount", KATARA_TOPH_COUNTER_AMOUNT) or KATARA_TOPH_COUNTER_AMOUNT)
        turn_seq = _current_turn_sequence(context)
        intent = TaleOfKataraAndTophIntent(
            actor=actor,
            source_ref=source_ref,
            creature_ref=creature_ref,
            counter_type=counter_type,
            amount=amount,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. Tale of Momo — conditional {2} cost reduction
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TaleOfMomoCostReductionChoiceHandler:
    operation: str = TALE_OF_MOMO_COST_OP
    handler_id: str = TALE_OF_MOMO_COST_HANDLER_ID
    schema_version: int = 1
    family: str = "casting.cost_reduction.creature_left_battlefield"
    rule_references: tuple[str, ...] = ("601.2f", "603.6c")
    capability_dependencies: tuple[str, ...] = (TALE_OF_MOMO_COST_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_51_version",
        "_actor",
        "_source_ref",
        "generic_reduction",
        "effective_mana_cost",
        "creature_left_bf",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "generic_reduction",
        "effective_mana_cost",
        "creature_left_bf",
    )
    mutation_path: tuple[str, ...] = ()
    replay_fixture: str = "tale_of_momo_cost_reduction"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_51_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_51_version for {TALE_OF_MOMO_NAME} (cost reduction)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        left_bf = creature_left_battlefield_this_turn(context, actor, turn_sequence=turn_seq)
        reduction = (
            int(effect.get("generic_reduction", TALE_OF_MOMO_GENERIC_REDUCTION))
            if left_bf
            else 0
        )
        effective_cost = "{W}" if reduction >= TALE_OF_MOMO_GENERIC_REDUCTION else "{2}{W}"

        intent = TaleOfMomoCostReductionIntent(
            actor=actor,
            source_ref=source_ref,
            generic_reduction=reduction,
            effective_mana_cost=effective_cost,
            creature_left_bf=left_bf,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": TALE_OF_MOMO_COST_OP,
                    "p2_b5_51_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "generic_reduction": reduction,
                    "effective_mana_cost": effective_cost,
                    "creature_left_bf": left_bf,
                }
            ),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="deterministic_cost_reduction",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_51_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_51_version for {TALE_OF_MOMO_NAME} (cost reduction)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        reduction = tale_of_momo_cost_reduction(context, actor, turn_sequence=turn_seq)
        left_bf = reduction > 0
        effective_cost = "{W}" if reduction >= TALE_OF_MOMO_GENERIC_REDUCTION else "{2}{W}"
        intent = TaleOfMomoCostReductionIntent(
            actor=actor,
            source_ref=source_ref,
            generic_reduction=reduction,
            effective_mana_cost=effective_cost,
            creature_left_bf=left_bf,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 3. Tale of Momo — search library and/or graveyard for Ally creature
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TaleOfMomoChoiceHandler:
    operation: str = TALE_OF_MOMO_OP
    handler_id: str = TALE_OF_MOMO_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.search_library_or_graveyard_ally_creature"
    rule_references: tuple[str, ...] = ("608.2", "701.19", "701.20")
    capability_dependencies: tuple[str, ...] = (TALE_OF_MOMO_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_51_version",
        "_actor",
        "_source_ref",
        "search_mode",
        "searched_library",
        "target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "search_mode",
        "searched_library",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.library",
        "players.zones.graveyard",
        "players.zones.hand",
    )
    replay_fixture: str = "tale_of_momo_search_ally"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_51_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_51_version for {TALE_OF_MOMO_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        search_mode = _resolve_search_mode(effect)
        searched_library = _searched_library_for_mode(
            search_mode, effect.get("searched_library")
        )
        legal = legal_tale_of_momo_candidates(
            context, actor, search_mode=search_mode
        )

        if "target_ref" in effect:
            target_ref = _extract_str(effect, "target_ref")
            if target_ref and target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal Ally creature target for {TALE_OF_MOMO_NAME}: {target_ref}"
                )
            intent = TaleOfMomoIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=target_ref,
                search_mode=search_mode,
                searched_library=searched_library,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": TALE_OF_MOMO_OP,
                        "p2_b5_51_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "search_mode": search_mode,
                        "searched_library": searched_library,
                        "target_ref": target_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_search_choice",
                    prepend_effects=(),
                ),
            )

        if not legal:
            intent = TaleOfMomoIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref="",
                search_mode=search_mode,
                searched_library=searched_library,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": TALE_OF_MOMO_OP,
                        "p2_b5_51_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "search_mode": search_mode,
                        "searched_library": searched_library,
                        "target_ref": "",
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_ally_creatures_in_searched_zones",
                    prepend_effects=(),
                ),
            )

        zones = _zones_for_mode(search_mode)
        request = SemanticChoiceRequest(
            prompt=(
                f"Search your {' and/or '.join(zones)} for an Ally creature card "
                f"to reveal and put into your hand ({TALE_OF_MOMO_NAME})."
            ),
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal,
                zones=zones,
                minimum=0,
                maximum=1,
                optional=True,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": TALE_OF_MOMO_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "search_mode": search_mode,
                    "searched_library": searched_library,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": TALE_OF_MOMO_OP,
                    "p2_b5_51_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "search_mode": search_mode,
                    "searched_library": searched_library,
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
        if effect.get("p2_b5_51_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_51_version for {TALE_OF_MOMO_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        resp_map = response if isinstance(response, Mapping) else None
        search_mode = _resolve_search_mode(effect, resp_map)
        override_lib = (
            resp_map.get("searched_library")
            if resp_map is not None and "searched_library" in resp_map
            else effect.get("searched_library")
        )
        searched_library = _searched_library_for_mode(search_mode, override_lib)
        legal = legal_tale_of_momo_candidates(
            context, actor, search_mode=search_mode
        )

        target_ref = _extract_str(response, "target_ref", "selected_refs", "refs")
        if target_ref and target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal Ally creature target for {TALE_OF_MOMO_NAME}: {target_ref}"
            )
        intent = TaleOfMomoIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            search_mode=search_mode,
            searched_library=searched_library,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_51_CHOICE_HANDLERS = (
    TaleOfKataraAndTophChoiceHandler(),
    TaleOfMomoCostReductionChoiceHandler(),
    TaleOfMomoChoiceHandler(),
)


# === p2_b6_55_choices ===
def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "ref", "target_ref", "value", "choice"):
            val = response.get(key)
            if isinstance(val, str):
                return val
    raise SemanticChoiceError(
        f"Expected single ref string response for '{field_name}', got {type(response).__name__}"
    )


def _extract_multi_refs(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        if response.lower() in ("", "none", "decline"):
            return ()
        return (response,)
    if isinstance(response, (list, tuple)):
        if not all(isinstance(r, str) for r in response):
            raise SemanticChoiceError("Multi-ref response entries must be strings")
        return tuple(response)
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_multi_refs(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected ref list response for '{field_name}', got {type(response).__name__}"
    )


class CryOfTheCarnariumHandler:
    handler_id: str = CRY_HANDLER_ID
    operation: str = CRY_OP
    capability: str = CRY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 400.7",
        "CR 608.2",
        "CR 613.4c",
        "CR 614.1a",
        "CR 700.4",
    )
    capability_dependencies: tuple[str, ...] = (CRY_CAPABILITY,)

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
        intent = CryOfTheCarnariumIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="cry_of_the_carnarium_no_choice"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(intent,),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        return SemanticChoiceCompletion(
            intents=(
                CryOfTheCarnariumIntent(
                    controller=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                ),
            ),
            prepend_effects=(),
        )


class TestOfTalentsTargetHandler:
    handler_id: str = TEST_HANDLER_ID
    operation: str = TEST_OP
    capability: str = TEST_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 121.1",
        "CR 608.2",
        "CR 701.5a",
        "CR 701.19a",
        "CR 701.20a",
    )
    capability_dependencies: tuple[str, ...] = (TEST_CAPABILITY,)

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
        exclude_stack_id = str(getattr(item, "stack_id", "") or "")
        prebound_target = str(effect.get("target_ref") or "")
        legal_refs = legal_instant_or_sorcery_spell_refs(
            host_or_query,
            exclude_object_id=source_object_id,
            exclude_stack_id=exclude_stack_id,
        )
        if prebound_target and prebound_target in legal_refs:
            legal_refs = (prebound_target,)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_instant_or_sorcery_spell_target"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(),
            )
        request = SemanticChoiceRequest(
            prompt=f"{TEST_NAME}: choose target instant or sorcery spell to counter.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal_refs,
                zones=("stack",),
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": TEST_NAME,
                    "controller": controller,
                    "source_ref": source_ref,
                    "legal_count": len(legal_refs),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(
                {
                    "op": TEST_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "source_object_id": source_object_id,
                }
            ),
            preparation_intents=(),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        exclude_stack_id = str(getattr(item, "stack_id", "") or "")
        target_ref = _extract_single_ref(response, "target_ref")
        legal_refs = legal_instant_or_sorcery_spell_refs(
            host_or_query,
            exclude_object_id=source_object_id,
            exclude_stack_id=exclude_stack_id,
        )
        if target_ref not in legal_refs:
            raise SemanticChoiceError(
                f"{TEST_NAME}: '{target_ref}' is not a legal instant or sorcery spell target."
            )
        target_item = _find_stack_item_by_ref(host_or_query, target_ref)
        target_card_oid = ""
        target_controller = ""
        target_name = ""
        if target_item is not None:
            target_card_oid = str(
                getattr(target_item, "card_object_id", None)
                or getattr(target_item, "source_object_id", None)
                or ""
            )
            target_controller = str(getattr(target_item, "controller", "") or "")
            target_name = str(getattr(target_item, "label", "") or "")
        target_card = _card_by_object_id_or_ref(host_or_query, target_card_oid or target_ref)
        if target_card is not None:
            target_card_oid = str(getattr(target_card, "object_id", "") or target_card_oid)
            target_name = str(
                getattr(target_card, "printed_name", "")
                or getattr(target_card, "name", "")
                or target_name
            )
            if not target_controller:
                target_controller = str(getattr(target_card, "controller", "") or "")

        counter_intent = TestOfTalentsCounterIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            target_ref=target_ref,
            target_object_id=target_card_oid,
            target_name=target_name,
            target_controller=target_controller,
        )
        exile_effect = {
            "op": TEST_EXILE_OP,
            "controller": controller,
            "source_ref": source_ref,
            "source_object_id": source_object_id,
            "target_player": target_controller,
            "target_name": target_name,
        }
        return SemanticChoiceCompletion(
            intents=(counter_intent,),
            prepend_effects=(exile_effect,),
        )


class TestOfTalentsExileChoiceHandler:
    handler_id: str = TEST_EXILE_HANDLER_ID
    operation: str = TEST_EXILE_OP
    capability: str = TEST_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 121.1",
        "CR 608.2",
        "CR 701.19a",
        "CR 701.20a",
    )
    capability_dependencies: tuple[str, ...] = (TEST_CAPABILITY,)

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
        target_player = str(effect.get("target_player") or "")
        target_name = str(effect.get("target_name") or "")
        legal_refs = matching_name_refs_for_player(host_or_query, target_player, target_name)
        if not legal_refs:
            intent = TestOfTalentsExileIntent(
                controller=controller,
                source_ref=source_ref,
                source_object_id=source_object_id,
                target_player=target_player,
                target_name=target_name,
                selected_refs=(),
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_matching_cards_to_exile"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )
        request = SemanticChoiceRequest(
            prompt=f"{TEST_NAME}: choose any number of cards named '{target_name}' in {target_player}'s graveyard, hand, and library to exile.",
            choice=ObjectChoice(
                field_name="selected_refs",
                legal_refs=legal_refs,
                zones=("graveyard", "hand", "library"),
                minimum=0,
                maximum=min(len(legal_refs), len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": TEST_NAME,
                    "controller": controller,
                    "target_player": target_player,
                    "target_name": target_name,
                    "matching_count": len(legal_refs),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(
                {
                    "op": TEST_EXILE_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "source_object_id": source_object_id,
                    "target_player": target_player,
                    "target_name": target_name,
                }
            ),
            preparation_intents=(),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        target_player = str(effect.get("target_player") or "")
        target_name = str(effect.get("target_name") or "")
        selected_refs = _extract_multi_refs(response, "selected_refs")
        legal_refs = set(matching_name_refs_for_player(host_or_query, target_player, target_name))
        for ref in selected_refs:
            if ref not in legal_refs:
                raise SemanticChoiceError(
                    f"{TEST_NAME}: '{ref}' is not a legal matching card named '{target_name}'."
                )
        intent = TestOfTalentsExileIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            target_player=target_player,
            target_name=target_name,
            selected_refs=tuple(selected_refs),
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B6_55_CHOICE_HANDLERS: tuple[Any, ...] = (
    CryOfTheCarnariumHandler(),
    TestOfTalentsTargetHandler(),
    TestOfTalentsExileChoiceHandler(),
)


# === p2_b7_37_choices ===
def _extract_optional_ref(response: Any, field_name: str) -> str:
    if response is None:
        return ""
    if isinstance(response, str):
        norm = response.strip()
        if norm.lower() in ("", "decline", "no", "none", "skip"):
            return ""
        return norm
    if isinstance(response, (list, tuple)):
        if not response:
            return ""
        if len(response) > 1 or not isinstance(response[0], str):
            raise SemanticChoiceError(
                f"Expected at most one string ref for '{field_name}', got {response!r}"
            )
        return response[0].strip()
    if isinstance(response, Mapping):
        for key in (field_name, "selected_ref", "selected_refs", "ref", "refs", "value", "choice"):
            if key in response:
                return _extract_optional_ref(response.get(key), field_name)
    raise SemanticChoiceError(
        f"Expected optional ref response for '{field_name}', got {type(response).__name__}"
    )


def _extract_mode(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        norm = response.strip().lower()
        if norm in (ORZHOV_PONTIFF_MODE_PUMP_OWN, "pump", "plus", "0", "mode_0"):
            return ORZHOV_PONTIFF_MODE_PUMP_OWN
        if norm in (ORZHOV_PONTIFF_MODE_DEBUFF_OTHERS, "debuff", "minus", "1", "mode_1"):
            return ORZHOV_PONTIFF_MODE_DEBUFF_OTHERS
    if isinstance(response, int) and not isinstance(response, bool):
        if response == 0:
            return ORZHOV_PONTIFF_MODE_PUMP_OWN
        if response == 1:
            return ORZHOV_PONTIFF_MODE_DEBUFF_OTHERS
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "selected"):
            if key in response:
                return _extract_mode(response.get(key), field_name)
    raise SemanticChoiceError(
        f"Expected '{ORZHOV_PONTIFF_MODE_PUMP_OWN}' or '{ORZHOV_PONTIFF_MODE_DEBUFF_OTHERS}' "
        f"for '{field_name}', got {response!r}"
    )


class MomirVigGreenChoiceHandler:
    handler_id: str = MOMIR_VIG_GREEN_HANDLER_ID
    operation: str = MOMIR_VIG_GREEN_OP
    capability: str = MOMIR_VIG_GREEN_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 603.2",
        "CR 608.2",
        "CR 701.19",
        "CR 701.20",
    )
    capability_dependencies: tuple[str, ...] = (MOMIR_VIG_GREEN_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        spell_ref = _resolve_spell_ref(effect, item)

        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        if spell_ref:
            cont["spell_ref"] = spell_ref

        creature_refs = _library_creature_refs(host_or_query, controller)
        cont["legal_creature_refs"] = creature_refs
        if not creature_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_creature_cards_in_library"),
                continuation_effect=FrozenMap(cont),
            )
        request = SemanticChoiceRequest(
            prompt=(
                f"{MOMIR_VIG_NAME}: you may search your library for a creature card, "
                "reveal it, then shuffle and put it on top."
            ),
            choice=ObjectChoice(
                field_name="selected_ref",
                zones=("library",),
                legal_refs=creature_refs,
                minimum=0,
                maximum=min(1, len(creature_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": MOMIR_VIG_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "spell_ref": spell_ref,
                    "optional": True,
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
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        spell_ref = _resolve_spell_ref(effect, item)
        legal_refs = tuple(
            effect.get("legal_creature_refs")
            or _library_creature_refs(host_or_query, controller)
        )

        # Explicitly check if player declined searching (no shuffle).
        declined = response is None
        if isinstance(response, str) and response.strip().lower() in ("", "decline", "no", "skip"):
            declined = True
        elif isinstance(response, Mapping) and response.get("searched") is False:
            declined = True

        selected_ref = ""
        if not declined:
            selected_ref = _extract_optional_ref(response, "selected_ref")
            if selected_ref and selected_ref not in legal_refs:
                raise SemanticChoiceError(
                    f"Card ref '{selected_ref}' is not a legal creature card in library for {MOMIR_VIG_NAME}"
                )

        searched = (not declined) if not (isinstance(response, Mapping) and response.get("searched") is False) else False
        intent = MomirVigGreenTutorIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            spell_ref=spell_ref,
            searched=searched,
            selected_ref=selected_ref,
        )
        return SemanticChoiceCompletion(intents=(intent,))


class MomirVigBlueChoiceHandler:
    handler_id: str = MOMIR_VIG_BLUE_HANDLER_ID
    operation: str = MOMIR_VIG_BLUE_OP
    capability: str = MOMIR_VIG_BLUE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 603.2", "CR 608.2", "CR 701.16a")
    capability_dependencies: tuple[str, ...] = (MOMIR_VIG_BLUE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        spell_ref = _resolve_spell_ref(effect, item)
        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        if spell_ref:
            cont["spell_ref"] = spell_ref
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="resolve_momir_vig_blue_reveal"),
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        spell_ref = _resolve_spell_ref(effect, item)
        intent = MomirVigBlueRevealIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            spell_ref=spell_ref,
        )
        return SemanticChoiceCompletion(intents=(intent,))


class OrzhovPontiffHauntChoiceHandler:
    handler_id: str = ORZHOV_PONTIFF_HAUNT_HANDLER_ID
    operation: str = ORZHOV_PONTIFF_HAUNT_OP
    capability: str = ORZHOV_PONTIFF_HAUNT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 400.7",
        "CR 603.2",
        "CR 702.55a",
        "CR 702.55b",
    )
    capability_dependencies: tuple[str, ...] = (ORZHOV_PONTIFF_HAUNT_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        bound_target = _resolve_target_ref(effect, item)
        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        if bound_target:
            cont["target_ref"] = bound_target
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="haunt_target_bound"),
                continuation_effect=FrozenMap(cont),
            )

        legal_refs = _battlefield_creature_refs(host_or_query)
        cont["legal_creature_refs"] = legal_refs
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_target_creature_to_haunt"),
                continuation_effect=FrozenMap(cont),
            )
        request = SemanticChoiceRequest(
            prompt=f"{ORZHOV_PONTIFF_NAME}: choose target creature to haunt.",
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": ORZHOV_PONTIFF_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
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
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        target_ref = str(effect.get("target_ref") or _resolve_target_ref(effect, item))
        if not target_ref and response is not None:
            target_ref = _extract_optional_ref(response, "target_ref")
        legal_refs = effect.get("legal_creature_refs")
        if legal_refs and target_ref and target_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Target ref '{target_ref}' is not a legal creature for {ORZHOV_PONTIFF_NAME} haunt"
            )
        intent = OrzhovPontiffHauntIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            target_ref=target_ref,
        )
        return SemanticChoiceCompletion(intents=(intent,))


class OrzhovPontiffModalChoiceHandler:
    handler_id: str = ORZHOV_PONTIFF_MODAL_HANDLER_ID
    operation: str = ORZHOV_PONTIFF_MODAL_OP
    capability: str = ORZHOV_PONTIFF_MODAL_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 611.2",
        "CR 613.4c",
        "CR 700.2",
        "CR 702.55c",
    )
    capability_dependencies: tuple[str, ...] = (ORZHOV_PONTIFF_MODAL_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        trigger_reason = str(effect.get("trigger_reason") or "")
        mode = _resolve_pontiff_mode(effect, item)

        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        if trigger_reason:
            cont["trigger_reason"] = trigger_reason
        if mode is not None:
            cont["mode"] = mode
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="mode_already_chosen"),
                continuation_effect=FrozenMap(cont),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"{ORZHOV_PONTIFF_NAME}: choose one — creatures you control get +1/+1 "
                "until end of turn, or creatures you don't control get -1/-1 until end of turn."
            ),
            choice=ScalarChoice(
                field_name="mode",
                legal_values=(
                    ORZHOV_PONTIFF_MODE_PUMP_OWN,
                    ORZHOV_PONTIFF_MODE_DEBUFF_OTHERS,
                ),
            ),
            public_context=FrozenMap(
                {
                    "card_name": ORZHOV_PONTIFF_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "trigger_reason": trigger_reason,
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
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        trigger_reason = str(effect.get("trigger_reason") or "")
        mode = _resolve_pontiff_mode(effect, item)
        if mode is None:
            mode = _extract_mode(response, "mode")
        intent = OrzhovPontiffModalIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            mode=mode,
            trigger_reason=trigger_reason,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B7_37_CHOICE_HANDLERS: tuple[Any, ...] = (
    MomirVigGreenChoiceHandler(),
    MomirVigBlueChoiceHandler(),
    OrzhovPontiffHauntChoiceHandler(),
    OrzhovPontiffModalChoiceHandler(),
)
