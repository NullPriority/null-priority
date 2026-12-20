"""Semantic choice handlers for Essence Backlash (choose target creature spell
on the stack, counter if able, deal damage equal to its power to its controller)
and Tablet of the Guilds (as it enters choose two different colors; whenever you
cast a spell, gain 1 life for each of the chosen colors it is).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.creature_counter_power_burn_and_color_pair_lifegain import (
    ESSENCE_BACKLASH_CAPABILITY,
    ESSENCE_BACKLASH_HANDLER_ID,
    ESSENCE_BACKLASH_NAME,
    ESSENCE_BACKLASH_OP,
    LEGAL_MTG_COLORS,
    TABLET_OF_THE_GUILDS_CAPABILITY,
    TABLET_OF_THE_GUILDS_CAST_HANDLER_ID,
    TABLET_OF_THE_GUILDS_CAST_OP,
    TABLET_OF_THE_GUILDS_CHOOSE_HANDLER_ID,
    TABLET_OF_THE_GUILDS_CHOOSE_OP,
    TABLET_OF_THE_GUILDS_NAME,
    EssenceBacklashIntent,
    TabletOfTheGuildsCastLifegainIntent,
    TabletOfTheGuildsChooseColorsIntent,
    evaluate_tablet_lifegain,
    find_stack_item_by_ref,
    get_tablet_chosen_colors,
    is_creature_spell,
    is_spell_uncounterable,
    legal_creature_spell_targets,
    normalize_mtg_color,
    resolve_creature_spell_power,
    resolve_spell_colors,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from .semantic_choice_helpers_01 import (
    shared_extract_str_01e289f5 as _extract_str,
)


def _extract_color_pair(response: Any) -> tuple[str, ...]:
    """Extract and validate two distinct MTG colors from a choice response."""
    raw: Any = None
    if isinstance(response, Mapping):
        for key in ("chosen_colors", "colors", "values", "value", "choice"):
            if key in response and response[key] is not None:
                raw = response[key]
                break
        if raw is None and "first_color" in response and "second_color" in response:
            raw = (response["first_color"], response["second_color"])
    else:
        for attr in ("chosen_colors", "colors", "values", "value", "choice"):
            if hasattr(response, attr):
                val = getattr(response, attr)
                if val is not None:
                    raw = val
                    break
    if raw is None or isinstance(raw, (str, bytes)) or not isinstance(raw, Sequence):
        raise SemanticChoiceError(
            f"{TABLET_OF_THE_GUILDS_NAME}: must choose two different colors (colorless is not a color)"
        )
    items = list(raw)
    if len(items) != 2:
        raise SemanticChoiceError(
            f"{TABLET_OF_THE_GUILDS_NAME}: must choose exactly 2 different colors, got {len(items)}"
        )
    codes: list[str] = []
    for item in items:
        code = normalize_mtg_color(item)
        if code is None:
            raise SemanticChoiceError(
                f"{TABLET_OF_THE_GUILDS_NAME}: invalid color {item!r}; colorless is not a color"
            )
        codes.append(code)
    if codes[0] == codes[1]:
        raise SemanticChoiceError(
            f"{TABLET_OF_THE_GUILDS_NAME}: must choose two different colors, got duplicate {codes[0]!r}"
        )
    return (codes[0], codes[1])


# ---------------------------------------------------------------------------
# Essence Backlash
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class EssenceBacklashChoiceHandler:
    handler_id: str = ESSENCE_BACKLASH_HANDLER_ID
    operation: str = ESSENCE_BACKLASH_OP
    capability: str = ESSENCE_BACKLASH_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 120.3a",
        "CR 208.2a",
        "CR 608.2b",
        "CR 701.6a",
    )
    capability_dependencies: tuple[str, ...] = (ESSENCE_BACKLASH_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_spell_ref = str(
            effect.get("target_spell_ref") or effect.get("target_ref") or ""
        )
        prevented_damage = int(effect.get("prevented_damage") or 0)
        had_target = bool(effect.get("had_target", True))
        target_illegal = bool(effect.get("target_illegal", False))

        if not target_spell_ref:
            targets = legal_creature_spell_targets(host_or_query, exclude_ref=source_ref)
            if not targets:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="essence_backlash_no_legal_target"),
                    continuation_effect=FrozenMap({}),
                    preparation_intents=(
                        EssenceBacklashIntent(
                            controller=controller,
                            source_ref=source_ref,
                            target_spell_ref="",
                            had_target=False,
                            target_illegal=True,
                        ),
                    ),
                )
            continuation = {
                "op": ESSENCE_BACKLASH_OP,
                "controller": controller,
                "source_ref": source_ref,
                "legal_targets": targets,
                "prevented_damage": prevented_damage,
                "cda_power": effect.get("cda_power"),
            }
            request = SemanticChoiceRequest(
                prompt=f"{ESSENCE_BACKLASH_NAME}: Choose target creature spell to counter.",
                choice=ScalarChoice(
                    field_name="target_spell_ref",
                    legal_values=targets,
                    nonempty=True,
                ),
                public_context=FrozenMap(
                    {
                        "controller": controller,
                        "source_ref": source_ref,
                        "phase": "choose_target_creature_spell",
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                auto_continue=None,
                continuation_effect=FrozenMap(continuation),
                preparation_intents=(),
            )

        target_item = find_stack_item_by_ref(host_or_query, target_spell_ref)
        if target_illegal or target_item is None or not is_creature_spell(host_or_query, target_item):
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="essence_backlash_target_illegal"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    EssenceBacklashIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_spell_ref=target_spell_ref,
                        prevented_damage=prevented_damage,
                        had_target=had_target,
                        target_illegal=True,
                    ),
                ),
            )

        target_controller = str(getattr(target_item, "controller", "") or "")
        uncounterable = is_spell_uncounterable(host_or_query, target_item)
        spell_power = resolve_creature_spell_power(host_or_query, target_item, effect)
        damage_dealt = max(0, max(0, spell_power) - max(0, prevented_damage))
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(
                reason=(
                    "essence_backlash_uncounterable_damage_only"
                    if uncounterable
                    else "essence_backlash_counter_and_damage"
                )
            ),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                EssenceBacklashIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_spell_ref=target_spell_ref,
                    target_controller=target_controller,
                    spell_power=spell_power,
                    damage_dealt=damage_dealt,
                    prevented_damage=max(0, prevented_damage),
                    countered=not uncounterable,
                    uncounterable=uncounterable,
                    had_target=had_target,
                    target_illegal=False,
                ),
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(continuation_effect.get("controller") or "")
        source_ref = str(continuation_effect.get("source_ref") or "")
        prevented_damage = int(continuation_effect.get("prevented_damage") or 0)
        legal_targets = tuple(
            str(t) for t in (continuation_effect.get("legal_targets") or ()) if str(t)
        )
        chosen = _extract_str(response, "target_spell_ref", "target_ref", "value", "choice")
        if chosen not in legal_targets:
            raise SemanticChoiceError(
                f"{ESSENCE_BACKLASH_NAME}: illegal target creature spell {chosen!r}"
            )
        target_item = find_stack_item_by_ref(host_or_query, chosen)
        if target_item is None or not is_creature_spell(host_or_query, target_item):
            return SemanticChoiceCompletion(
                intents=(
                    EssenceBacklashIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_spell_ref=chosen,
                        prevented_damage=max(0, prevented_damage),
                        had_target=True,
                        target_illegal=True,
                    ),
                ),
            )
        target_controller = str(getattr(target_item, "controller", "") or "")
        uncounterable = is_spell_uncounterable(host_or_query, target_item)
        spell_power = resolve_creature_spell_power(
            host_or_query, target_item, continuation_effect
        )
        damage_dealt = max(0, max(0, spell_power) - max(0, prevented_damage))
        return SemanticChoiceCompletion(
            intents=(
                EssenceBacklashIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_spell_ref=chosen,
                    target_controller=target_controller,
                    spell_power=spell_power,
                    damage_dealt=damage_dealt,
                    prevented_damage=max(0, prevented_damage),
                    countered=not uncounterable,
                    uncounterable=uncounterable,
                    had_target=True,
                    target_illegal=False,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# Tablet of the Guilds — ETB choose two distinct colors
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TabletOfTheGuildsChooseColorsHandler:
    handler_id: str = TABLET_OF_THE_GUILDS_CHOOSE_HANDLER_ID
    operation: str = TABLET_OF_THE_GUILDS_CHOOSE_OP
    capability: str = TABLET_OF_THE_GUILDS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 105.1",
        "CR 105.2",
        "CR 105.4",
        "CR 614.12",
    )
    capability_dependencies: tuple[str, ...] = (TABLET_OF_THE_GUILDS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")

        if "chosen_colors" in effect:
            chosen = _extract_color_pair({"chosen_colors": effect.get("chosen_colors")})
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="tablet_colors_already_chosen"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    TabletOfTheGuildsChooseColorsIntent(
                        controller=controller,
                        source_ref=source_ref,
                        chosen_colors=chosen,
                    ),
                ),
            )

        if "first_color" in effect and effect.get("first_color") is not None:
            first_code = normalize_mtg_color(effect.get("first_color"))
            if first_code is None:
                raise SemanticChoiceError(
                    f"{TABLET_OF_THE_GUILDS_NAME}: invalid first color "
                    f"{effect.get('first_color')!r}; colorless is not a color"
                )
            remaining = tuple(c for c in LEGAL_MTG_COLORS if c != first_code)
            continuation = {
                "op": TABLET_OF_THE_GUILDS_CHOOSE_OP,
                "phase": "choose_second_color",
                "controller": controller,
                "source_ref": source_ref,
                "first_color": first_code,
                "legal_colors": remaining,
            }
            request = SemanticChoiceRequest(
                prompt=(
                    f"{TABLET_OF_THE_GUILDS_NAME}: Choose a second color different "
                    f"from {first_code}."
                ),
                choice=ScalarChoice(
                    field_name="second_color",
                    legal_values=remaining,
                    nonempty=True,
                ),
                public_context=FrozenMap(
                    {
                        "controller": controller,
                        "source_ref": source_ref,
                        "first_color": first_code,
                        "phase": "choose_second_color",
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                auto_continue=None,
                continuation_effect=FrozenMap(continuation),
                preparation_intents=(),
            )

        continuation = {
            "op": TABLET_OF_THE_GUILDS_CHOOSE_OP,
            "phase": "choose_first_color",
            "controller": controller,
            "source_ref": source_ref,
            "legal_colors": LEGAL_MTG_COLORS,
        }
        request = SemanticChoiceRequest(
            prompt=f"{TABLET_OF_THE_GUILDS_NAME}: Choose the first of two different colors.",
            choice=ScalarChoice(
                field_name="first_color",
                legal_values=LEGAL_MTG_COLORS,
                nonempty=True,
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "source_ref": source_ref,
                    "phase": "choose_first_color",
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(continuation),
            preparation_intents=(),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(continuation_effect.get("controller") or "")
        source_ref = str(continuation_effect.get("source_ref") or "")
        phase = str(continuation_effect.get("phase") or "choose_first_color")

        if phase == "choose_first_color":
            # Allow direct two-color submission or single first_color step.
            if isinstance(response, Mapping) and "chosen_colors" in response:
                chosen = _extract_color_pair(response)
                return SemanticChoiceCompletion(
                    intents=(
                        TabletOfTheGuildsChooseColorsIntent(
                            controller=controller,
                            source_ref=source_ref,
                            chosen_colors=chosen,
                        ),
                    ),
                )
            raw_first = _extract_str(response, "first_color", "color", "value", "choice")
            first_code = normalize_mtg_color(raw_first)
            if first_code is None:
                raise SemanticChoiceError(
                    f"{TABLET_OF_THE_GUILDS_NAME}: invalid color {raw_first!r}; "
                    "colorless is not a color"
                )
            return SemanticChoiceCompletion(
                prepend_effects=(
                    FrozenMap(
                        {
                            "op": TABLET_OF_THE_GUILDS_CHOOSE_OP,
                            "controller": controller,
                            "source_ref": source_ref,
                            "first_color": first_code,
                        }
                    ),
                ),
            )

        first_code = str(continuation_effect.get("first_color") or "")
        raw_second = _extract_str(response, "second_color", "color", "value", "choice")
        second_code = normalize_mtg_color(raw_second)
        if second_code is None:
            raise SemanticChoiceError(
                f"{TABLET_OF_THE_GUILDS_NAME}: invalid color {raw_second!r}; "
                "colorless is not a color"
            )
        if second_code == first_code:
            raise SemanticChoiceError(
                f"{TABLET_OF_THE_GUILDS_NAME}: must choose two different colors, "
                f"got duplicate {second_code!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                TabletOfTheGuildsChooseColorsIntent(
                    controller=controller,
                    source_ref=source_ref,
                    chosen_colors=(first_code, second_code),
                ),
            ),
        )


# ---------------------------------------------------------------------------
# Tablet of the Guilds — cast spell lifegain trigger
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TabletOfTheGuildsCastLifegainHandler:
    handler_id: str = TABLET_OF_THE_GUILDS_CAST_HANDLER_ID
    operation: str = TABLET_OF_THE_GUILDS_CAST_OP
    capability: str = TABLET_OF_THE_GUILDS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 105.2",
        "CR 119.3",
        "CR 601.2",
        "CR 603.2",
    )
    capability_dependencies: tuple[str, ...] = (TABLET_OF_THE_GUILDS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        caster = str(effect.get("caster") or controller)
        spell_ref = str(effect.get("spell_ref") or "")

        if "chosen_colors" in effect and effect.get("chosen_colors"):
            chosen = _extract_color_pair({"chosen_colors": effect.get("chosen_colors")})
        else:
            chosen = get_tablet_chosen_colors(host_or_query, controller, source_ref)

        spell_colors = resolve_spell_colors(host_or_query, item, effect)

        if caster != controller or not chosen:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="tablet_trigger_not_applicable"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    TabletOfTheGuildsCastLifegainIntent(
                        controller=controller,
                        source_ref=source_ref,
                        caster=caster,
                        spell_ref=spell_ref,
                        chosen_colors=chosen,
                        spell_colors=spell_colors,
                        matching_colors=(),
                        life_gained=0,
                        triggered=False,
                    ),
                ),
            )

        matching, life_gained = evaluate_tablet_lifegain(chosen, spell_colors)
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(
                reason="tablet_life_gain" if life_gained > 0 else "tablet_no_color_match"
            ),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                TabletOfTheGuildsCastLifegainIntent(
                    controller=controller,
                    source_ref=source_ref,
                    caster=caster,
                    spell_ref=spell_ref,
                    chosen_colors=chosen,
                    spell_colors=spell_colors,
                    matching_colors=matching,
                    life_gained=life_gained,
                    triggered=life_gained > 0,
                ),
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError(
            f"{TABLET_OF_THE_GUILDS_NAME}: cast lifegain trigger does not require a choice"
        )


CREATURE_COUNTER_POWER_BURN_AND_COLOR_PAIR_LIFEGAIN_CHOICE_HANDLERS: tuple[
    Any, ...
] = (
    EssenceBacklashChoiceHandler(),
    TabletOfTheGuildsChooseColorsHandler(),
    TabletOfTheGuildsCastLifegainHandler(),
)


def register_creature_counter_power_burn_and_color_pair_lifegain_choices(
    registry: Any,
) -> None:
    """Register Essence Backlash and Tablet of the Guilds choice handlers."""
    for handler in CREATURE_COUNTER_POWER_BURN_AND_COLOR_PAIR_LIFEGAIN_CHOICE_HANDLERS:
        registry.register(handler)


__all__ = (
    "EssenceBacklashChoiceHandler",
    "TabletOfTheGuildsCastLifegainHandler",
    "TabletOfTheGuildsChooseColorsHandler",
    "CREATURE_COUNTER_POWER_BURN_AND_COLOR_PAIR_LIFEGAIN_CHOICE_HANDLERS",
    "register_creature_counter_power_burn_and_color_pair_lifegain_choices",
)
