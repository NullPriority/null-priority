from __future__ import annotations

from . import regex_working_set as re
from typing import Any, Mapping

from ..ability_fragments import (
    CombatKeywordTriggerKind,
    CombatKeywordTriggerSpec,
    SpellCastKeywordTriggerKind,
    SpellCastKeywordTriggerSpec,
    TOXIC_ABILITY_FRAGMENT_KIND,
    ToxicSpec,
    ability_fragment_to_dict,
    parse_protection_line,
)
from ..aura.grammar import parse_enchant_lines
from ..cast_timing import CastTimingPermission, PRINTED_FLASH_MECHANIC
from ..renown import RENOWN_MECHANIC_ID, RenownSpec
from ..trigger_participation import WARD_EXPERIENCE_HANDLER_ID, WARD_MANA_AND_LIFE_VERSION
from .ability_keyword_fragment_model import AbilityKeywordFragmentLowering
from .keyword_templates import printed_keyword_parts
from .ward_cost_templates import fixed_ward_spec


def attacking_creature_count_bushido_handler(text, *, source_name):
    from ..rules.source_references import SourceReferenceSpec

    source = SourceReferenceSpec(source_name).regex_pattern
    if re.fullmatch(
        rf"(?:{source}|this creature) has bushido X, where X is the number of attacking creatures\.?",
        text.strip(), re.I,
    ) is None:
        return None
    fragment = CombatKeywordTriggerSpec(CombatKeywordTriggerKind.BUSHIDO_ATTACKING_CREATURE_COUNT, 1)
    return (
        "attacking-creature-count-bushido-v1",
        {"handler_id": "ability.trigger.bushido.v1", "schema_version": 1, "event": "continuous",
         "fragment": ability_fragment_to_dict(fragment)},
        ("combat.trigger.bushido",),
    )


def _lower_fixed_public_ward(
    material_line: str,
    mechanics: tuple[str, ...],
    *,
    source_name: str | None = None,
) -> AbilityKeywordFragmentLowering | None:
    if "ward" not in mechanics:
        return None
    ward_parts = tuple(
        part
        for part in _keyword_parts(material_line)
        if part.casefold().startswith("ward")
    )
    specs = tuple(fixed_ward_spec(part, source_name=source_name) for part in ward_parts)
    if (
        len(ward_parts) != mechanics.count("ward")
        or not ward_parts
        or any(spec is None for spec in specs)
    ):
        return AbilityKeywordFragmentLowering(
            residual_kind="unsupported_ward_cost",
            residual_reason=(
                "Ward cost is outside the closed fixed public grammar"
            ),
            residual_blockers=("fixed public Ward cost",),
        )
    return AbilityKeywordFragmentLowering(
        handlers=tuple(
            {
                "handler_id": (
                    'ability.trigger.ward.fixed-waterbend.v1'
                    if spec.waterbend_cost is not None
                    else WARD_EXPERIENCE_HANDLER_ID
                    if spec.experience_cost
                    else "ability.trigger.ward.fixed-mana-and-life.v1"
                    if spec.schema_version == WARD_MANA_AND_LIFE_VERSION
                    else "ability.trigger.ward.fixed-blight.v1"
                    if spec.blight_amount is not None
                    else "ability.trigger.ward.fixed-sacrifice.v1"
                    if spec.sacrifice_scope is not None
                    else "ability.trigger.ward.v1"
                    if spec.generic_cost is not None
                    else "ability.trigger.ward.fixed-nonmana.v1"
                ),
                "schema_version": 1,
                "event": "continuous",
                "fragment": ability_fragment_to_dict(spec),
            }
            for spec in specs
            if spec is not None
        )
    )


def _lower_toxic_fragment(
    material_line: str,
) -> AbilityKeywordFragmentLowering:
    matches = tuple(
        match
        for part in _keyword_parts(material_line)
        if (
            match := re.fullmatch(
                r"Toxic (?P<value>[1-9]\d*)",
                part,
                re.IGNORECASE,
            )
        )
        is not None
    )
    if len(matches) != 1:
        return AbilityKeywordFragmentLowering(
            residual_kind="unsupported_toxic_value",
            residual_reason="Toxic requires one printed positive integer value",
            residual_blockers=("positive integer Toxic value",),
        )
    return AbilityKeywordFragmentLowering(
        handlers=(
            {
                "handler_id": "ability.static.toxic.v1",
                "schema_version": 1,
                "event": "continuous",
                "fragment": ability_fragment_to_dict(
                    ToxicSpec(value=int(matches[0].group("value")))
                ),
            },
        )
    )


