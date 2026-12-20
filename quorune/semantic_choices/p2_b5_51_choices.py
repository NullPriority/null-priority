"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-231``
(``p2-b5-51``).

1. ``TaleOfKataraAndTophChoiceHandler`` — Resolves the granted trigger from
   Tale of Katara and Toph by putting a +1/+1 counter on the creature that
   became tapped for the first time during its controller's turn.
2. ``TaleOfMomoCostReductionChoiceHandler`` — Computes the {2} generic cost
   reduction for Tale of Momo when a creature left the battlefield under its
   controller's control this turn.
3. ``TaleOfMomoChoiceHandler`` — Searches controller's library and/or graveyard
   for an Ally creature card, reveals it, puts it into hand, and shuffles only
   if the library was searched.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_51_runtime import (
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


def _extract_str(response: Any, *field_names: str) -> str:
    if response is None:
        return ""
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)):
        return str(response[0]) if response else ""
    if isinstance(response, Mapping):
        for key in field_names:
            if key in response:
                val = response[key]
                if val is None:
                    return ""
                if isinstance(val, (list, tuple)):
                    return str(val[0]) if val else ""
                return str(val)
        return ""
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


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
