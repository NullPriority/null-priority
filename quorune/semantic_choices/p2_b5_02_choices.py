"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-182``
(``p2-b5-02``).

1. ``WhirlpoolWhelmChoiceHandler`` — Prompts controller via ``ObjectChoice``
   to pick target creature on the battlefield, clashes with an opponent
   (CR 701.29), and bounces the creature (or puts it on top of its owner's
   library if the clash was won and chosen).
2. ``WhirlpoolWhelmDestinationChoiceHandler`` — Optional follow-up choice
   when the clash is won: return target creature to owner's hand or put it on
   top of owner's library instead.
3. ``AllHallowsEveExileChoiceHandler`` — Auto-continues to exile All Hallow's
   Eve with two scream counters.
4. ``AllHallowsEveUpkeepChoiceHandler`` — Auto-continues at upkeep to check
   the CR 603.4 intervening-if, remove a scream counter, and on the last
   counter move All Hallow's Eve to the graveyard and return all creature cards
   from each player's graveyard to the battlefield.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_02_runtime import (
    ALL_HALLOWS_EVE_EXILE_CAPABILITY,
    ALL_HALLOWS_EVE_EXILE_HANDLER_ID,
    ALL_HALLOWS_EVE_EXILE_OP,
    ALL_HALLOWS_EVE_NAME,
    ALL_HALLOWS_EVE_UPKEEP_CAPABILITY,
    ALL_HALLOWS_EVE_UPKEEP_HANDLER_ID,
    ALL_HALLOWS_EVE_UPKEEP_OP,
    WHIRLPOOL_WHELM_CAPABILITY,
    WHIRLPOOL_WHELM_DEST_HANDLER_ID,
    WHIRLPOOL_WHELM_DEST_OP,
    WHIRLPOOL_WHELM_HANDLER_ID,
    WHIRLPOOL_WHELM_NAME,
    WHIRLPOOL_WHELM_OP,
    AllHallowsEveExileIntent,
    AllHallowsEveUpkeepIntent,
    WhirlpoolWhelmDestinationIntent,
    WhirlpoolWhelmIntent,
    _current_turn_sequence,
    legal_creatures_for_whirlpool_whelm,
    legal_opponents_for_clash,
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
            "card_ref",
            "chosen_ref",
            "object_ref",
            "selected_ref",
        ):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _extract_bool(response: Any, field_name: str) -> bool:
    if isinstance(response, bool):
        return response
    if isinstance(response, str):
        low = response.strip().lower()
        if low in ("true", "yes", "1", "top", "library_top"):
            return True
        if low in ("false", "no", "0", "hand", "bottom"):
            return False
    if isinstance(response, Mapping):
        for key in (field_name, "put_on_top", "choice", "value", "destination"):
            if key in response:
                return _extract_bool(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported boolean response: {response!r}")


# ---------------------------------------------------------------------------
# 1. Whirlpool Whelm — clash with opponent, return creature to hand / top
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WhirlpoolWhelmChoiceHandler:
    operation: str = WHIRLPOOL_WHELM_OP
    handler_id: str = WHIRLPOOL_WHELM_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.clash_bounce_or_top"
    rule_references: tuple[str, ...] = (
        "608.2c",
        "701.29",
        "701.29b",
        "701.29c",
        "701.29d",
    )
    capability_dependencies: tuple[str, ...] = (WHIRLPOOL_WHELM_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_02_version",
        "_actor",
        "_source_ref",
        "target_ref",
        "opponent_seat",
        "actor_placement",
        "opponent_placement",
        "put_on_top",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
        "opponents",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.library",
        "players.zones.battlefield",
        "players.zones.hand",
    )
    replay_fixture: str = "whirlpool_whelm_clash_bounce"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_02_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_02_version for {WHIRLPOOL_WHELM_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_creatures_for_whirlpool_whelm(context)
        opponents = legal_opponents_for_clash(context, actor)

        opponent_seat = effect.get("opponent_seat")
        if opponent_seat is not None:
            opponent_seat = str(opponent_seat)
            if opponents and opponent_seat not in opponents:
                raise SemanticChoiceError(
                    f"Illegal opponent for {WHIRLPOOL_WHELM_NAME}: {opponent_seat}"
                )
        elif opponents:
            opponent_seat = opponents[0]

        actor_placement = str(effect.get("actor_placement") or "top")
        opponent_placement = str(effect.get("opponent_placement") or "top")
        raw_put_on_top = effect.get("put_on_top")
        put_on_top = bool(raw_put_on_top) if raw_put_on_top is not None else None

        if "target_ref" in effect:
            raw_target = effect.get("target_ref")
            target_ref = str(raw_target) if raw_target else None
            if target_ref is not None and target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal creature target for {WHIRLPOOL_WHELM_NAME}: {target_ref}"
                )
            intent = WhirlpoolWhelmIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=target_ref,
                opponent_seat=opponent_seat,
                actor_placement=actor_placement,
                opponent_placement=opponent_placement,
                put_on_top=put_on_top,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": WHIRLPOOL_WHELM_OP,
                        "p2_b5_02_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": target_ref,
                        "opponent_seat": opponent_seat,
                        "actor_placement": actor_placement,
                        "opponent_placement": opponent_placement,
                        "put_on_top": put_on_top,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_target",
                    prepend_effects=(),
                ),
            )

        if not legal:
            intent = WhirlpoolWhelmIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=None,
                opponent_seat=opponent_seat,
                actor_placement=actor_placement,
                opponent_placement=opponent_placement,
                put_on_top=put_on_top,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": WHIRLPOOL_WHELM_OP,
                        "p2_b5_02_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": None,
                        "opponent_seat": opponent_seat,
                        "actor_placement": actor_placement,
                        "opponent_placement": opponent_placement,
                        "put_on_top": put_on_top,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_creature_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose target creature for {WHIRLPOOL_WHELM_NAME}.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": WHIRLPOOL_WHELM_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
                    "opponents": opponents,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": WHIRLPOOL_WHELM_OP,
                    "p2_b5_02_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "opponent_seat": opponent_seat,
                    "actor_placement": actor_placement,
                    "opponent_placement": opponent_placement,
                    "put_on_top": put_on_top,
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
        if effect.get("p2_b5_02_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_02_version for {WHIRLPOOL_WHELM_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        legal = legal_creatures_for_whirlpool_whelm(context)
        target_ref = _extract_optional_ref(response, "target_ref")
        if target_ref is None or target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal creature target for {WHIRLPOOL_WHELM_NAME}: {target_ref}"
            )
        opponents = legal_opponents_for_clash(context, actor)
        opponent_seat = effect.get("opponent_seat")
        if isinstance(response, Mapping) and response.get("opponent_seat"):
            opponent_seat = str(response["opponent_seat"])
        if opponent_seat is not None:
            opponent_seat = str(opponent_seat)
        elif opponents:
            opponent_seat = opponents[0]

        actor_placement = str(
            (response.get("actor_placement") if isinstance(response, Mapping) else None)
            or effect.get("actor_placement")
            or "top"
        )
        opponent_placement = str(
            (response.get("opponent_placement") if isinstance(response, Mapping) else None)
            or effect.get("opponent_placement")
            or "top"
        )
        raw_put_on_top = (
            response.get("put_on_top")
            if isinstance(response, Mapping) and "put_on_top" in response
            else effect.get("put_on_top")
        )
        put_on_top = bool(raw_put_on_top) if raw_put_on_top is not None else None
        turn_seq = _current_turn_sequence(context)
        intent = WhirlpoolWhelmIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            opponent_seat=opponent_seat,
            actor_placement=actor_placement,
            opponent_placement=opponent_placement,
            put_on_top=put_on_top,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Whirlpool Whelm destination — hand vs top of library (if clash won)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WhirlpoolWhelmDestinationChoiceHandler:
    operation: str = WHIRLPOOL_WHELM_DEST_OP
    handler_id: str = WHIRLPOOL_WHELM_DEST_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.clash_bounce_destination"
    rule_references: tuple[str, ...] = ("608.2c", "701.29")
    capability_dependencies: tuple[str, ...] = (WHIRLPOOL_WHELM_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_02_version",
        "_actor",
        "_source_ref",
        "target_ref",
        "put_on_top",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "target_ref",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.battlefield",
        "players.zones.hand",
        "players.zones.library",
    )
    replay_fixture: str = "whirlpool_whelm_destination"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_02_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_02_version for {WHIRLPOOL_WHELM_NAME} (dest)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        target_ref = str(effect.get("target_ref") or "") or None
        turn_seq = _current_turn_sequence(context)

        if "put_on_top" in effect and effect["put_on_top"] is not None:
            put_on_top = bool(effect["put_on_top"])
            intent = WhirlpoolWhelmDestinationIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=target_ref,
                put_on_top=put_on_top,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": WHIRLPOOL_WHELM_DEST_OP,
                        "p2_b5_02_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": target_ref,
                        "put_on_top": put_on_top,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_destination",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Put {target_ref} on top of its owner's library instead of returning "
                f"it to hand ({WHIRLPOOL_WHELM_NAME})?"
            ),
            choice=ScalarChoice(
                field_name="put_on_top",
                legal_values=(True, False),
            ),
            public_context=FrozenMap(
                {
                    "card_name": WHIRLPOOL_WHELM_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "target_ref": target_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": WHIRLPOOL_WHELM_DEST_OP,
                    "p2_b5_02_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "target_ref": target_ref,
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
        if effect.get("p2_b5_02_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_02_version for {WHIRLPOOL_WHELM_NAME} (dest)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        target_ref = str(effect.get("target_ref") or "") or None
        put_on_top = _extract_bool(response, "put_on_top")
        turn_seq = _current_turn_sequence(context)
        intent = WhirlpoolWhelmDestinationIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            put_on_top=put_on_top,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 3. All Hallow's Eve — exile with 2 scream counters
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class AllHallowsEveExileChoiceHandler:
    operation: str = ALL_HALLOWS_EVE_EXILE_OP
    handler_id: str = ALL_HALLOWS_EVE_EXILE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.exile_with_scream_counters"
    rule_references: tuple[str, ...] = ("400.7", "406.1")
    capability_dependencies: tuple[str, ...] = (ALL_HALLOWS_EVE_EXILE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_02_version",
        "_actor",
        "_source_ref",
        "_source_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.exile",
        "state.annotations",
        "players.stats",
    )
    replay_fixture: str = "all_hallows_eve_exile_scream"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_02_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_02_version for {ALL_HALLOWS_EVE_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "") or None
        turn_seq = _current_turn_sequence(context)
        intent = AllHallowsEveExileIntent(
            actor=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": ALL_HALLOWS_EVE_EXILE_OP,
                    "p2_b5_02_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_source_object_id": source_oid,
                }
            ),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="exile_with_two_scream_counters",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "") or None
        turn_seq = _current_turn_sequence(context)
        intent = AllHallowsEveExileIntent(
            actor=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 4. All Hallow's Eve — upkeep trigger, remove counter / mass reanimate
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class AllHallowsEveUpkeepChoiceHandler:
    operation: str = ALL_HALLOWS_EVE_UPKEEP_OP
    handler_id: str = ALL_HALLOWS_EVE_UPKEEP_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.upkeep.scream_mass_reanimate"
    rule_references: tuple[str, ...] = ("101.4", "400.7", "603.4")
    capability_dependencies: tuple[str, ...] = (ALL_HALLOWS_EVE_UPKEEP_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_02_version",
        "_actor",
        "_source_ref",
        "_source_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.exile",
        "players.zones.graveyard",
        "players.zones.battlefield",
        "players.stats",
    )
    replay_fixture: str = "all_hallows_eve_upkeep_reanimate"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_02_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_02_version for {ALL_HALLOWS_EVE_NAME} (upkeep)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "") or None
        turn_seq = _current_turn_sequence(context)
        intent = AllHallowsEveUpkeepIntent(
            actor=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": ALL_HALLOWS_EVE_UPKEEP_OP,
                    "p2_b5_02_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_source_object_id": source_oid,
                }
            ),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="upkeep_scream_counter_check",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "") or None
        turn_seq = _current_turn_sequence(context)
        intent = AllHallowsEveUpkeepIntent(
            actor=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_02_CHOICE_HANDLERS = (
    WhirlpoolWhelmChoiceHandler(),
    WhirlpoolWhelmDestinationChoiceHandler(),
    AllHallowsEveExileChoiceHandler(),
    AllHallowsEveUpkeepChoiceHandler(),
)