def _lower_cascade_fragment(
    material_line: str,
    mechanics: tuple[str, ...],
) -> AbilityKeywordFragmentLowering | None:
    if mechanics != ("cascade",):
        return None
    if material_line.strip().rstrip(".").casefold() != "cascade":
        return AbilityKeywordFragmentLowering(
            residual_kind="unsupported_cascade_variant",
            residual_reason=(
                "Cascade wording is outside the closed printed keyword grammar"
            ),
            residual_blockers=("ordinary printed Cascade",),
        )
    return AbilityKeywordFragmentLowering(
        handlers=(
            {
                "handler_id": "ability.trigger.cascade.v1",
                "schema_version": 1,
                "event": "spell.cast",
                "fragment": ability_fragment_to_dict(
                    SpellCastKeywordTriggerSpec(
                        kind=SpellCastKeywordTriggerKind.CASCADE,
                    )
                ),
            },
        )
    )


def _lower_storm_fragment(
    material_line: str,
    mechanics: tuple[str, ...],
) -> AbilityKeywordFragmentLowering | None:
    if mechanics != ("storm",):
        return None
    if material_line.strip().rstrip(".").casefold() != "storm":
        return AbilityKeywordFragmentLowering(
            residual_kind="unsupported_storm_variant",
            residual_reason=(
                "Storm wording is outside the closed printed keyword grammar"
            ),
            residual_blockers=("ordinary printed Storm",),
        )
    return AbilityKeywordFragmentLowering(
        handlers=(
            {
                "handler_id": "ability.trigger.storm.v1",
                "schema_version": 1,
                "event": "spell.cast",
                "fragment": ability_fragment_to_dict(
                    SpellCastKeywordTriggerSpec(
                        kind=SpellCastKeywordTriggerKind.STORM,
                    )
                ),
            },
        )
    )


def _lower_enchant_fragment(
    material_line: str, mechanics: tuple[str, ...] = ("enchant",),
) -> AbilityKeywordFragmentLowering:
    enchant_spec = parse_enchant_lines(material_line.splitlines(), mechanics)
    if enchant_spec is None:
        return AbilityKeywordFragmentLowering(
            residual_kind="unsupported_enchant_restriction",
            residual_reason=(
                "Enchant restriction is outside the closed typed grammar"
            ),
            residual_blockers=("typed Enchant restriction",),
        )
    return AbilityKeywordFragmentLowering(
        handlers=(
            {
                "handler_id": (
                    "ability.static.enchant.typed.v2"
                    if enchant_spec.schema_version in {2, 3, 4}
                    else "ability.static.enchant.v1"
                ),
                "schema_version": 1,
                "event": "continuous",
                "fragment": ability_fragment_to_dict(enchant_spec),
            },
        )
    )


