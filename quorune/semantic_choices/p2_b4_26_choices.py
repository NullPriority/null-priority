"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-146``
(``p2-b4-26``).

1. ``ChanneledForceAdditionalCostChoiceHandler`` — Prompts controller via
   ``ObjectChoice`` to choose X cards in hand to discard as an additional cost
   (or auto-continues if ``discard_refs`` / ``card_refs`` are pre-selected, X=0,
   or hand is empty).
2. ``ChanneledForceResolveChoiceHandler`` — Auto-continues when
   ``target_player`` is supplied and either ``damage_target_ref`` is supplied
   or ``skip_damage_target`` is set / no legal creatures or planeswalkers exist;
   otherwise prompts optional ``ObjectChoice`` (minimum=0, maximum=1) for a
   target creature or planeswalker.
3. ``CrystallineResonanceCycleCopyChoiceHandler`` — Implements the optional
   "you may" copy choice when controller cycles a card: prompts optional
   ``ObjectChoice`` (minimum=0, maximum=1) over other battlefield permanents,
   or auto-continues if declined / pre-targeted / no other permanents exist.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_26_runtime import (
    CHANNELED_FORCE_COST_CAPABILITY,
    CHANNELED_FORCE_COST_HANDLER_ID,
    CHANNELED_FORCE_COST_OP,
    CHANNELED_FORCE_NAME,
    CHANNELED_FORCE_RESOLVE_CAPABILITY,
    CHANNELED_FORCE_RESOLVE_HANDLER_ID,
    CHANNELED_FORCE_RESOLVE_OP,
    CRYSTALLINE_RESONANCE_CAPABILITY,
    CRYSTALLINE_RESONANCE_HANDLER_ID,
    CRYSTALLINE_RESONANCE_NAME,
    CRYSTALLINE_RESONANCE_OP,
    ChanneledForceAdditionalCostIntent,
    ChanneledForceResolveIntent,
    CrystallineResonanceCycleCopyIntent,
    _current_turn_sequence,
    legal_creatures_and_planeswalkers,
    legal_hand_cards,
    legal_other_permanents,
    recorded_channeled_force_x,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_selected_refs(response: Any, field_name: str) -> tuple[str, ...]:
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "discard_refs",
            "card_refs",
            "selected_refs",
            "target_refs",
            "refs",
        ):
            if key in response:
                raw = response[key]
                break
        else:
            for key in ("target_ref", "copy_target_ref", "damage_target_ref", "object_ref", "selected_ref"):
                if key in response:
                    val = response[key]
                    raw = () if val is None or val == "" else (val,)
                    break
            else:
                raw = ()
    elif isinstance(response, (list, tuple)):
        raw = response
    elif isinstance(response, str):
        raw = (response,) if response else ()
    elif response is None:
        raw = ()
    else:
        raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")
    if isinstance(raw, str):
        return (raw,) if raw else ()
    if raw is None:
        return ()
    return tuple(str(ref) for ref in raw if ref is not None and str(ref))


