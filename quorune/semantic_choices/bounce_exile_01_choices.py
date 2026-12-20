"""Consolidated P2 Stage B choices module: bounce_exile_01_choices.

Bundles: p2_b2_14_choices, p2_b5_15_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.bounce_exile_01_runtime import (
    MEMORY_WORM_DISCARD_HANDLER_ID,
    MEMORY_WORM_DISCARD_OP,
    MEMORY_WORM_RUNTIME_DEPS,
    MISSY_APPLY_OP,
    MISSY_END_STEP_HANDLER_ID,
    MISSY_END_STEP_OP,
    MISSY_END_STEP_RUNTIME_DEPS,
    MemoryWormDiscardDrawCounterIntent,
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
from ..semantic_runtime.bounce_exile_cruel_doomfall_runtime import (
    CRUEL_ALLIANCE_CAPABILITY,
    CRUEL_ALLIANCE_HANDLER_ID,
    CRUEL_ALLIANCE_NAME,
    CRUEL_ALLIANCE_OP,
    CRUEL_ALLIANCE_TEAMWORK_CAPABILITY,
    CRUEL_ALLIANCE_TEAMWORK_HANDLER_ID,
    CRUEL_ALLIANCE_TEAMWORK_OP,
    CRUEL_ALLIANCE_TEAMWORK_THRESHOLD,
    DOOMFALL_CAPABILITY,
    DOOMFALL_EXILE_CREATURE_HANDLER_ID,
    DOOMFALL_EXILE_CREATURE_OP,
    DOOMFALL_EXILE_HAND_CARD_HANDLER_ID,
    DOOMFALL_EXILE_HAND_CARD_OP,
    DOOMFALL_HANDLER_ID,
    DOOMFALL_MODE_EXILE_CREATURE,
    DOOMFALL_MODE_EXILE_HAND_NONLAND,
    DOOMFALL_MODES,
    DOOMFALL_NAME,
    DOOMFALL_OP,
    CruelAllianceIntent,
    CruelAllianceTeamworkIntent,
    DoomfallExileCreatureIntent,
    DoomfallExileHandCardIntent,
    DoomfallIntent,
    _card_by_object_id_or_ref,
    _current_turn_sequence,
    _stack_item_teamwork_used,
    build_teamwork_declaration,
    hand_card_refs,
    legal_creatures_controlled_by,
    legal_cruel_alliance_targets,
    legal_doomfall_opponents,
    legal_nonland_hand_cards,
    legal_teamwork_creatures,
    resolve_teamwork_payment,
)


# === p2_b2_14_choices ===
@dataclass(frozen=True, slots=True)
class MemoryWormDiscardChoiceHandler:
    operation: str = MEMORY_WORM_DISCARD_OP
    handler_id: str = MEMORY_WORM_DISCARD_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("120.3a", "603.2", "608.2h", "701.9")
    capability_dependencies: tuple[str, ...] = MEMORY_WORM_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_14_version",
        "player",
        "counter",
        "_controller",
        "_target_player",
        "_source_ref",
        "_source_object_id",
        "_source_logical_object_id",
        "_candidates",
    )
    private_data: tuple[str, ...] = ("_candidates",)
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("MemoryWormDiscardDrawCounterIntent",)
    replay_fixture: str = "memory-worm"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_29",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = effect.get("_controller")
        target_player = effect.get("_target_player")
        counter = str(effect.get("counter") or "+1/+1")
        source_oid = effect.get("_source_object_id")
        source_logical = effect.get("_source_logical_object_id")
        if type(controller) is not str or not controller:
            raise SemanticChoiceError("Memory Worm discard effect is missing controller")
        if type(target_player) is not str or target_player not in context.query.active_seats:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="Target player is no longer in the game."),
            )
        reason = str(context.stack_label or "Memory Worm")
        hand_rows = [
            row
            for row in context.query.objects(zones=("hand",), owner=target_player)
            if row.owner == target_player
        ]
        if len(hand_rows) == 0:
            intent = MemoryWormDiscardDrawCounterIntent(
                actor=controller,
                stack_ref=context.stack_ref,
                target_player=target_player,
                discard_ref=None,
                discard_expected_logical_object_id=None,
                source_object_id=source_oid if isinstance(source_oid, str) else None,
                source_logical_object_id=source_logical if isinstance(source_logical, str) else None,
                counter=counter,
                reason=reason,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="No cards in hand to discard; drawing a card and adding counter.",
                ),
            )
        if len(hand_rows) == 1:
            only = hand_rows[0]
            intent = MemoryWormDiscardDrawCounterIntent(
                actor=controller,
                stack_ref=context.stack_ref,
                target_player=target_player,
                discard_ref=only.ref,
                discard_expected_logical_object_id=only.logical_object_id,
                source_object_id=source_oid if isinstance(source_oid, str) else None,
                source_logical_object_id=source_logical if isinstance(source_logical, str) else None,
                counter=counter,
                reason=reason,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="Only one card in hand to discard.",
                ),
            )
        candidates = FrozenMap({row.ref: row.logical_object_id for row in hand_rows})
        legal_refs = tuple(sorted(candidates))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Discard a card, then draw a card.",
                choice=ObjectChoice(
                    "cards",
                    legal_refs,
                    ("hand",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                    visibility="actor_private",
                    owner_relation="actor",
                    controller_relation="actor",
                ),
                public_context=FrozenMap({"target_player": target_player}),
            ),
            continuation_effect=FrozenMap({
                **dict(effect),
                "player": target_player,
                "_candidates": candidates,
            }),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        controller = effect.get("_controller")
        target_player = effect.get("_target_player")
        counter = str(effect.get("counter") or "+1/+1")
        candidates = effect.get("_candidates")
        if (
            type(controller) is not str
            or type(target_player) is not str
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError("Memory Worm continuation is invalid")
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) != 1:
            raise SemanticChoiceError("Choose exactly one card from your hand to discard")
        ref = selected[0]
        if type(ref) is not str or ref not in candidates:
            raise SemanticChoiceError(f"Card {ref!r} is not a legal discard choice")
        expected_logical = candidates[ref]
        source_oid = effect.get("_source_object_id")
        source_logical = effect.get("_source_logical_object_id")
        reason = str(
            continuation.semantic_frame.label
            if hasattr(continuation.semantic_frame, "label")
            else "Memory Worm"
        )
        intent = MemoryWormDiscardDrawCounterIntent(
            actor=controller,
            stack_ref=continuation.stack_ref,
            target_player=target_player,
            discard_ref=ref,
            discard_expected_logical_object_id=expected_logical,
            source_object_id=source_oid if isinstance(source_oid, str) else None,
            source_logical_object_id=source_logical if isinstance(source_logical, str) else None,
            counter=counter,
            reason=reason,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True, slots=True)
class MissyEndStepVillainousChoiceHandler:
    operation: str = MISSY_END_STEP_OP
    handler_id: str = MISSY_END_STEP_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("311.7", "603.2", "701.55")
    capability_dependencies: tuple[str, ...] = MISSY_END_STEP_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_14_version",
        "player",
        "_controller",
        "_remaining_opponents",
        "_has_opponents",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = ("MissyVillainousApplyHandler",)
    replay_fixture: str = "missy"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_29",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = effect.get("_controller")
        current = effect.get("player")
        remaining = list(effect.get("_remaining_opponents") or ())
        has_opponents = bool(effect.get("_has_opponents", current != controller))
        if type(controller) is not str or not controller:
            raise SemanticChoiceError("Missy villainous choice is missing controller")
        if not has_opponents:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="No opponents to face a villainous choice."),
            )
        # Skip departed opponents in turn order.
        while type(current) is str and (current not in context.query.active_seats or current == controller):
            if not remaining:
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(dict(effect)),
                    auto_continue=AutoContinue(reason="No active opponents remaining."),
                )
            current = remaining.pop(0)
        if type(current) is not str or current not in context.query.active_seats:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="No active opponents remaining."),
            )
        # Per Scryfall 2023-10-13: Both options are ALWAYS legal, even if impossible.
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    "Face a villainous choice — 'damage': Each artifact creature Missy's "
                    "controller controls deals 1 damage to you; 'draw_chaos': Missy's "
                    "controller draws a card and chaos ensues."
                ),
                choice=ScalarChoice(
                    field_name="choice",
                    legal_values=("damage", "draw_chaos"),
                ),
                public_context=FrozenMap({
                    "controller": controller,
                    "opponent": current,
                    "remaining_opponents": tuple(remaining),
                }),
            ),
            continuation_effect=FrozenMap({
                **dict(effect),
                "player": current,
                "_controller": controller,
                "_remaining_opponents": tuple(remaining),
                "_has_opponents": True,
            }),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        controller = effect.get("_controller")
        opponent = effect.get("player")
        remaining = list(effect.get("_remaining_opponents") or ())
        if type(controller) is not str or type(opponent) is not str:
            raise SemanticChoiceError("Missy villainous continuation is invalid")
        branch = response.get("choice")
        if branch not in ("damage", "draw_chaos"):
            raise SemanticChoiceError(
                f"Invalid villainous choice {branch!r}; expected 'damage' or 'draw_chaos'"
            )
        # CR 701.55 / Scryfall 2023-10-13: Perform THIS opponent's chosen action
        # immediately BEFORE the next opponent in turn order makes their choice.
        followups: list[FrozenMap] = [
            FrozenMap({
                "op": MISSY_APPLY_OP,
                "p2_b2_14_version": 1,
                "_controller": controller,
                "opponent": opponent,
                "branch": branch,
            })
        ]
        if remaining:
            followups.append(
                FrozenMap({
                    "op": MISSY_END_STEP_OP,
                    "p2_b2_14_version": 1,
                    "player": remaining[0],
                    "_controller": controller,
                    "_remaining_opponents": list(remaining[1:]),
                    "_has_opponents": True,
                })
            )
        return SemanticChoiceCompletion(prepend_effects=tuple(followups))


P2_B2_14_CHOICE_HANDLERS = (
    MemoryWormDiscardChoiceHandler(),
    MissyEndStepVillainousChoiceHandler(),
)


# === p2_b5_15_choices ===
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
            "creature_ref",
            "chosen_ref",
            "card_ref",
            "object_ref",
            "selected_ref",
        ):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _extract_ref_tuple(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)):
        return tuple(str(x) for x in response if x is not None and str(x))
    if isinstance(response, Mapping):
        for key in (field_name, "tap_refs", "selected_refs", "refs"):
            if key in response:
                return _extract_ref_tuple(response[key], field_name)
        return ()
    raise SemanticChoiceError(f"Unsupported ref list response: {type(response).__name__}")


def _doomfall_followup(
    *,
    mode: str,
    actor: str,
    target_opponent: str,
    source_ref: str,
) -> dict[str, Any]:
    if mode == DOOMFALL_MODE_EXILE_CREATURE:
        return {
            "op": DOOMFALL_EXILE_CREATURE_OP,
            "p2_b5_15_version": 1,
            "_actor": target_opponent,
            "_controller": actor,
            "_source_ref": source_ref,
        }
    return {
        "op": DOOMFALL_EXILE_HAND_CARD_OP,
        "p2_b5_15_version": 1,
        "_actor": actor,
        "target_opponent": target_opponent,
        "_source_ref": source_ref,
    }


# ---------------------------------------------------------------------------
# 1. Cruel Alliance — Teamwork 2 optional additional cost
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CruelAllianceTeamworkChoiceHandler:
    operation: str = CRUEL_ALLIANCE_TEAMWORK_OP
    handler_id: str = CRUEL_ALLIANCE_TEAMWORK_HANDLER_ID
    schema_version: int = 1
    family: str = "casting.teamwork.tap_creatures_total_power"
    rule_references: tuple[str, ...] = ("118.8", "601.2b", "601.2h")
    capability_dependencies: tuple[str, ...] = (CRUEL_ALLIANCE_TEAMWORK_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_15_version",
        "_actor",
        "_source_ref",
        "declared",
        "tap_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "threshold",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = ("cards.tapped", "stack.context")
    replay_fixture: str = "cruel_alliance_tap_creatures_cost"

    def _build_and_validate(
        self,
        context: Any,
        actor: str,
        source_ref: str,
        *,
        declared: bool,
        tap_refs: tuple[str, ...],
    ) -> Any:
        try:
            declaration = build_teamwork_declaration(
                context,
                declared=declared,
                tap_refs=tap_refs,
                threshold=CRUEL_ALLIANCE_TEAMWORK_THRESHOLD,
            )
            if declared:
                source_card = _card_by_object_id_or_ref(context, source_ref) if source_ref else None
                resolve_teamwork_payment(context, actor, source_card, declaration)
            return declaration
        except ValueError as exc:
            raise SemanticChoiceError(str(exc)) from exc

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_15_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_15_version for {CRUEL_ALLIANCE_NAME} (additional cost)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_teamwork_creatures(context, actor, source_ref=source_ref)

        if "declared" in effect:
            declared = bool(effect.get("declared"))
            tap_refs = _extract_ref_tuple(effect.get("tap_refs"), "tap_refs") if declared else ()
            declaration = self._build_and_validate(
                context,
                actor,
                source_ref,
                declared=declared,
                tap_refs=tap_refs,
            )
            intent = CruelAllianceTeamworkIntent(
                actor=actor,
                source_ref=source_ref,
                declaration=declaration,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CRUEL_ALLIANCE_TEAMWORK_OP,
                        "p2_b5_15_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "declared": declared,
                        "tap_refs": tap_refs,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_additional_cost",
                    prepend_effects=(),
                ),
            )

        if not legal:
            declaration = build_teamwork_declaration(
                context,
                declared=False,
                tap_refs=(),
                threshold=CRUEL_ALLIANCE_TEAMWORK_THRESHOLD,
            )
            intent = CruelAllianceTeamworkIntent(
                actor=actor,
                source_ref=source_ref,
                declaration=declaration,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CRUEL_ALLIANCE_TEAMWORK_OP,
                        "p2_b5_15_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "declared": False,
                        "tap_refs": (),
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_untapped_creatures",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Optionally tap untapped creatures you control with total power "
                f"{CRUEL_ALLIANCE_TEAMWORK_THRESHOLD} or more for {CRUEL_ALLIANCE_NAME}."
            ),
            choice=ObjectChoice(
                field_name="tap_refs",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=0,
                maximum=len(legal),
                optional=True,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": CRUEL_ALLIANCE_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "threshold": CRUEL_ALLIANCE_TEAMWORK_THRESHOLD,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": CRUEL_ALLIANCE_TEAMWORK_OP,
                    "p2_b5_15_version": 1,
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
        if effect.get("p2_b5_15_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_15_version for {CRUEL_ALLIANCE_NAME} (additional cost)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        if isinstance(response, Mapping) and "declared" in response:
            declared = bool(response.get("declared"))
            tap_refs = _extract_ref_tuple(response.get("tap_refs"), "tap_refs")
            if not declared and tap_refs:
                raise SemanticChoiceError("Cannot supply tapped creatures when declining additional cost")
        else:
            tap_refs = _extract_ref_tuple(response, "tap_refs")
            declared = bool(tap_refs)

        declaration = self._build_and_validate(
            context,
            actor,
            source_ref,
            declared=declared,
            tap_refs=tap_refs,
        )
        intent = CruelAllianceTeamworkIntent(
            actor=actor,
            source_ref=source_ref,
            declaration=declaration,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. Cruel Alliance — exile creature (MV <= 3, or any + gain 3 life)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CruelAllianceChoiceHandler:
    operation: str = CRUEL_ALLIANCE_OP
    handler_id: str = CRUEL_ALLIANCE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.exile_creature_upgraded_by_cost"
    rule_references: tuple[str, ...] = ("115.1", "119.3", "406.1", "608.2b")
    capability_dependencies: tuple[str, ...] = (CRUEL_ALLIANCE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_15_version",
        "_actor",
        "_source_ref",
        "teamwork_used",
        "target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "upgraded",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.battlefield",
        "players.zones.exile",
        "players.life",
    )
    replay_fixture: str = "cruel_alliance_exile_creature"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_15_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_15_version for {CRUEL_ALLIANCE_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        upgraded = bool(effect.get("teamwork_used", False)) or _stack_item_teamwork_used(
            context, source_ref
        )
        legal = legal_cruel_alliance_targets(context, teamwork_used=upgraded)

        if "target_ref" in effect:
            raw_target = effect.get("target_ref")
            target_ref = str(raw_target) if raw_target else None
            if target_ref is not None and target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal target for {CRUEL_ALLIANCE_NAME}: {target_ref}"
                )
            intent = CruelAllianceIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=target_ref,
                teamwork_used=upgraded,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CRUEL_ALLIANCE_OP,
                        "p2_b5_15_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "teamwork_used": upgraded,
                        "target_ref": target_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_target",
                    prepend_effects=(),
                ),
            )

        if not legal:
            intent = CruelAllianceIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=None,
                teamwork_used=upgraded,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CRUEL_ALLIANCE_OP,
                        "p2_b5_15_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "teamwork_used": upgraded,
                        "target_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_targets",
                    prepend_effects=(),
                ),
            )

        prompt = (
            f"Choose any creature to exile ({CRUEL_ALLIANCE_NAME}; you will gain 3 life)."
            if upgraded
            else f"Choose a creature with mana value 3 or less to exile ({CRUEL_ALLIANCE_NAME})."
        )
        request = SemanticChoiceRequest(
            prompt=prompt,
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
                    "card_name": CRUEL_ALLIANCE_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "upgraded": upgraded,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": CRUEL_ALLIANCE_OP,
                    "p2_b5_15_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "teamwork_used": upgraded,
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
        if effect.get("p2_b5_15_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_15_version for {CRUEL_ALLIANCE_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        upgraded = bool(effect.get("teamwork_used", False)) or _stack_item_teamwork_used(
            context, source_ref
        )
        legal = legal_cruel_alliance_targets(context, teamwork_used=upgraded)
        target_ref = _extract_optional_ref(response, "target_ref")
        if target_ref is None or target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal target for {CRUEL_ALLIANCE_NAME}: {target_ref}"
            )
        turn_seq = _current_turn_sequence(context)
        intent = CruelAllianceIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            teamwork_used=upgraded,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 3. Doomfall — modal choice (exile creature vs reveal & exile nonland)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DoomfallChoiceHandler:
    operation: str = DOOMFALL_OP
    handler_id: str = DOOMFALL_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.modal_exile_creature_or_hand_nonland"
    rule_references: tuple[str, ...] = ("406.1", "608.2", "700.2", "701.16")
    capability_dependencies: tuple[str, ...] = (DOOMFALL_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_15_version",
        "_actor",
        "_source_ref",
        "mode",
        "target_opponent",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_modes",
        "legal_opponents",
    )
    mutation_path: tuple[str, ...] = ("state.events",)
    replay_fixture: str = "doomfall_modal_choice"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_15_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_15_version for {DOOMFALL_NAME}")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        opponents = legal_doomfall_opponents(context, actor)

        if "mode" in effect:
            mode = str(effect.get("mode") or "")
            if mode not in DOOMFALL_MODES:
                raise SemanticChoiceError(f"Illegal mode for {DOOMFALL_NAME}: {mode}")
            raw_opp = effect.get("target_opponent")
            target_opponent = str(raw_opp) if raw_opp else (opponents[0] if opponents else None)
            if target_opponent is not None and target_opponent not in opponents:
                raise SemanticChoiceError(
                    f"Illegal target opponent for {DOOMFALL_NAME}: {target_opponent}"
                )
            prepend: tuple[dict[str, Any], ...] = (
                (
                    _doomfall_followup(
                        mode=mode,
                        actor=actor,
                        target_opponent=target_opponent,
                        source_ref=source_ref,
                    ),
                )
                if target_opponent is not None
                else ()
            )
            intent = DoomfallIntent(
                actor=actor,
                source_ref=source_ref,
                mode=mode,
                target_opponent=target_opponent,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": DOOMFALL_OP,
                        "p2_b5_15_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "mode": mode,
                        "target_opponent": target_opponent,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_mode",
                    prepend_effects=prepend,
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Choose a mode for {DOOMFALL_NAME}: "
                f"'{DOOMFALL_MODE_EXILE_CREATURE}' or '{DOOMFALL_MODE_EXILE_HAND_NONLAND}'."
            ),
            choice=ScalarChoice(
                field_name="mode",
                legal_values=DOOMFALL_MODES,
            ),
            public_context=FrozenMap(
                {
                    "card_name": DOOMFALL_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_modes": DOOMFALL_MODES,
                    "legal_opponents": opponents,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": DOOMFALL_OP,
                    "p2_b5_15_version": 1,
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
        if effect.get("p2_b5_15_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_15_version for {DOOMFALL_NAME}")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        opponents = legal_doomfall_opponents(context, actor)

        if isinstance(response, str):
            mode = response
            target_opponent = opponents[0] if opponents else None
        elif isinstance(response, Mapping):
            mode = str(response.get("mode") or "")
            raw_opp = response.get("target_opponent") or effect.get("target_opponent")
            target_opponent = str(raw_opp) if raw_opp else (opponents[0] if opponents else None)
        else:
            raise SemanticChoiceError(
                f"Unsupported mode choice response: {type(response).__name__}"
            )

        if mode not in DOOMFALL_MODES:
            raise SemanticChoiceError(f"Illegal mode for {DOOMFALL_NAME}: {mode}")
        if target_opponent is not None and target_opponent not in opponents:
            raise SemanticChoiceError(
                f"Illegal target opponent for {DOOMFALL_NAME}: {target_opponent}"
            )

        prepend: tuple[dict[str, Any], ...] = (
            (
                _doomfall_followup(
                    mode=mode,
                    actor=actor,
                    target_opponent=target_opponent,
                    source_ref=source_ref,
                ),
            )
            if target_opponent is not None
            else ()
        )
        intent = DoomfallIntent(
            actor=actor,
            source_ref=source_ref,
            mode=mode,
            target_opponent=target_opponent,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=prepend)


# ---------------------------------------------------------------------------
# 4. Doomfall mode 1 — target opponent exiles a creature they control
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DoomfallExileCreatureChoiceHandler:
    operation: str = DOOMFALL_EXILE_CREATURE_OP
    handler_id: str = DOOMFALL_EXILE_CREATURE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.opponent_exiles_creature"
    rule_references: tuple[str, ...] = ("406.1", "608.2")
    capability_dependencies: tuple[str, ...] = (DOOMFALL_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_15_version",
        "_actor",
        "_controller",
        "_source_ref",
        "creature_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "target_opponent",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.battlefield",
        "players.zones.exile",
    )
    replay_fixture: str = "doomfall_opponent_exile_creature"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_15_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_15_version for {DOOMFALL_NAME} (exile creature)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        controller = str(effect.get("_controller") or actor)
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_creatures_controlled_by(context, actor)

        if "creature_ref" in effect:
            raw_ref = effect.get("creature_ref")
            creature_ref = str(raw_ref) if raw_ref else None
            if creature_ref is not None and creature_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal creature to exile for {DOOMFALL_NAME}: {creature_ref}"
                )
            intent = DoomfallExileCreatureIntent(
                actor=actor,
                controller=controller,
                source_ref=source_ref,
                creature_ref=creature_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": DOOMFALL_EXILE_CREATURE_OP,
                        "p2_b5_15_version": 1,
                        "_actor": actor,
                        "_controller": controller,
                        "_source_ref": source_ref,
                        "creature_ref": creature_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_creature",
                    prepend_effects=(),
                ),
            )

        if not legal:
            intent = DoomfallExileCreatureIntent(
                actor=actor,
                controller=controller,
                source_ref=source_ref,
                creature_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": DOOMFALL_EXILE_CREATURE_OP,
                        "p2_b5_15_version": 1,
                        "_actor": actor,
                        "_controller": controller,
                        "_source_ref": source_ref,
                        "creature_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_creatures_to_exile",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose a creature you control to exile ({DOOMFALL_NAME}).",
            choice=ObjectChoice(
                field_name="creature_ref",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": DOOMFALL_NAME,
                    "source_ref": source_ref,
                    "target_opponent": actor,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": DOOMFALL_EXILE_CREATURE_OP,
                    "p2_b5_15_version": 1,
                    "_actor": actor,
                    "_controller": controller,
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
        if effect.get("p2_b5_15_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_15_version for {DOOMFALL_NAME} (exile creature)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        controller = str(effect.get("_controller") or actor)
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_creatures_controlled_by(context, actor)
        creature_ref = _extract_optional_ref(response, "creature_ref")
        if creature_ref is None or creature_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal creature to exile for {DOOMFALL_NAME}: {creature_ref}"
            )
        intent = DoomfallExileCreatureIntent(
            actor=actor,
            controller=controller,
            source_ref=source_ref,
            creature_ref=creature_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 5. Doomfall mode 2 — reveal hand, caster exiles a nonland card
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DoomfallExileHandCardChoiceHandler:
    operation: str = DOOMFALL_EXILE_HAND_CARD_OP
    handler_id: str = DOOMFALL_EXILE_HAND_CARD_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.reveal_hand_exile_nonland"
    rule_references: tuple[str, ...] = ("406.1", "608.2", "701.16")
    capability_dependencies: tuple[str, ...] = (DOOMFALL_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_15_version",
        "_actor",
        "_source_ref",
        "target_opponent",
        "chosen_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "target_opponent",
        "revealed_refs",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.hand",
        "players.zones.exile",
    )
    replay_fixture: str = "doomfall_reveal_hand_exile_nonland"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_15_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_15_version for {DOOMFALL_NAME} (exile hand card)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        target_opponent = str(effect.get("target_opponent") or "")
        turn_seq = _current_turn_sequence(context)
        revealed = hand_card_refs(context, target_opponent)
        legal = legal_nonland_hand_cards(context, target_opponent)

        if "chosen_ref" in effect:
            raw_ref = effect.get("chosen_ref")
            chosen_ref = str(raw_ref) if raw_ref else None
            if chosen_ref is not None and chosen_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal nonland card in hand for {DOOMFALL_NAME}: {chosen_ref}"
                )
            intent = DoomfallExileHandCardIntent(
                actor=actor,
                source_ref=source_ref,
                target_opponent=target_opponent,
                revealed_refs=revealed,
                chosen_ref=chosen_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": DOOMFALL_EXILE_HAND_CARD_OP,
                        "p2_b5_15_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_opponent": target_opponent,
                        "chosen_ref": chosen_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_hand_card",
                    prepend_effects=(),
                ),
            )

        if not legal:
            intent = DoomfallExileHandCardIntent(
                actor=actor,
                source_ref=source_ref,
                target_opponent=target_opponent,
                revealed_refs=revealed,
                chosen_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": DOOMFALL_EXILE_HAND_CARD_OP,
                        "p2_b5_15_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_opponent": target_opponent,
                        "chosen_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_nonland_cards_in_hand",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Choose a nonland card from {target_opponent}'s revealed hand to exile "
                f"({DOOMFALL_NAME})."
            ),
            choice=ObjectChoice(
                field_name="chosen_ref",
                legal_refs=legal,
                zones=("hand",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": DOOMFALL_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "target_opponent": target_opponent,
                    "revealed_refs": revealed,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": DOOMFALL_EXILE_HAND_CARD_OP,
                    "p2_b5_15_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "target_opponent": target_opponent,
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
        if effect.get("p2_b5_15_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_15_version for {DOOMFALL_NAME} (exile hand card)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        target_opponent = str(effect.get("target_opponent") or "")
        turn_seq = _current_turn_sequence(context)
        revealed = hand_card_refs(context, target_opponent)
        legal = legal_nonland_hand_cards(context, target_opponent)
        chosen_ref = _extract_optional_ref(response, "chosen_ref")
        if chosen_ref is None or chosen_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal nonland card in hand for {DOOMFALL_NAME}: {chosen_ref}"
            )
        intent = DoomfallExileHandCardIntent(
            actor=actor,
            source_ref=source_ref,
            target_opponent=target_opponent,
            revealed_refs=revealed,
            chosen_ref=chosen_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_15_CHOICE_HANDLERS = (
    CruelAllianceTeamworkChoiceHandler(),
    CruelAllianceChoiceHandler(),
    DoomfallChoiceHandler(),
    DoomfallExileCreatureChoiceHandler(),
    DoomfallExileHandCardChoiceHandler(),
)


__all__ = [
    "MemoryWormDiscardChoiceHandler",
    "MissyEndStepVillainousChoiceHandler",
    "P2_B2_14_CHOICE_HANDLERS",
]