def lower_ability_keyword_fragments(
    material_line: str,
    mechanics: tuple[str, ...],
    *,
    source_name: str | None = None,
) -> AbilityKeywordFragmentLowering:
    """Lower closed keyword grammar to typed executable fragments."""

    if mechanics == (PRINTED_FLASH_MECHANIC,):
        return AbilityKeywordFragmentLowering(
            handlers=(
                {
                    "handler_id": "ability.static.flash.v1",
                    "schema_version": 1,
                    "event": "cast.permission",
                    "permission": CastTimingPermission().to_dict(),
                },
            )
        )

    if mechanics and all(mechanic == "enchant" for mechanic in mechanics):
        return _lower_enchant_fragment(material_line, mechanics)
    if mechanics == (TOXIC_ABILITY_FRAGMENT_KIND,):
        return _lower_toxic_fragment(material_line)
    cascade = _lower_cascade_fragment(material_line, mechanics)
    if cascade is not None:
        return cascade
    storm = _lower_storm_fragment(material_line, mechanics)
    if storm is not None:
        return storm
    if mechanics == ("prowess",):
        matching_parts = tuple(
            part
            for part in _keyword_parts(material_line)
            if part.casefold() == "prowess"
        )
        if len(matching_parts) != 1:
            return AbilityKeywordFragmentLowering(
                residual_kind="unsupported_prowess_variant",
                residual_reason=(
                    "Prowess wording is outside the closed printed keyword grammar"
                ),
                residual_blockers=("ordinary printed Prowess",),
            )
        return AbilityKeywordFragmentLowering(
            handlers=(
                {
                    "handler_id": "ability.trigger.prowess.v1",
                    "schema_version": 1,
                    "event": "spell.cast",
                    "fragment": ability_fragment_to_dict(
                        SpellCastKeywordTriggerSpec(
                            kind=SpellCastKeywordTriggerKind.PROWESS,
                        )
                    ),
                },
            )
        )
    ward = _lower_fixed_public_ward(material_line, mechanics, source_name=source_name)
    if ward is not None and ward.residual_kind is not None:
        return ward
    if mechanics == (RENOWN_MECHANIC_ID,):
        matches = tuple(
            match
            for part in _keyword_parts(material_line)
            if (
                match := re.fullmatch(
                    r"Renown (?P<amount>[1-9]\d*)",
                    part,
                    re.IGNORECASE,
                )
            )
            is not None
        )
        if len(matches) != 1:
            return AbilityKeywordFragmentLowering(
                residual_kind="unsupported_renown_value",
                residual_reason=(
                    "Renown requires one printed positive integer value"
                ),
                residual_blockers=("positive integer Renown value",),
            )
        return AbilityKeywordFragmentLowering(
            handlers=(
                RenownSpec(
                    amount=int(matches[0].group("amount"))
                ).handler_descriptor(),
            )
        )
    combat = _lower_combat_keyword_fragments(material_line, mechanics)
    if combat.residual_kind is not None:
        return combat
    handlers = list(ward.handlers if ward is not None else ())
    handlers.extend(combat.handlers)
    from .rampage_fragments import rampage_fragment_lowering
    rampage = rampage_fragment_lowering(material_line, mechanics)
    if rampage.residual_kind is not None:return rampage
    handlers.extend(rampage.handlers)

    if "protection" in mechanics:
        protection_parts = tuple(
            part
            for part in _keyword_parts(material_line)
            if part.strip().casefold().startswith("protection from ")
        )
        parsed = tuple(
            parse_protection_line(part) for part in protection_parts
        )
        if (
            len(protection_parts) != mechanics.count("protection")
            or any(not specs for specs in parsed)
        ):
            return AbilityKeywordFragmentLowering(
                handlers=tuple(handlers),
                residual_kind="unsupported_protection_quality",
                residual_reason=(
                    "protection quality is outside the closed typed DEBT "
                    "grammar"
                ),
                residual_blockers=("typed protection quality",),
            )
        specs = tuple(
            spec
            for values in parsed
            for spec in (values or ())
        )
        handlers.extend(
            tuple(
                {
                    "handler_id": "ability.static.protection.v1",
                    "schema_version": 1,
                    "event": "continuous",
                    "fragment": ability_fragment_to_dict(spec),
                }
                for spec in specs
            )
        )
    return AbilityKeywordFragmentLowering(handlers=tuple(handlers))


def _keyword_parts(material_line: str) -> tuple[str, ...]:
    return printed_keyword_parts(material_line)


