"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-197``
(``p2-b5-17``).

1. ``ScoutTheCityChooseOneChoiceHandler`` — Modal selector for Look Around vs
   Bring Down.
2. ``ScoutTheCityLookAroundChoiceHandler`` — Mills 3 cards and gains 3 life,
   then prepends ``ScoutTheCityLookAroundPickChoiceHandler``.
3. ``ScoutTheCityLookAroundPickChoiceHandler`` — Optionally returns one of the
   milled permanent cards from the controller's graveyard to their hand.
4. ``ScoutTheCityBringDownChoiceHandler`` — Destroys target creature with
   flying.
5. ``TrickstersStratagemChoiceHandler`` — Chooses target creature an opponent
   controls and prepends the owner's tuck-position choice.
6. ``TrickstersStratagemTuckChoiceHandler`` — The target creature's owner
   chooses ``second_from_top`` or ``bottom`` and tucks it, then prepends the
   controller's connive choice.
7. ``TrickstersStratagemConniveChoiceHandler`` — Controller chooses up to one
   creature they control to connive; if chosen, draws a card and prepends
   ``TrickstersStratagemConniveDiscardChoiceHandler``.
8. ``TrickstersStratagemConniveDiscardChoiceHandler`` — Controller discards a
   card; if it is a nonland card, puts a +1/+1 counter on the conniving
   creature.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_combat_triggers_03_runtime import (
    SCOUT_THE_CITY_BRING_DOWN_HANDLER_ID,
    SCOUT_THE_CITY_BRING_DOWN_OP,
    SCOUT_THE_CITY_CAPABILITY,
    SCOUT_THE_CITY_CHOOSE_ONE_HANDLER_ID,
    SCOUT_THE_CITY_CHOOSE_ONE_OP,
    SCOUT_THE_CITY_LOOK_AROUND_HANDLER_ID,
    SCOUT_THE_CITY_LOOK_AROUND_OP,
    SCOUT_THE_CITY_LOOK_AROUND_PICK_HANDLER_ID,
    SCOUT_THE_CITY_LOOK_AROUND_PICK_OP,
    SCOUT_THE_CITY_MODES,
    SCOUT_THE_CITY_NAME,
    TRICKSTERS_STRATAGEM_CAPABILITY,
    TRICKSTERS_STRATAGEM_CONNIVE_DISCARD_HANDLER_ID,
    TRICKSTERS_STRATAGEM_CONNIVE_DISCARD_OP,
    TRICKSTERS_STRATAGEM_CONNIVE_HANDLER_ID,
    TRICKSTERS_STRATAGEM_CONNIVE_OP,
    TRICKSTERS_STRATAGEM_HANDLER_ID,
    TRICKSTERS_STRATAGEM_NAME,
    TRICKSTERS_STRATAGEM_OP,
    TRICKSTERS_STRATAGEM_POSITIONS,
    TRICKSTERS_STRATAGEM_TUCK_HANDLER_ID,
    TRICKSTERS_STRATAGEM_TUCK_OP,
    ScoutTheCityBringDownIntent,
    ScoutTheCityLookAroundIntent,
    ScoutTheCityLookAroundPickIntent,
    ScoutTheCityModeIntent,
    TrickstersStratagemConniveDiscardIntent,
    TrickstersStratagemConniveDrawIntent,
    TrickstersStratagemTargetIntent,
    TrickstersStratagemTuckIntent,
    _current_turn_sequence,
    last_milled_refs_for_scout,
    legal_flying_creatures,
    legal_hand_cards,
    legal_opponent_creatures,
    legal_own_creatures,
    owner_of_card_ref,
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
            "target_creature_ref",
            "connive_target_ref",
            "discard_card_ref",
            "card_ref",
            "chosen_ref",
            "object_ref",
            "selected_ref",
        ):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _extract_scalar(response: Any, field_name: str) -> str | None:
    if response is None:
        return None
    if isinstance(response, str):
        return response or None
    if isinstance(response, Mapping):
        if field_name in response and response[field_name] is not None:
            return str(response[field_name])
        return None
    raise SemanticChoiceError(f"Unsupported scalar choice response: {type(response).__name__}")