# ---------------------------------------------------------------------------
# 1. Channeled Force — additional cost (discard X cards)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ChanneledForceAdditionalCostChoiceHandler:
    operation: str = CHANNELED_FORCE_COST_OP
    handler_id: str = CHANNELED_FORCE_COST_HANDLER_ID
    schema_version: int = 1
    family: str = "cost.additional_discard_x_cards"
    rule_references: tuple[str, ...] = ("107.3a", "118.8", "601.2b", "601.2h", "701.8")
    capability_dependencies: tuple[str, ...] = (CHANNELED_FORCE_COST_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_26_version",
        "_actor",
        "_source_ref",
        "x_value",
    )
    private_data: tuple[str, ...] = ("discard_refs",)
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "x_value",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.hand",
        "players.zones.graveyard",
        "players.stats",
    )
    replay_fixture: str = "channeled_force_additional_cost"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_146",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_26_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_26_version for Channeled Force (additional cost)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        hand_cards = legal_hand_cards(context, actor)
        hand_refs = tuple(str(c.ref) for c in hand_cards)

        preset_raw = effect.get("discard_refs", effect.get("card_refs"))
        if preset_raw is not None:
            preset_refs = tuple(str(r) for r in preset_raw if r)
            x_val = int(effect.get("x_value", len(preset_refs)))
            intent = ChanneledForceAdditionalCostIntent(
                actor=actor,
                source_ref=source_ref,
                x_value=max(0, x_val),
                discard_refs=preset_refs,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CHANNELED_FORCE_COST_OP,
                        "p2_b4_26_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "x_value": max(0, x_val),
                        "discard_refs": preset_refs,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason=f"{CHANNELED_FORCE_NAME}: discards pre-selected",
                    prepend_effects=(),
                ),
            )

        x_raw = effect.get("x_value")
        if x_raw is not None:
            x_val = max(0, int(x_raw))
            if x_val == 0 or not hand_refs:
                intent = ChanneledForceAdditionalCostIntent(
                    actor=actor,
                    source_ref=source_ref,
                    x_value=0,
                    discard_refs=(),
                    turn_sequence=turn_seq,
                )
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(
                        {
                            "op": CHANNELED_FORCE_COST_OP,
                            "p2_b4_26_version": 1,
                            "_actor": actor,
                            "_source_ref": source_ref,
                            "x_value": 0,
                            "discard_refs": (),
                        }
                    ),
                    preparation_intents=(intent,),
                    auto_continue=AutoContinue(
                        reason=f"{CHANNELED_FORCE_NAME}: X is 0 (no discards)",
                        prepend_effects=(),
                    ),
                )
            minimum = min(x_val, len(hand_refs))
            maximum = min(x_val, len(hand_refs))
        else:
            if not hand_refs:
                intent = ChanneledForceAdditionalCostIntent(
                    actor=actor,
                    source_ref=source_ref,
                    x_value=0,
                    discard_refs=(),
                    turn_sequence=turn_seq,
                )
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(
                        {
                            "op": CHANNELED_FORCE_COST_OP,
                            "p2_b4_26_version": 1,
                            "_actor": actor,
                            "_source_ref": source_ref,
                            "x_value": 0,
                            "discard_refs": (),
                        }
                    ),
                    preparation_intents=(intent,),
                    auto_continue=AutoContinue(
                        reason=f"{CHANNELED_FORCE_NAME}: hand empty (X=0)",
                        prepend_effects=(),
                    ),
                )
            minimum = 0
            maximum = len(hand_refs)
            x_val = maximum

        choice = ObjectChoice(
            field_name="discard_refs",
            legal_refs=hand_refs,
            zones=("hand",),
            minimum=minimum,
            maximum=maximum,
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=f"Discard {minimum} to {maximum} card(s) for {CHANNELED_FORCE_NAME}",
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": CHANNELED_FORCE_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "x_value": x_val,
                    "hand_size": len(hand_refs),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": CHANNELED_FORCE_COST_OP,
                    "p2_b4_26_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "x_value": x_val,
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
        if effect.get("p2_b4_26_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_26_version for Channeled Force (additional cost)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        selected = _extract_selected_refs(response, "discard_refs")
        legal_refs = {str(c.ref) for c in legal_hand_cards(context, actor)}
        valid_unique: list[str] = []
        seen: set[str] = set()
        for ref in selected:
            if ref in legal_refs and ref not in seen:
                seen.add(ref)
                valid_unique.append(ref)

        x_raw = effect.get("x_value")
        if x_raw is not None:
            x_cap = max(0, int(x_raw))
            valid_unique = valid_unique[:x_cap]

        intent = ChanneledForceAdditionalCostIntent(
            actor=actor,
            source_ref=source_ref,
            x_value=len(valid_unique),
            discard_refs=tuple(valid_unique),
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Channeled Force — resolution (draw X, deal X to up to 1 creature/PW)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ChanneledForceResolveChoiceHandler:
    operation: str = CHANNELED_FORCE_RESOLVE_OP
    handler_id: str = CHANNELED_FORCE_RESOLVE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.draw_x_and_deal_x_damage"
    rule_references: tuple[str, ...] = ("107.3a", "119.3", "120.3", "121.1", "608.2")
    capability_dependencies: tuple[str, ...] = (CHANNELED_FORCE_RESOLVE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_26_version",
        "_actor",
        "_source_ref",
        "x_value",
        "target_player",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "x_value",
        "target_player",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.library",
        "players.zones.hand",
        "cards.marked_damage",
        "cards.counters",
    )
    replay_fixture: str = "channeled_force_resolve"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_146",)

    def _resolve_x_value(
        self,
        effect: Mapping[str, Any],
        context: Any,
        *,
        actor: str,
        source_ref: str,
    ) -> int:
        if "x_value" in effect and effect["x_value"] is not None:
            return max(0, int(effect["x_value"]))
        recorded = recorded_channeled_force_x(
            context,
            actor=actor,
            source_ref=source_ref,
        )
        if recorded is not None:
            return max(0, recorded)
        return 0

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_26_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_26_version for Channeled Force (resolve)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        x_val = self._resolve_x_value(
            effect,
            context,
            actor=actor,
            source_ref=source_ref,
        )
        target_player = str(effect.get("target_player") or actor)

        has_damage_target_key = "damage_target_ref" in effect
        skip_damage = bool(effect.get("skip_damage_target", False))
        damage_target_ref = (
            str(effect["damage_target_ref"])
            if effect.get("damage_target_ref")
            else None
        )

        candidates = legal_creatures_and_planeswalkers(context)
        candidate_refs = tuple(str(c.ref) for c in candidates)

        if has_damage_target_key or skip_damage or not candidate_refs:
            intent = ChanneledForceResolveIntent(
                actor=actor,
                source_ref=source_ref,
                x_value=x_val,
                target_player=target_player,
                damage_target_ref=None if skip_damage else damage_target_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CHANNELED_FORCE_RESOLVE_OP,
                        "p2_b4_26_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "x_value": x_val,
                        "target_player": target_player,
                        "damage_target_ref": None if skip_damage else damage_target_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason=f"{CHANNELED_FORCE_NAME}: resolving draw X and optional damage",
                    prepend_effects=(),
                ),
            )

        choice = ObjectChoice(
            field_name="damage_target_ref",
            legal_refs=candidate_refs,
            zones=("battlefield",),
            minimum=0,
            maximum=1,
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"Choose up to one target creature or planeswalker for "
                f"{CHANNELED_FORCE_NAME} ({x_val} damage)"
            ),
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": CHANNELED_FORCE_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "x_value": x_val,
                    "target_player": target_player,
                    "candidate_refs": candidate_refs,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": CHANNELED_FORCE_RESOLVE_OP,
                    "p2_b4_26_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "x_value": x_val,
                    "target_player": target_player,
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
        if effect.get("p2_b4_26_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_26_version for Channeled Force (resolve)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        x_val = self._resolve_x_value(
            effect,
            context,
            actor=actor,
            source_ref=source_ref,
        )
        target_player = str(effect.get("target_player") or actor)

        selected = _extract_selected_refs(response, "damage_target_ref")
        legal_refs = {str(c.ref) for c in legal_creatures_and_planeswalkers(context)}
        chosen_ref: str | None = None
        for ref in selected:
            if ref in legal_refs:
                chosen_ref = ref
                break

        intent = ChanneledForceResolveIntent(
            actor=actor,
            source_ref=source_ref,
            x_value=x_val,
            target_player=target_player,
            damage_target_ref=chosen_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 3. Crystalline Resonance — cycle trigger copy
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CrystallineResonanceCycleCopyChoiceHandler:
    operation: str = CRYSTALLINE_RESONANCE_OP
    handler_id: str = CRYSTALLINE_RESONANCE_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.cycle_copy_permanent_until_next_turn"
    rule_references: tuple[str, ...] = (
        "400.7",
        "603.2",
        "611.2a",
        "613.1a",
        "702.29",
        "707.2",
    )
    capability_dependencies: tuple[str, ...] = (CRYSTALLINE_RESONANCE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_26_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
    )
    mutation_path: tuple[str, ...] = (
        "cards.annotations",
        "players.stats",
    )
    replay_fixture: str = "crystalline_resonance_cycle_copy"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_146",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_26_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_26_version for Crystalline Resonance"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        declined = bool(effect.get("decline", False)) or effect.get("should_copy") is False
        if declined:
            intent = CrystallineResonanceCycleCopyIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=None,
                should_copy=False,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CRYSTALLINE_RESONANCE_OP,
                        "p2_b4_26_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "should_copy": False,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason=f"{CRYSTALLINE_RESONANCE_NAME}: controller declined copy",
                    prepend_effects=(),
                ),
            )

        preset_target = effect.get("target_ref") or effect.get("copy_target_ref")
        if preset_target:
            target_ref = str(preset_target)
            intent = CrystallineResonanceCycleCopyIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=target_ref,
                should_copy=True,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CRYSTALLINE_RESONANCE_OP,
                        "p2_b4_26_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": target_ref,
                        "should_copy": True,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason=f"{CRYSTALLINE_RESONANCE_NAME}: target pre-selected",
                    prepend_effects=(),
                ),
            )

        candidates = legal_other_permanents(context, source_ref)
        candidate_refs = tuple(str(c.ref) for c in candidates)
        if not candidate_refs:
            intent = CrystallineResonanceCycleCopyIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=None,
                should_copy=False,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CRYSTALLINE_RESONANCE_OP,
                        "p2_b4_26_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "should_copy": False,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason=f"{CRYSTALLINE_RESONANCE_NAME}: no other permanents to copy",
                    prepend_effects=(),
                ),
            )

        choice = ObjectChoice(
            field_name="target_ref",
            legal_refs=candidate_refs,
            zones=("battlefield",),
            minimum=0,
            maximum=1,
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"You may choose another target permanent for "
                f"{CRYSTALLINE_RESONANCE_NAME} to copy until your next turn"
            ),
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": CRYSTALLINE_RESONANCE_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "candidate_refs": candidate_refs,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": CRYSTALLINE_RESONANCE_OP,
                    "p2_b4_26_version": 1,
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
        if effect.get("p2_b4_26_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_26_version for Crystalline Resonance"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        if isinstance(response, Mapping) and (
            response.get("decline") is True or response.get("should_copy") is False
        ):
            intent = CrystallineResonanceCycleCopyIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=None,
                should_copy=False,
                turn_sequence=turn_seq,
            )
            return SemanticChoiceCompletion(
                intents=(intent,),
                prepend_effects=(),
            )

        selected = _extract_selected_refs(response, "target_ref")
        legal_refs = {str(c.ref) for c in legal_other_permanents(context, source_ref)}
        chosen_ref: str | None = None
        for ref in selected:
            if ref in legal_refs:
                chosen_ref = ref
                break

        intent = CrystallineResonanceCycleCopyIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=chosen_ref,
            should_copy=chosen_ref is not None,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B4_26_CHOICE_HANDLERS: tuple[Any, ...] = (
    ChanneledForceAdditionalCostChoiceHandler(),
    ChanneledForceResolveChoiceHandler(),
    CrystallineResonanceCycleCopyChoiceHandler(),
)