def _lower_combat_keyword_fragments(
    material_line: str,
    mechanics: tuple[str, ...],
) -> AbilityKeywordFragmentLowering:
    handlers: list[Mapping[str, Any]] = []
    parts = _keyword_parts(material_line)
    flanking_parts = tuple(
        part for part in parts if part.casefold() == "flanking"
    )
    handlers.extend(
        {
            "handler_id": "ability.trigger.flanking.v1",
            "schema_version": 1,
            "event": "continuous",
            "fragment": ability_fragment_to_dict(
                CombatKeywordTriggerSpec(
                    kind=CombatKeywordTriggerKind.FLANKING,
                    amount=1,
                )
            ),
        }
        for _part in flanking_parts
    )

    bushido_matches = tuple(
        match
        for part in parts
        if (
            match := re.fullmatch(
                r"Bushido (?P<amount>[1-9]\d*)",
                part,
                re.IGNORECASE,
            )
        )
        is not None
    )
    handlers.extend(
        {
            "handler_id": "ability.trigger.bushido.v1",
            "schema_version": 1,
            "event": "continuous",
            "fragment": ability_fragment_to_dict(
                CombatKeywordTriggerSpec(
                    kind=CombatKeywordTriggerKind.BUSHIDO,
                    amount=int(match.group("amount")),
                )
            ),
        }
        for match in bushido_matches
    )
    ordinary_attack_keywords = (
        (
            "exalted",
            CombatKeywordTriggerKind.EXALTED,
            "ability.trigger.exalted.v1",
        ),
        (
            "battle cry",
            CombatKeywordTriggerKind.BATTLE_CRY,
            "ability.trigger.battle_cry.v1",
        ),
        (
            "melee",
            CombatKeywordTriggerKind.MELEE,
            "ability.trigger.melee.v1",
        ),
        (
            "mentor",
            CombatKeywordTriggerKind.MENTOR,
            "ability.trigger.mentor.v1",
        ),
        (
            "dethrone",
            CombatKeywordTriggerKind.DETHRONE,
            "ability.trigger.dethrone.v1",
        ),
        (
            "training",
            CombatKeywordTriggerKind.TRAINING,
            "ability.trigger.training.v1",
        ),
        (
            "decayed",
            CombatKeywordTriggerKind.DECAYED,
            "ability.trigger.decayed.v1",
        ),
    )
    for mechanic, kind, handler_id in ordinary_attack_keywords:
        keyword = mechanic
        matching_parts = tuple(
            part for part in parts if part.casefold() == keyword
        )
        handlers.extend(
            {
                "handler_id": handler_id,
                "schema_version": 1,
                "event": "continuous",
                "fragment": ability_fragment_to_dict(
                    CombatKeywordTriggerSpec(kind=kind, amount=1)
                ),
            }
            for _part in matching_parts
        )
        if mechanics.count(mechanic) != len(matching_parts):
            return AbilityKeywordFragmentLowering(
                handlers=tuple(handlers),
                residual_kind=f"unsupported_{kind.value}_variant",
                residual_reason=(
                    f"{keyword.title()} wording is outside the closed "
                    "printed keyword grammar"
                ),
                residual_blockers=(f"ordinary printed {keyword.title()}",),
            )
    if mechanics.count("flanking") != len(flanking_parts):
        return AbilityKeywordFragmentLowering(
            handlers=tuple(handlers),
            residual_kind="unsupported_flanking_variant",
            residual_reason=(
                "Flanking wording is outside the closed printed keyword grammar"
            ),
            residual_blockers=("ordinary printed Flanking",),
        )
    if mechanics.count("bushido") != len(bushido_matches):
        return AbilityKeywordFragmentLowering(
            handlers=tuple(handlers),
            residual_kind="unsupported_bushido_value",
            residual_reason=(
                "Bushido requires one printed positive integer value"
            ),
            residual_blockers=("positive integer Bushido value",),
        )

    return AbilityKeywordFragmentLowering(handlers=tuple(handlers))


__all__ = [
    "AbilityKeywordFragmentLowering",
    "lower_ability_keyword_fragments",
]


def independently_exact_protection_handler(node: Any) -> bool:
    """Allow closed protection fragments on a partially known keyword line.

    Printed comma-separated keyword lists are independent abilities.  A typed
    protection fragment therefore remains exact even when a sibling keyword
    on the same Oracle line lacks a capability contract.  No effect program or
    arbitrary runtime-handler family receives this exception.
    """

    return bool(
        node.kind == "keyword_ability"
        and node.template_id == "printed-keyword-list-v1"
        and not node.effects
        and node.handlers
        and all(
            handler.get("handler_id") == "ability.static.protection.v1"
            for handler in node.handlers
        )
        and tuple(node.capability_dependencies)
        == ("protection.typed.debt",)
    )