def _scout_mode_followup(
    mode: str,
    *,
    actor: str,
    source_ref: str,
    effect: Mapping[str, Any],
) -> dict[str, Any]:
    if mode == "look_around":
        followup: dict[str, Any] = {
            "op": SCOUT_THE_CITY_LOOK_AROUND_OP,
            "p2_b5_17_version": 1,
            "_actor": actor,
            "_source_ref": source_ref,
        }
        if "card_ref" in effect:
            followup["card_ref"] = effect.get("card_ref")
        return followup
    followup = {
        "op": SCOUT_THE_CITY_BRING_DOWN_OP,
        "p2_b5_17_version": 1,
        "_actor": actor,
        "_source_ref": source_ref,
    }
    if "target_ref" in effect:
        followup["target_ref"] = effect.get("target_ref")
    return followup


# ---------------------------------------------------------------------------
# 1. Scout the City — Choose one
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ScoutTheCityChooseOneChoiceHandler:
    operation: str = SCOUT_THE_CITY_CHOOSE_ONE_OP
    handler_id: str = SCOUT_THE_CITY_CHOOSE_ONE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.modal.choose_one"
    rule_references: tuple[str, ...] = ("700.2",)
    capability_dependencies: tuple[str, ...] = (SCOUT_THE_CITY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_17_version",
        "_actor",
        "_source_ref",
        "mode",
        "card_ref",
        "target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_modes",
    )
    mutation_path: tuple[str, ...] = ()
    replay_fixture: str = "scout_the_city_choose_one"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_17_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_17_version for {SCOUT_THE_CITY_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        if "mode" in effect and effect.get("mode") is not None:
            mode = str(effect["mode"])
            if mode not in SCOUT_THE_CITY_MODES:
                raise SemanticChoiceError(
                    f"Illegal mode for {SCOUT_THE_CITY_NAME}: {mode}"
                )
            intent = ScoutTheCityModeIntent(
                actor=actor,
                source_ref=source_ref,
                mode=mode,
                turn_sequence=turn_seq,
            )
            cont = {
                "op": SCOUT_THE_CITY_CHOOSE_ONE_OP,
                "p2_b5_17_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "mode": mode,
            }
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(cont),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_mode",
                    prepend_effects=(
                        _scout_mode_followup(
                            mode, actor=actor, source_ref=source_ref, effect=effect
                        ),
                    ),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose a mode for {SCOUT_THE_CITY_NAME}.",
            choice=ScalarChoice(
                field_name="mode",
                legal_values=SCOUT_THE_CITY_MODES,
            ),
            public_context=FrozenMap(
                {
                    "card_name": SCOUT_THE_CITY_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_modes": SCOUT_THE_CITY_MODES,
                }
            ),
        )
        cont_map: dict[str, Any] = {
            "op": SCOUT_THE_CITY_CHOOSE_ONE_OP,
            "p2_b5_17_version": 1,
            "_actor": actor,
            "_source_ref": source_ref,
        }
        for key in ("card_ref", "target_ref"):
            if key in effect:
                cont_map[key] = effect.get(key)
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(cont_map),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_17_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_17_version for {SCOUT_THE_CITY_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        mode = _extract_scalar(response, "mode")
        if mode is None or mode not in SCOUT_THE_CITY_MODES:
            raise SemanticChoiceError(
                f"Illegal mode for {SCOUT_THE_CITY_NAME}: {mode}"
            )
        turn_seq = _current_turn_sequence(context)
        intent = ScoutTheCityModeIntent(
            actor=actor,
            source_ref=source_ref,
            mode=mode,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(
                _scout_mode_followup(
                    mode, actor=actor, source_ref=source_ref, effect=effect
                ),
            ),
        )


# ---------------------------------------------------------------------------
# 2. Scout the City — Look Around (mill 3 + gain 3 life)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ScoutTheCityLookAroundChoiceHandler:
    operation: str = SCOUT_THE_CITY_LOOK_AROUND_OP
    handler_id: str = SCOUT_THE_CITY_LOOK_AROUND_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.mill_and_gain_life"
    rule_references: tuple[str, ...] = ("701.13", "119.3")
    capability_dependencies: tuple[str, ...] = (SCOUT_THE_CITY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_17_version",
        "_actor",
        "_source_ref",
        "card_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "controller")
    mutation_path: tuple[str, ...] = (
        "players.zones.library",
        "players.zones.graveyard",
        "players.life",
    )
    replay_fixture: str = "scout_the_city_look_around"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_17_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_17_version for {SCOUT_THE_CITY_NAME} (Look Around)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        intent = ScoutTheCityLookAroundIntent(
            actor=actor,
            source_ref=source_ref,
            turn_sequence=turn_seq,
        )
        pick_followup: dict[str, Any] = {
            "op": SCOUT_THE_CITY_LOOK_AROUND_PICK_OP,
            "p2_b5_17_version": 1,
            "_actor": actor,
            "_source_ref": source_ref,
        }
        if "card_ref" in effect:
            pick_followup["card_ref"] = effect.get("card_ref")
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": SCOUT_THE_CITY_LOOK_AROUND_OP,
                    "p2_b5_17_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                }
            ),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="mill_three_and_gain_life",
                prepend_effects=(pick_followup,),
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
        turn_seq = _current_turn_sequence(context)
        return SemanticChoiceCompletion(
            intents=(
                ScoutTheCityLookAroundIntent(
                    actor=actor,
                    source_ref=source_ref,
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 3. Scout the City — Look Around pick permanent card from milled cards
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ScoutTheCityLookAroundPickChoiceHandler:
    operation: str = SCOUT_THE_CITY_LOOK_AROUND_PICK_OP
    handler_id: str = SCOUT_THE_CITY_LOOK_AROUND_PICK_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.return_milled_permanent_to_hand"
    rule_references: tuple[str, ...] = ("701.13", "608.2")
    capability_dependencies: tuple[str, ...] = (SCOUT_THE_CITY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_17_version",
        "_actor",
        "_source_ref",
        "card_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.graveyard",
        "players.zones.hand",
    )
    replay_fixture: str = "scout_the_city_look_around_pick"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_17_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_17_version for {SCOUT_THE_CITY_NAME} (Look Around pick)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = last_milled_refs_for_scout(context, actor)

        if "card_ref" in effect:
            raw_card = effect.get("card_ref")
            card_ref = str(raw_card) if raw_card else None
            if card_ref is not None and legal and card_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal milled permanent card for {SCOUT_THE_CITY_NAME}: {card_ref}"
                )
            intent = ScoutTheCityLookAroundPickIntent(
                actor=actor,
                source_ref=source_ref,
                card_ref=card_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": SCOUT_THE_CITY_LOOK_AROUND_PICK_OP,
                        "p2_b5_17_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "card_ref": card_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_milled_pick",
                    prepend_effects=(),
                ),
            )

        if not legal:
            intent = ScoutTheCityLookAroundPickIntent(
                actor=actor,
                source_ref=source_ref,
                card_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": SCOUT_THE_CITY_LOOK_AROUND_PICK_OP,
                        "p2_b5_17_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "card_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_milled_permanent_cards",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"You may put a permanent card milled by {SCOUT_THE_CITY_NAME} "
                f"into your hand."
            ),
            choice=ObjectChoice(
                field_name="card_ref",
                legal_refs=legal,
                zones=("graveyard",),
                minimum=0,
                maximum=1,
                optional=True,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": SCOUT_THE_CITY_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": SCOUT_THE_CITY_LOOK_AROUND_PICK_OP,
                    "p2_b5_17_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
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
        if effect.get("p2_b5_17_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_17_version for {SCOUT_THE_CITY_NAME} (Look Around pick)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        legal = last_milled_refs_for_scout(context, actor)
        card_ref = _extract_optional_ref(response, "card_ref")
        if card_ref is not None and card_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal milled permanent card for {SCOUT_THE_CITY_NAME}: {card_ref}"
            )
        turn_seq = _current_turn_sequence(context)
        return SemanticChoiceCompletion(
            intents=(
                ScoutTheCityLookAroundPickIntent(
                    actor=actor,
                    source_ref=source_ref,
                    card_ref=card_ref,
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 4. Scout the City — Bring Down (destroy target creature with flying)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ScoutTheCityBringDownChoiceHandler:
    operation: str = SCOUT_THE_CITY_BRING_DOWN_OP
    handler_id: str = SCOUT_THE_CITY_BRING_DOWN_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.destroy_target_creature_with_flying"
    rule_references: tuple[str, ...] = ("701.7", "702.9")
    capability_dependencies: tuple[str, ...] = (SCOUT_THE_CITY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_17_version",
        "_actor",
        "_source_ref",
        "target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.battlefield",
        "players.zones.graveyard",
    )
    replay_fixture: str = "scout_the_city_bring_down"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_17_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_17_version for {SCOUT_THE_CITY_NAME} (Bring Down)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_flying_creatures(context)

        if "target_ref" in effect:
            raw_target = effect.get("target_ref")
            target_ref = str(raw_target) if raw_target else None
            if target_ref is not None and target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal target for {SCOUT_THE_CITY_NAME} (Bring Down): {target_ref}"
                )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": SCOUT_THE_CITY_BRING_DOWN_OP,
                        "p2_b5_17_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": target_ref,
                    }
                ),
                preparation_intents=(
                    ScoutTheCityBringDownIntent(
                        actor=actor,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        turn_sequence=turn_seq,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason="presupplied_flying_target",
                    prepend_effects=(),
                ),
            )

        if not legal:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": SCOUT_THE_CITY_BRING_DOWN_OP,
                        "p2_b5_17_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": None,
                    }
                ),
                preparation_intents=(
                    ScoutTheCityBringDownIntent(
                        actor=actor,
                        source_ref=source_ref,
                        target_ref=None,
                        turn_sequence=turn_seq,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason="no_legal_flying_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose a creature with flying to destroy ({SCOUT_THE_CITY_NAME}).",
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
                    "card_name": SCOUT_THE_CITY_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": SCOUT_THE_CITY_BRING_DOWN_OP,
                    "p2_b5_17_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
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
        if effect.get("p2_b5_17_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_17_version for {SCOUT_THE_CITY_NAME} (Bring Down)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        legal = legal_flying_creatures(context)
        target_ref = _extract_optional_ref(response, "target_ref")
        if target_ref is None or target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal target for {SCOUT_THE_CITY_NAME} (Bring Down): {target_ref}"
            )
        turn_seq = _current_turn_sequence(context)
        return SemanticChoiceCompletion(
            intents=(
                ScoutTheCityBringDownIntent(
                    actor=actor,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 5. Trickster's Stratagem — target creature an opponent controls
# ---------------------------------------------------------------------------

def _tricksters_tuck_followup(
    *,
    owner_seat: str,
    controller: str,
    source_ref: str,
    target_creature_ref: str,
    effect: Mapping[str, Any],
) -> dict[str, Any]:
    followup: dict[str, Any] = {
        "op": TRICKSTERS_STRATAGEM_TUCK_OP,
        "p2_b5_17_version": 1,
        "_actor": owner_seat,
        "_source_ref": source_ref,
        "controller": controller,
        "target_creature_ref": target_creature_ref,
    }
    for key in ("position", "connive_target_ref", "discard_card_ref"):
        if key in effect:
            followup[key] = effect.get(key)
    return followup


def _tricksters_connive_followup(
    *,
    controller: str,
    source_ref: str,
    effect: Mapping[str, Any],
) -> dict[str, Any]:
    followup: dict[str, Any] = {
        "op": TRICKSTERS_STRATAGEM_CONNIVE_OP,
        "p2_b5_17_version": 1,
        "_actor": controller,
        "_source_ref": source_ref,
    }
    for key in ("connive_target_ref", "discard_card_ref"):
        if key in effect:
            followup[key] = effect.get(key)
    return followup


@dataclass(frozen=True, slots=True)
class TrickstersStratagemChoiceHandler:
    operation: str = TRICKSTERS_STRATAGEM_OP
    handler_id: str = TRICKSTERS_STRATAGEM_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.tuck_opponent_creature_and_connive"
    rule_references: tuple[str, ...] = ("401.2", "608.2", "701.47")
    capability_dependencies: tuple[str, ...] = (TRICKSTERS_STRATAGEM_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_17_version",
        "_actor",
        "_source_ref",
        "target_creature_ref",
        "position",
        "connive_target_ref",
        "discard_card_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = ()
    replay_fixture: str = "tricksters_stratagem_target"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_17_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_17_version for {TRICKSTERS_STRATAGEM_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_opponent_creatures(context, actor)

        if "target_creature_ref" in effect:
            raw_target = effect.get("target_creature_ref")
            target_ref = str(raw_target) if raw_target else None
            if target_ref is not None and target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal target creature for {TRICKSTERS_STRATAGEM_NAME}: {target_ref}"
                )
            prepend: tuple[dict[str, Any], ...] = ()
            if target_ref is not None:
                owner_seat = owner_of_card_ref(context, target_ref)
                prepend = (
                    _tricksters_tuck_followup(
                        owner_seat=owner_seat,
                        controller=actor,
                        source_ref=source_ref,
                        target_creature_ref=target_ref,
                        effect=effect,
                    ),
                )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": TRICKSTERS_STRATAGEM_OP,
                        "p2_b5_17_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_creature_ref": target_ref,
                    }
                ),
                preparation_intents=(
                    TrickstersStratagemTargetIntent(
                        actor=actor,
                        source_ref=source_ref,
                        target_creature_ref=target_ref,
                        turn_sequence=turn_seq,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason="presupplied_opponent_creature_target",
                    prepend_effects=prepend,
                ),
            )

        if not legal:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": TRICKSTERS_STRATAGEM_OP,
                        "p2_b5_17_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_creature_ref": None,
                    }
                ),
                preparation_intents=(
                    TrickstersStratagemTargetIntent(
                        actor=actor,
                        source_ref=source_ref,
                        target_creature_ref=None,
                        turn_sequence=turn_seq,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason="no_legal_opponent_creature_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Choose target creature an opponent controls for "
                f"{TRICKSTERS_STRATAGEM_NAME}."
            ),
            choice=ObjectChoice(
                field_name="target_creature_ref",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": TRICKSTERS_STRATAGEM_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
                }
            ),
        )
        cont: dict[str, Any] = {
            "op": TRICKSTERS_STRATAGEM_OP,
            "p2_b5_17_version": 1,
            "_actor": actor,
            "_source_ref": source_ref,
        }
        for key in ("position", "connive_target_ref", "discard_card_ref"):
            if key in effect:
                cont[key] = effect.get(key)
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(cont),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_17_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_17_version for {TRICKSTERS_STRATAGEM_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        legal = legal_opponent_creatures(context, actor)
        target_ref = _extract_optional_ref(response, "target_creature_ref")
        if target_ref is None or target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal target creature for {TRICKSTERS_STRATAGEM_NAME}: {target_ref}"
            )
        owner_seat = owner_of_card_ref(context, target_ref)
        turn_seq = _current_turn_sequence(context)
        return SemanticChoiceCompletion(
            intents=(
                TrickstersStratagemTargetIntent(
                    actor=actor,
                    source_ref=source_ref,
                    target_creature_ref=target_ref,
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(
                _tricksters_tuck_followup(
                    owner_seat=owner_seat,
                    controller=actor,
                    source_ref=source_ref,
                    target_creature_ref=target_ref,
                    effect=effect,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# 6. Trickster's Stratagem — owner chooses second from top or bottom
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TrickstersStratagemTuckChoiceHandler:
    operation: str = TRICKSTERS_STRATAGEM_TUCK_OP
    handler_id: str = TRICKSTERS_STRATAGEM_TUCK_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.owner_tuck_second_or_bottom"
    rule_references: tuple[str, ...] = ("401.2", "608.2")
    capability_dependencies: tuple[str, ...] = (TRICKSTERS_STRATAGEM_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_17_version",
        "_actor",
        "_source_ref",
        "controller",
        "target_creature_ref",
        "position",
        "connive_target_ref",
        "discard_card_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "owner",
        "target_creature_ref",
        "legal_positions",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.battlefield",
        "players.zones.library",
    )
    replay_fixture: str = "tricksters_stratagem_tuck"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_17_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_17_version for {TRICKSTERS_STRATAGEM_NAME} (tuck)"
            )
        owner_seat = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        controller = str(effect.get("controller") or owner_seat)
        source_ref = str(effect.get("_source_ref") or "")
        target_ref = str(effect.get("target_creature_ref") or "")
        turn_seq = _current_turn_sequence(context)

        if "position" in effect and effect.get("position") is not None:
            position = str(effect["position"])
            if position not in TRICKSTERS_STRATAGEM_POSITIONS:
                raise SemanticChoiceError(
                    f"Illegal library position for {TRICKSTERS_STRATAGEM_NAME}: {position}"
                )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": TRICKSTERS_STRATAGEM_TUCK_OP,
                        "p2_b5_17_version": 1,
                        "_actor": owner_seat,
                        "_source_ref": source_ref,
                        "controller": controller,
                        "target_creature_ref": target_ref,
                        "position": position,
                    }
                ),
                preparation_intents=(
                    TrickstersStratagemTuckIntent(
                        actor=owner_seat,
                        source_ref=source_ref,
                        target_creature_ref=target_ref,
                        position=position,
                        turn_sequence=turn_seq,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason="presupplied_tuck_position",
                    prepend_effects=(
                        _tricksters_connive_followup(
                            controller=controller,
                            source_ref=source_ref,
                            effect=effect,
                        ),
                    ),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Put {target_ref} into your library second from the top or on the "
                f"bottom ({TRICKSTERS_STRATAGEM_NAME})."
            ),
            choice=ScalarChoice(
                field_name="position",
                legal_values=TRICKSTERS_STRATAGEM_POSITIONS,
            ),
            public_context=FrozenMap(
                {
                    "card_name": TRICKSTERS_STRATAGEM_NAME,
                    "source_ref": source_ref,
                    "owner": owner_seat,
                    "target_creature_ref": target_ref,
                    "legal_positions": TRICKSTERS_STRATAGEM_POSITIONS,
                }
            ),
        )
        cont: dict[str, Any] = {
            "op": TRICKSTERS_STRATAGEM_TUCK_OP,
            "p2_b5_17_version": 1,
            "_actor": owner_seat,
            "_source_ref": source_ref,
            "controller": controller,
            "target_creature_ref": target_ref,
        }
        for key in ("connive_target_ref", "discard_card_ref"):
            if key in effect:
                cont[key] = effect.get(key)
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(cont),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_17_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_17_version for {TRICKSTERS_STRATAGEM_NAME} (tuck)"
            )
        owner_seat = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        controller = str(effect.get("controller") or owner_seat)
        source_ref = str(effect.get("_source_ref") or "")
        target_ref = str(effect.get("target_creature_ref") or "")
        position = _extract_scalar(response, "position")
        if position is None or position not in TRICKSTERS_STRATAGEM_POSITIONS:
            raise SemanticChoiceError(
                f"Illegal library position for {TRICKSTERS_STRATAGEM_NAME}: {position}"
            )
        turn_seq = _current_turn_sequence(context)
        return SemanticChoiceCompletion(
            intents=(
                TrickstersStratagemTuckIntent(
                    actor=owner_seat,
                    source_ref=source_ref,
                    target_creature_ref=target_ref,
                    position=position,
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(
                _tricksters_connive_followup(
                    controller=controller,
                    source_ref=source_ref,
                    effect=effect,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# 7. Trickster's Stratagem — up to one target creature you control connives (draw)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TrickstersStratagemConniveChoiceHandler:
    operation: str = TRICKSTERS_STRATAGEM_CONNIVE_OP
    handler_id: str = TRICKSTERS_STRATAGEM_CONNIVE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.optional_target_connive_draw"
    rule_references: tuple[str, ...] = ("701.47", "701.47a")
    capability_dependencies: tuple[str, ...] = (TRICKSTERS_STRATAGEM_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_17_version",
        "_actor",
        "_source_ref",
        "connive_target_ref",
        "discard_card_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.library",
        "players.zones.hand",
    )
    replay_fixture: str = "tricksters_stratagem_connive"

    def _discard_followup(
        self,
        *,
        actor: str,
        source_ref: str,
        connive_target_ref: str,
        effect: Mapping[str, Any],
    ) -> dict[str, Any]:
        followup: dict[str, Any] = {
            "op": TRICKSTERS_STRATAGEM_CONNIVE_DISCARD_OP,
            "p2_b5_17_version": 1,
            "_actor": actor,
            "_source_ref": source_ref,
            "connive_target_ref": connive_target_ref,
        }
        if "discard_card_ref" in effect:
            followup["discard_card_ref"] = effect.get("discard_card_ref")
        return followup

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_17_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_17_version for {TRICKSTERS_STRATAGEM_NAME} (connive)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_own_creatures(context, actor)

        if "connive_target_ref" in effect:
            raw_target = effect.get("connive_target_ref")
            connive_ref = str(raw_target) if raw_target else None
            if connive_ref is not None and connive_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal connive target for {TRICKSTERS_STRATAGEM_NAME}: {connive_ref}"
                )
            prepend: tuple[dict[str, Any], ...] = (
                (
                    self._discard_followup(
                        actor=actor,
                        source_ref=source_ref,
                        connive_target_ref=connive_ref,
                        effect=effect,
                    ),
                )
                if connive_ref
                else ()
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": TRICKSTERS_STRATAGEM_CONNIVE_OP,
                        "p2_b5_17_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "connive_target_ref": connive_ref,
                    }
                ),
                preparation_intents=(
                    TrickstersStratagemConniveDrawIntent(
                        actor=actor,
                        source_ref=source_ref,
                        connive_target_ref=connive_ref,
                        turn_sequence=turn_seq,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason="presupplied_connive_target",
                    prepend_effects=prepend,
                ),
            )

        if not legal:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": TRICKSTERS_STRATAGEM_CONNIVE_OP,
                        "p2_b5_17_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "connive_target_ref": None,
                    }
                ),
                preparation_intents=(
                    TrickstersStratagemConniveDrawIntent(
                        actor=actor,
                        source_ref=source_ref,
                        connive_target_ref=None,
                        turn_sequence=turn_seq,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason="no_own_creatures_to_connive",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Choose up to one creature you control to connive "
                f"({TRICKSTERS_STRATAGEM_NAME})."
            ),
            choice=ObjectChoice(
                field_name="connive_target_ref",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=0,
                maximum=1,
                optional=True,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": TRICKSTERS_STRATAGEM_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
                }
            ),
        )
        cont: dict[str, Any] = {
            "op": TRICKSTERS_STRATAGEM_CONNIVE_OP,
            "p2_b5_17_version": 1,
            "_actor": actor,
            "_source_ref": source_ref,
        }
        if "discard_card_ref" in effect:
            cont["discard_card_ref"] = effect.get("discard_card_ref")
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(cont),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_17_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_17_version for {TRICKSTERS_STRATAGEM_NAME} (connive)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        legal = legal_own_creatures(context, actor)
        connive_ref = _extract_optional_ref(response, "connive_target_ref")
        if connive_ref is not None and connive_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal connive target for {TRICKSTERS_STRATAGEM_NAME}: {connive_ref}"
            )
        turn_seq = _current_turn_sequence(context)
        prepend: tuple[dict[str, Any], ...] = (
            (
                self._discard_followup(
                    actor=actor,
                    source_ref=source_ref,
                    connive_target_ref=connive_ref,
                    effect=effect,
                ),
            )
            if connive_ref
            else ()
        )
        return SemanticChoiceCompletion(
            intents=(
                TrickstersStratagemConniveDrawIntent(
                    actor=actor,
                    source_ref=source_ref,
                    connive_target_ref=connive_ref,
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=prepend,
        )


# ---------------------------------------------------------------------------
# 8. Trickster's Stratagem — connive discard (+1/+1 counter if nonland)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TrickstersStratagemConniveDiscardChoiceHandler:
    operation: str = TRICKSTERS_STRATAGEM_CONNIVE_DISCARD_OP
    handler_id: str = TRICKSTERS_STRATAGEM_CONNIVE_DISCARD_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.connive_discard_and_counter"
    rule_references: tuple[str, ...] = ("701.47", "701.47a", "122.1")
    capability_dependencies: tuple[str, ...] = (TRICKSTERS_STRATAGEM_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_17_version",
        "_actor",
        "_source_ref",
        "connive_target_ref",
        "discard_card_ref",
    )
    private_data: tuple[str, ...] = ("legal_refs",)
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "connive_target_ref",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.hand",
        "players.zones.graveyard",
        "cards.counters",
    )
    replay_fixture: str = "tricksters_stratagem_connive_discard"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_17_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_17_version for {TRICKSTERS_STRATAGEM_NAME} (connive discard)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        connive_ref = str(effect.get("connive_target_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_hand_cards(context, actor)

        if "discard_card_ref" in effect:
            raw_discard = effect.get("discard_card_ref")
            discard_ref = str(raw_discard) if raw_discard else None
            if discard_ref is not None and discard_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal discard card for {TRICKSTERS_STRATAGEM_NAME} connive: {discard_ref}"
                )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": TRICKSTERS_STRATAGEM_CONNIVE_DISCARD_OP,
                        "p2_b5_17_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "connive_target_ref": connive_ref,
                        "discard_card_ref": discard_ref,
                    }
                ),
                preparation_intents=(
                    TrickstersStratagemConniveDiscardIntent(
                        actor=actor,
                        source_ref=source_ref,
                        connive_target_ref=connive_ref,
                        discard_card_ref=discard_ref,
                        turn_sequence=turn_seq,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason="presupplied_connive_discard",
                    prepend_effects=(),
                ),
            )

        if not legal:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": TRICKSTERS_STRATAGEM_CONNIVE_DISCARD_OP,
                        "p2_b5_17_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "connive_target_ref": connive_ref,
                        "discard_card_ref": None,
                    }
                ),
                preparation_intents=(
                    TrickstersStratagemConniveDiscardIntent(
                        actor=actor,
                        source_ref=source_ref,
                        connive_target_ref=connive_ref,
                        discard_card_ref=None,
                        turn_sequence=turn_seq,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason="empty_hand_no_discard",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Discard a card to finish conniving ({TRICKSTERS_STRATAGEM_NAME}). "
                f"If it is a nonland card, put a +1/+1 counter on {connive_ref}."
            ),
            choice=ObjectChoice(
                field_name="discard_card_ref",
                legal_refs=legal,
                zones=("hand",),
                minimum=1,
                maximum=1,
                distinct=True,
                visibility="actor_private",
            ),
            public_context=FrozenMap(
                {
                    "card_name": TRICKSTERS_STRATAGEM_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "connive_target_ref": connive_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": TRICKSTERS_STRATAGEM_CONNIVE_DISCARD_OP,
                    "p2_b5_17_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "connive_target_ref": connive_ref,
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
        if effect.get("p2_b5_17_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_17_version for {TRICKSTERS_STRATAGEM_NAME} (connive discard)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        connive_ref = str(effect.get("connive_target_ref") or "")
        legal = legal_hand_cards(context, actor)
        discard_ref = _extract_optional_ref(response, "discard_card_ref")
        if discard_ref is None or discard_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal discard card for {TRICKSTERS_STRATAGEM_NAME} connive: {discard_ref}"
            )
        turn_seq = _current_turn_sequence(context)
        return SemanticChoiceCompletion(
            intents=(
                TrickstersStratagemConniveDiscardIntent(
                    actor=actor,
                    source_ref=source_ref,
                    connive_target_ref=connive_ref,
                    discard_card_ref=discard_ref,
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
        )


P2_B5_17_CHOICE_HANDLERS = (
    ScoutTheCityChooseOneChoiceHandler(),
    ScoutTheCityLookAroundChoiceHandler(),
    ScoutTheCityLookAroundPickChoiceHandler(),
    ScoutTheCityBringDownChoiceHandler(),
    TrickstersStratagemChoiceHandler(),
    TrickstersStratagemTuckChoiceHandler(),
    TrickstersStratagemConniveChoiceHandler(),
    TrickstersStratagemConniveDiscardChoiceHandler(),
)
