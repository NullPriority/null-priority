"""Consolidated P2 Stage B choices module: static_control_10_choices.

Bundles: p2_b4_33_choices, p2_b7_14_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.static_control_prismatic_rayami_runtime import (
    LEGAL_COLORS,
    PRISMATIC_STRANDS_FLASHBACK_CAPABILITY,
    PRISMATIC_STRANDS_FLASHBACK_HANDLER_ID,
    PRISMATIC_STRANDS_FLASHBACK_OP,
    PRISMATIC_STRANDS_NAME,
    PRISMATIC_STRANDS_PREVENT_CAPABILITY,
    PRISMATIC_STRANDS_PREVENT_HANDLER_ID,
    PRISMATIC_STRANDS_PREVENT_OP,
    RAYAMI_KEYWORD_CAPABILITY,
    RAYAMI_KEYWORD_HANDLER_ID,
    RAYAMI_KEYWORD_OP,
    RAYAMI_NAME,
    RAYAMI_REPLACE_CAPABILITY,
    RAYAMI_REPLACE_HANDLER_ID,
    RAYAMI_REPLACE_OP,
    PrismaticStrandsFlashbackIntent,
    PrismaticStrandsPreventIntent,
    RayamiDeathReplacementIntent,
    RayamiKeywordShareIntent,
    _current_turn_sequence,
    _normalize_color,
    legal_flashback_white_creatures,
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
from ..semantic_runtime.static_control_15_runtime import (
    PRISMARI_APPRENTICE_CAPABILITY,
    PRISMARI_APPRENTICE_HANDLER_ID,
    PRISMARI_APPRENTICE_NAME,
    PRISMARI_APPRENTICE_OP,
    RESOLUTE_STRIKE_CAPABILITY,
    RESOLUTE_STRIKE_HANDLER_ID,
    RESOLUTE_STRIKE_NAME,
    RESOLUTE_STRIKE_OP,
    PrismariApprenticeMagecraftIntent,
    ResoluteStrikeIntent,
    _card_by_ref,
    _find_card_for_item,
    controlled_equipment_refs,
    is_warrior_creature,
    resolve_spell_mana_value,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


# === p2_b4_33_choices ===
def _extract_color(response: Any) -> str | None:
    if isinstance(response, Mapping):
        raw = response.get("color") or response.get("value") or response.get("choice")
    elif isinstance(response, str):
        raw = response
    else:
        raise SemanticChoiceError(f"Unsupported color response: {type(response).__name__}")
    return _normalize_color(raw)


def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, Mapping):
        for key in (field_name, "selected_ref", "object_ref", "creature_ref", "ref"):
            if key in response and response[key]:
                return str(response[key])
        for key in ("selected_refs", "target_refs", "refs"):
            val = response.get(key)
            if isinstance(val, (list, tuple)) and val:
                return str(val[0])
        return ""
    if isinstance(response, (list, tuple)):
        return str(response[0]) if response else ""
    if isinstance(response, str):
        return response
    if response is None:
        return ""
    raise SemanticChoiceError(f"Unsupported object response: {type(response).__name__}")


# ---------------------------------------------------------------------------
# 1. Prismatic Strands — prevent all damage from chosen color this turn
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class PrismaticStrandsPreventChoiceHandler:
    operation: str = PRISMATIC_STRANDS_PREVENT_OP
    handler_id: str = PRISMATIC_STRANDS_PREVENT_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.prevent_damage_by_chosen_color"
    rule_references: tuple[str, ...] = ("615.1", "615.7", "611.2a")
    capability_dependencies: tuple[str, ...] = (PRISMATIC_STRANDS_PREVENT_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_33_version",
        "_actor",
        "_source_ref",
        "color",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_colors",
    )
    mutation_path: tuple[str, ...] = ("players.stats", "annotations")
    replay_fixture: str = "prismatic_strands_prevent_color"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_153",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_33_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_33_version for Prismatic Strands (prevent)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        preset_color = _normalize_color(effect.get("color"))
        if preset_color is not None:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": PRISMATIC_STRANDS_PREVENT_OP,
                        "p2_b4_33_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "color": preset_color,
                    }
                ),
                preparation_intents=(
                    PrismaticStrandsPreventIntent(
                        actor=actor,
                        source_ref=source_ref,
                        color=preset_color,
                        turn_sequence=turn_seq,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason=f"{PRISMATIC_STRANDS_NAME}: color pre-selected ({preset_color})",
                    prepend_effects=(),
                ),
            )

        choice = ScalarChoice(
            field_name="color",
            legal_values=LEGAL_COLORS,
            value_type="string",
            nonempty=True,
        )
        request = SemanticChoiceRequest(
            prompt=f"Choose a color for {PRISMATIC_STRANDS_NAME}",
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": PRISMATIC_STRANDS_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_colors": LEGAL_COLORS,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": PRISMATIC_STRANDS_PREVENT_OP,
                    "p2_b4_33_version": 1,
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
        if effect.get("p2_b4_33_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_33_version for Prismatic Strands (prevent)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        color = _extract_color(response)
        if color is None:
            raise SemanticChoiceError(
                f"{PRISMATIC_STRANDS_NAME} requires choosing one of {LEGAL_COLORS}"
            )
        return SemanticChoiceCompletion(
            intents=(
                PrismaticStrandsPreventIntent(
                    actor=actor,
                    source_ref=source_ref,
                    color=color,
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Prismatic Strands — flashback (tap an untapped white creature)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class PrismaticStrandsFlashbackChoiceHandler:
    operation: str = PRISMATIC_STRANDS_FLASHBACK_OP
    handler_id: str = PRISMATIC_STRANDS_FLASHBACK_HANDLER_ID
    schema_version: int = 1
    family: str = "keyword.flashback_tap_white_creature"
    rule_references: tuple[str, ...] = ("702.34a", "701.21a")
    capability_dependencies: tuple[str, ...] = (PRISMATIC_STRANDS_FLASHBACK_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_33_version",
        "_actor",
        "_source_ref",
        "creature_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "candidate_refs",
    )
    mutation_path: tuple[str, ...] = ("cards.tapped", "players.stats")
    replay_fixture: str = "prismatic_strands_flashback_tap"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_153",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_33_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_33_version for Prismatic Strands (flashback)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        preset_creature = str(effect.get("creature_ref") or "")

        if preset_creature:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": PRISMATIC_STRANDS_FLASHBACK_OP,
                        "p2_b4_33_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "creature_ref": preset_creature,
                    }
                ),
                preparation_intents=(
                    PrismaticStrandsFlashbackIntent(
                        actor=actor,
                        source_ref=source_ref,
                        creature_ref=preset_creature,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason=f"{PRISMATIC_STRANDS_NAME}: flashback creature pre-selected",
                    prepend_effects=(),
                ),
            )

        candidates = legal_flashback_white_creatures(context, actor)
        candidate_refs = tuple(str(c.ref) for c in candidates)
        if not candidate_refs:
            raise SemanticChoiceError(
                f"{PRISMATIC_STRANDS_NAME}: no untapped white creature available for flashback"
            )

        choice = ObjectChoice(
            field_name="creature_ref",
            legal_refs=candidate_refs,
            zones=("battlefield",),
            minimum=1,
            maximum=1,
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=f"Tap an untapped white creature you control for {PRISMATIC_STRANDS_NAME} flashback",
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": PRISMATIC_STRANDS_NAME,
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
                    "op": PRISMATIC_STRANDS_FLASHBACK_OP,
                    "p2_b4_33_version": 1,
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
        if effect.get("p2_b4_33_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_33_version for Prismatic Strands (flashback)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        selected = _extract_single_ref(response, "creature_ref")
        legal_refs = {str(c.ref) for c in legal_flashback_white_creatures(context, actor)}
        if not selected or selected not in legal_refs:
            raise SemanticChoiceError(
                f"{PRISMATIC_STRANDS_NAME}: selected creature is not an untapped white creature you control"
            )
        return SemanticChoiceCompletion(
            intents=(
                PrismaticStrandsFlashbackIntent(
                    actor=actor,
                    source_ref=source_ref,
                    creature_ref=selected,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 3. Rayami, First of the Fallen — death replacement
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RayamiDeathReplacementChoiceHandler:
    operation: str = RAYAMI_REPLACE_OP
    handler_id: str = RAYAMI_REPLACE_HANDLER_ID
    schema_version: int = 1
    family: str = "replacement.nontoken_death_exile_blood_counter"
    rule_references: tuple[str, ...] = ("614.1a", "614.6", "700.4")
    capability_dependencies: tuple[str, ...] = (RAYAMI_REPLACE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_33_version",
        "_actor",
        "_source_ref",
        "dying_card_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "dying_card_ref",
    )
    mutation_path: tuple[str, ...] = ("cards.zone", "cards.counters")
    replay_fixture: str = "rayami_death_replacement_blood"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_153",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_33_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_33_version for Rayami (death replacement)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        dying_card_ref = str(effect.get("dying_card_ref") or "")
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": RAYAMI_REPLACE_OP,
                    "p2_b4_33_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "dying_card_ref": dying_card_ref,
                }
            ),
            preparation_intents=(
                RayamiDeathReplacementIntent(
                    actor=actor,
                    source_ref=source_ref,
                    dying_card_ref=dying_card_ref,
                ),
            ),
            auto_continue=AutoContinue(
                reason=f"{RAYAMI_NAME}: replace nontoken creature death with exile + blood counter",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_33_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_33_version for Rayami (death replacement)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        dying_card_ref = str(effect.get("dying_card_ref") or "")
        return SemanticChoiceCompletion(
            intents=(
                RayamiDeathReplacementIntent(
                    actor=actor,
                    source_ref=source_ref,
                    dying_card_ref=dying_card_ref,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 4. Rayami, First of the Fallen — static keyword share
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RayamiKeywordShareChoiceHandler:
    operation: str = RAYAMI_KEYWORD_OP
    handler_id: str = RAYAMI_KEYWORD_HANDLER_ID
    schema_version: int = 1
    family: str = "static.exiled_blood_counter_keywords"
    rule_references: tuple[str, ...] = ("604.2", "613.1f")
    capability_dependencies: tuple[str, ...] = (RAYAMI_KEYWORD_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_33_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
    )
    mutation_path: tuple[str, ...] = ("players.stats",)
    replay_fixture: str = "rayami_keyword_share_blood"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_153",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_33_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_33_version for Rayami (keyword share)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": RAYAMI_KEYWORD_OP,
                    "p2_b4_33_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                }
            ),
            preparation_intents=(
                RayamiKeywordShareIntent(
                    actor=actor,
                    source_ref=source_ref,
                ),
            ),
            auto_continue=AutoContinue(
                reason=f"{RAYAMI_NAME}: evaluate keywords from exiled cards with blood counters",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_33_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_33_version for Rayami (keyword share)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        return SemanticChoiceCompletion(
            intents=(
                RayamiKeywordShareIntent(
                    actor=actor,
                    source_ref=source_ref,
                ),
            ),
            prepend_effects=(),
        )


P2_B4_33_CHOICE_HANDLERS = (
    PrismaticStrandsPreventChoiceHandler(),
    PrismaticStrandsFlashbackChoiceHandler(),
    RayamiDeathReplacementChoiceHandler(),
    RayamiKeywordShareChoiceHandler(),
)


# === p2_b7_14_choices ===
def _extract_optional_ref(response: Any, field_name: str) -> str | None:
    if response is None or response == "" or response == [] or response == ():
        return None
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)):
        if len(response) == 0:
            return None
        if len(response) == 1 and isinstance(response[0], str):
            return response[0]
        if len(response) == 1 and response[0] is None:
            return None
        raise SemanticChoiceError(
            f"Expected 0 or 1 object ref for '{field_name}', got {response!r}"
        )
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        if not response:
            return None
    raise SemanticChoiceError(
        f"Expected optional object ref for '{field_name}', got {response!r}"
    )


def _extract_target_ref(effect: Mapping[str, Any], item: Any) -> str:
    direct = effect.get("target_ref")
    if isinstance(direct, str) and direct:
        return direct
    targets = effect.get("targets")
    if isinstance(targets, (list, tuple)) and targets and isinstance(targets[0], str):
        return targets[0]
    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        ctx_direct = item_ctx.get("target_ref")
        if isinstance(ctx_direct, str) and ctx_direct:
            return ctx_direct
        ctx_targets = item_ctx.get("targets")
        if (
            isinstance(ctx_targets, (list, tuple))
            and ctx_targets
            and isinstance(ctx_targets[0], str)
        ):
            return ctx_targets[0]
    return ""


@dataclass(frozen=True)
class PrismariApprenticeChoiceHandler:
    handler_id: str = PRISMARI_APPRENTICE_HANDLER_ID
    operation: str = PRISMARI_APPRENTICE_OP
    capability: str = PRISMARI_APPRENTICE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 122.1a",
        "CR 202.3",
        "CR 509.1b",
        "CR 603.2",
        "CR 707.10",
    )
    capability_dependencies: tuple[str, ...] = (PRISMARI_APPRENTICE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_card = _find_card_for_item(host_or_query, source_ref, item)
        if source_card is not None and getattr(source_card, "ref", None):
            source_ref = str(source_card.ref)

        spell_ref = str(effect.get("spell_ref") or "")
        is_copy = bool(effect.get("is_copy", False))
        spell_mv = resolve_spell_mana_value(host_or_query, effect, spell_ref=spell_ref)

        intent = PrismariApprenticeMagecraftIntent(
            controller=controller,
            source_ref=source_ref,
            spell_ref=spell_ref,
            spell_mana_value=spell_mv,
            is_copy=is_copy,
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(
                reason=(
                    "prismari_apprentice_unblockable_and_counter"
                    if spell_mv >= 5
                    else "prismari_apprentice_unblockable_only"
                )
            ),
            continuation_effect=FrozenMap({}),
            preparation_intents=(intent,),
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
            f"{PRISMARI_APPRENTICE_NAME} has no interactive choice to complete"
        )


@dataclass(frozen=True)
class ResoluteStrikeChoiceHandler:
    handler_id: str = RESOLUTE_STRIKE_HANDLER_ID
    operation: str = RESOLUTE_STRIKE_OP
    capability: str = RESOLUTE_STRIKE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 301.5",
        "CR 608.2",
        "CR 613.4c",
        "CR 701.3a",
    )
    capability_dependencies: tuple[str, ...] = (RESOLUTE_STRIKE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = _extract_target_ref(effect, item)
        target_card = _card_by_ref(host_or_query, target_ref) if target_ref else None

        if target_card is None or getattr(target_card, "zone", None) != "battlefield":
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="target_not_on_battlefield"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    ResoluteStrikeIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        equipment_ref=None,
                    ),
                ),
            )

        if not is_warrior_creature(host_or_query, target_card):
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="target_not_warrior"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    ResoluteStrikeIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        equipment_ref=None,
                    ),
                ),
            )

        equipment_refs = controlled_equipment_refs(host_or_query, controller)
        if not equipment_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_equipment_controlled"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    ResoluteStrikeIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        equipment_ref=None,
                    ),
                ),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["target_ref"] = target_ref

        request = SemanticChoiceRequest(
            prompt=(
                f"{RESOLUTE_STRIKE_NAME}: Target Warrior gets +2/+2 until end of turn. "
                "You may choose an Equipment you control to attach to it."
            ),
            choice=ObjectChoice(
                field_name="equipment_ref",
                zones=("battlefield",),
                legal_refs=equipment_refs,
                minimum=0,
                maximum=min(1, len(equipment_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": RESOLUTE_STRIKE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": target_ref,
                    "equipment_count": len(equipment_refs),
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
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = _extract_target_ref(effect, item)
        equipment_ref = _extract_optional_ref(response, "equipment_ref")
        if equipment_ref is not None and equipment_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal Equipment choice for {RESOLUTE_STRIKE_NAME}: {equipment_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                ResoluteStrikeIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    equipment_ref=equipment_ref,
                ),
            ),
        )


P2_B7_14_CHOICE_HANDLERS = (
    PrismariApprenticeChoiceHandler(),
    ResoluteStrikeChoiceHandler(),
)
