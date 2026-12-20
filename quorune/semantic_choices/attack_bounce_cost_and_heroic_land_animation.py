"""Semantic choice handlers for Floodtide Serpent (choose an enchantment you
control to return to its owner's hand as attackers are declared) and Anthousa,
Setessan Hero (Heroic trigger: choose up to three target lands you control to
become 2/2 Warrior creatures until end of turn while remaining lands).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.attack_bounce_cost_and_heroic_land_animation import (
    ANTHOUSA_CAPABILITY,
    ANTHOUSA_HANDLER_ID,
    ANTHOUSA_MAX_TARGETS,
    ANTHOUSA_NAME,
    ANTHOUSA_OP,
    AnthousaHeroicIntent,
    FLOODTIDE_SERPENT_CAPABILITY,
    FLOODTIDE_SERPENT_HANDLER_ID,
    FLOODTIDE_SERPENT_NAME,
    FLOODTIDE_SERPENT_OP,
    FloodtideSerpentAttackCostIntent,
    controlled_enchantment_refs_for,
    legal_anthousa_land_refs_for,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from .semantic_choice_helpers_01 import (
    shared_extract_str_01e289f5 as _extract_str,
)


def _optional_int(value: Any) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


@dataclass(frozen=True)
class FloodtideSerpentAttackCostChoiceHandler:
    handler_id: str = FLOODTIDE_SERPENT_HANDLER_ID
    operation: str = FLOODTIDE_SERPENT_OP
    capability: str = FLOODTIDE_SERPENT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 118.12",
        "CR 400.7",
        "CR 508.1d",
        "CR 508.1h",
    )
    capability_dependencies: tuple[str, ...] = (FLOODTIDE_SERPENT_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        turn_seq = _optional_int(effect.get("turn_sequence"))
        combat_idx = _optional_int(effect.get("combat_index"))
        declined = bool(effect.get("declined", False))

        if declined:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="floodtide_serpent_declined"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    FloodtideSerpentAttackCostIntent(
                        controller=controller,
                        source_ref=source_ref,
                        enchantment_ref="",
                        declined=True,
                        turn_sequence=turn_seq,
                        combat_index=combat_idx,
                    ),
                ),
            )

        legal_refs = controlled_enchantment_refs_for(host_or_query, controller)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="floodtide_serpent_no_enchantment"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    FloodtideSerpentAttackCostIntent(
                        controller=controller,
                        source_ref=source_ref,
                        enchantment_ref="",
                        declined=True,
                        turn_sequence=turn_seq,
                        combat_index=combat_idx,
                    ),
                ),
            )

        explicit_ref = effect.get("enchantment_ref")
        if explicit_ref is not None:
            ref_str = str(explicit_ref).strip()
            if not ref_str:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="floodtide_serpent_declined"),
                    continuation_effect=FrozenMap({}),
                    preparation_intents=(
                        FloodtideSerpentAttackCostIntent(
                            controller=controller,
                            source_ref=source_ref,
                            enchantment_ref="",
                            declined=True,
                            turn_sequence=turn_seq,
                            combat_index=combat_idx,
                        ),
                    ),
                )
            if ref_str not in legal_refs:
                raise SemanticChoiceError(
                    f"{FLOODTIDE_SERPENT_NAME}: {ref_str!r} is not a legal "
                    f"enchantment controlled by {controller!r}"
                )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="floodtide_serpent_explicit_enchantment"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    FloodtideSerpentAttackCostIntent(
                        controller=controller,
                        source_ref=source_ref,
                        enchantment_ref=ref_str,
                        declined=False,
                        turn_sequence=turn_seq,
                        combat_index=combat_idx,
                    ),
                ),
            )

        continuation = {
            "op": FLOODTIDE_SERPENT_OP,
            "controller": controller,
            "source_ref": source_ref,
            "turn_sequence": turn_seq,
            "combat_index": combat_idx,
            "legal_refs": legal_refs,
        }
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{FLOODTIDE_SERPENT_NAME}: return an enchantment you control "
                    "to its owner's hand to attack this combat."
                ),
                choice=ObjectChoice(
                    field_name="enchantment_ref",
                    legal_refs=legal_refs,
                    zones=("battlefield",),
                    minimum=1,
                    maximum=1,
                ),
                public_context=FrozenMap(
                    {
                        "source_name": FLOODTIDE_SERPENT_NAME,
                        "source_ref": source_ref,
                        "controller": controller,
                        "turn_sequence": turn_seq,
                        "combat_index": combat_idx,
                    }
                ),
                simultaneous_actors=(),
            ),
            continuation_effect=FrozenMap(continuation),
            preparation_intents=(),
            auto_continue=None,
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        continuation_effect: Mapping[str, Any],
        response: Mapping[str, Any],
    ) -> SemanticChoiceCompletion:
        del host_or_query, item
        controller = str(continuation_effect.get("controller") or "")
        source_ref = str(continuation_effect.get("source_ref") or "")
        turn_seq = _optional_int(continuation_effect.get("turn_sequence"))
        combat_idx = _optional_int(continuation_effect.get("combat_index"))
        legal_refs = tuple(str(r) for r in (continuation_effect.get("legal_refs") or ()))

        raw = response.get("enchantment_ref")
        if isinstance(raw, (list, tuple)):
            raw = raw[0] if raw else ""
        chosen_ref = _extract_str({"enchantment_ref": raw}, "enchantment_ref") if raw else ""
        if not chosen_ref:
            raise SemanticChoiceError(
                f"{FLOODTIDE_SERPENT_NAME}: must choose an enchantment to return"
            )
        if legal_refs and chosen_ref not in legal_refs:
            raise SemanticChoiceError(
                f"{FLOODTIDE_SERPENT_NAME}: {chosen_ref!r} is not a legal enchantment choice"
            )
        return SemanticChoiceCompletion(
            intents=(
                FloodtideSerpentAttackCostIntent(
                    controller=controller,
                    source_ref=source_ref,
                    enchantment_ref=chosen_ref,
                    declined=False,
                    turn_sequence=turn_seq,
                    combat_index=combat_idx,
                ),
            ),
            prepend_effects=(),
            repeat_effect=None,
        )


@dataclass(frozen=True)
class AnthousaHeroicChoiceHandler:
    handler_id: str = ANTHOUSA_HANDLER_ID
    operation: str = ANTHOUSA_OP
    capability: str = ANTHOUSA_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 302.6",
        "CR 514.2",
        "CR 603.2",
        "CR 603.3",
        "CR 608.2b",
        "CR 611.2c",
        "CR 613.1d",
        "CR 613.4b",
        "CR 707.10a",
    )
    capability_dependencies: tuple[str, ...] = (ANTHOUSA_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        spell_ref = str(effect.get("spell_ref") or "")
        turn_seq = _optional_int(effect.get("turn_sequence"))
        is_copy = bool(effect.get("is_copy", False))
        targets_changed = bool(effect.get("targets_changed", False))

        if is_copy or targets_changed:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="anthousa_heroic_non_cast_ignored"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    AnthousaHeroicIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_refs=(),
                        spell_ref=spell_ref,
                        turn_sequence=turn_seq,
                        is_copy=is_copy,
                        targets_changed=targets_changed,
                    ),
                ),
            )

        legal_refs = legal_anthousa_land_refs_for(host_or_query, controller)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="anthousa_no_legal_lands"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    AnthousaHeroicIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_refs=(),
                        spell_ref=spell_ref,
                        turn_sequence=turn_seq,
                    ),
                ),
            )

        if "target_refs" in effect and effect.get("target_refs") is not None:
            raw_targets = effect.get("target_refs")
            if not isinstance(raw_targets, (list, tuple)):
                raise SemanticChoiceError(
                    f"{ANTHOUSA_NAME}: target_refs must be a sequence"
                )
            chosen = tuple(dict.fromkeys(str(r) for r in raw_targets if r))
            if len(chosen) > ANTHOUSA_MAX_TARGETS:
                raise SemanticChoiceError(
                    f"{ANTHOUSA_NAME}: choose up to {ANTHOUSA_MAX_TARGETS} lands, "
                    f"got {len(chosen)}"
                )
            for ref in chosen:
                if ref not in legal_refs:
                    raise SemanticChoiceError(
                        f"{ANTHOUSA_NAME}: {ref!r} is not a legal land target "
                        f"controlled by {controller!r}"
                    )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="anthousa_explicit_targets"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    AnthousaHeroicIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_refs=chosen,
                        spell_ref=spell_ref,
                        turn_sequence=turn_seq,
                    ),
                ),
            )

        max_choose = min(ANTHOUSA_MAX_TARGETS, len(legal_refs))
        continuation = {
            "op": ANTHOUSA_OP,
            "controller": controller,
            "source_ref": source_ref,
            "spell_ref": spell_ref,
            "turn_sequence": turn_seq,
            "legal_refs": legal_refs,
            "max_targets": max_choose,
        }
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{ANTHOUSA_NAME}: choose up to {max_choose} target land(s) "
                    "you control to become 2/2 Warrior creatures until end of turn."
                ),
                choice=ObjectChoice(
                    field_name="target_refs",
                    legal_refs=legal_refs,
                    zones=("battlefield",),
                    minimum=0,
                    maximum=max_choose,
                ),
                public_context=FrozenMap(
                    {
                        "source_name": ANTHOUSA_NAME,
                        "source_ref": source_ref,
                        "controller": controller,
                        "spell_ref": spell_ref,
                        "turn_sequence": turn_seq,
                    }
                ),
                simultaneous_actors=(),
            ),
            continuation_effect=FrozenMap(continuation),
            preparation_intents=(),
            auto_continue=None,
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        continuation_effect: Mapping[str, Any],
        response: Mapping[str, Any],
    ) -> SemanticChoiceCompletion:
        del host_or_query, item
        controller = str(continuation_effect.get("controller") or "")
        source_ref = str(continuation_effect.get("source_ref") or "")
        spell_ref = str(continuation_effect.get("spell_ref") or "")
        turn_seq = _optional_int(continuation_effect.get("turn_sequence"))
        legal_refs = tuple(str(r) for r in (continuation_effect.get("legal_refs") or ()))
        max_targets = int(continuation_effect.get("max_targets") or ANTHOUSA_MAX_TARGETS)

        raw = response.get("target_refs")
        if raw is None:
            chosen: tuple[str, ...] = ()
        elif isinstance(raw, (list, tuple)):
            chosen = tuple(dict.fromkeys(str(r) for r in raw if r))
        else:
            raise SemanticChoiceError(
                f"{ANTHOUSA_NAME}: target_refs must be a sequence"
            )

        if len(chosen) > min(ANTHOUSA_MAX_TARGETS, max_targets):
            raise SemanticChoiceError(
                f"{ANTHOUSA_NAME}: cannot choose more than "
                f"{min(ANTHOUSA_MAX_TARGETS, max_targets)} target land(s)"
            )
        for ref in chosen:
            if legal_refs and ref not in legal_refs:
                raise SemanticChoiceError(
                    f"{ANTHOUSA_NAME}: {ref!r} is not a legal target land"
                )
        return SemanticChoiceCompletion(
            intents=(
                AnthousaHeroicIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_refs=chosen,
                    spell_ref=spell_ref,
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
            repeat_effect=None,
        )


ATTACK_BOUNCE_COST_AND_HEROIC_LAND_ANIMATION_CHOICE_HANDLERS: tuple[Any, ...] = (
    FloodtideSerpentAttackCostChoiceHandler(),
    AnthousaHeroicChoiceHandler(),
)
