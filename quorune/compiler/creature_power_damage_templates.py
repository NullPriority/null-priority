from __future__ import annotations

"""Closed Fight and one-way creature-power damage grammar."""

from dataclasses import dataclass
from . import regex_working_set as re
from typing import Any, Mapping

from ..attachment_references import AttachmentReferenceKind, AttachmentReferenceSpec
from ..creature_subtypes import canonical_creature_subtype
from ..creature_power_damage_model import (
    CREATURE_POWER_DAMAGE_LKI_CONTEXT,
    CREATURE_POWER_DAMAGE_MECHANIC,
    CREATURE_POWER_DAMAGE_OPERATION,
    creature_controller_damage_set_effect, creature_self_damage_set_effect,
    target_power_damage_cohort_effect, target_power_damage_cohort_schema,
)
from ..rules.source_references import SourceReferenceSpec
from .effect_template_result import EffectTemplate


_QUALITY = r"(?:green |[A-Z][A-Za-z'’-]* )?creature"
_DIRECT_FIGHT = re.compile(
    rf"^(?P<first>Target (?:(?P<attacking>attacking creature you control)|"
    rf"{_QUALITY}(?: you control)?(?: with a \+1/\+1 counter on it)?)) fights "
    rf"(?P<article>another target|up to one target|target) (?P<second>{_QUALITY})"
    r"(?P<relation> you don't control| an opponent controls)?\.?$",
    re.IGNORECASE,
)
_DIRECT_COMBAT_FIGHT = re.compile(
    r"^Target (?P<combat>attacking|blocking) creature fights another target "
    r"(?P=combat) creature\.?$",
    re.IGNORECASE,
)
_SOURCE_FIGHT = re.compile(
    rf"^(?P<optional>You may have )?(?P<source>this creature|it|enchanted creature|.+?) fight(?:s)? "
    rf"(?P<article>another target|up to one target|target) (?P<second>{_QUALITY})"
    r"(?P<relation> you don't control| an opponent controls)?\.?$",
    re.IGNORECASE,
)
_DIRECT_BITE = re.compile(
    r"^(?P<first>Target .+? you control) deals damage equal to (?P<multiple>twice )?its "
    r"power to (?P<second>any other target|any target|"
    rf"another target {_QUALITY}|target {_QUALITY}|target creature or planeswalker|"
    rf"up to one(?: other)? target {_QUALITY}|target player|another target creature, planeswalker, or battle)"
    r"(?P<relation> you don't control| an opponent controls)?\.?$",
    re.IGNORECASE,
)
_TARGETED_SELF_BITE = re.compile(
    r"^Target creature deals damage to itself equal to its power\.?$", re.IGNORECASE,
)
_SOURCE_BITE = re.compile(
    r"^(?P<optional>You may have )?(?P<source>this creature|it|enchanted creature|.+?) deal(?:s)? damage equal "
    r"to its power to (?P<second>any other target|any target|"
    rf"another target {_QUALITY}|target {_QUALITY}|target creature or planeswalker)"
    r"(?P<relation> you don't control| an opponent controls)?\.?$",
    re.IGNORECASE,
)
_STAT_PREP_FIGHT = re.compile(
    rf"^Target (?P<first>{_QUALITY}) you control gets "
    r"(?P<power>[+-]\d+)/(?P<toughness>[+-]\d+) until end of turn\. "
    r"(?:Then )?(?:it|that creature) fights "
    rf"(?P<article>another target|up to one target|target) (?P<second>{_QUALITY})"
    r"(?P<relation> you don't control| an opponent controls)?\.?$",
    re.IGNORECASE,
)
_MULTIPLIER_PREP_FIGHT = re.compile(
    r"^(?P<prep>(?:Double|Triple) the power and toughness of target (?P<first>creature) you control until end of turn)\. "
    r"(?:Then )?it fights "
    rf"(?P<article>another target|up to one target|target) (?P<second>{_QUALITY})"
    r"(?P<relation> you don't control| an opponent controls)?\.?$",
    re.IGNORECASE,
)
_COUNTER_PREP_FIGHT = re.compile(
    r"^Put (?P<count>a|one|two|three|[1-9][0-9]*) \+1/\+1 counter(?:s)? on "
    rf"target (?P<first>{_QUALITY}) you control\. "
    r"(?:Then )?(?:it|that creature) fights "
    rf"(?P<article>another target|up to one target|target) (?P<second>{_QUALITY})"
    r"(?P<relation> you don't control| an opponent controls)?\.?$",
    re.IGNORECASE,
)
_REMINDER = re.compile(
    r"\s*\((?:Each|Those) (?:deals|creatures deal) damage equal to "
    r"(?:its|their) power to the other\.\)\s*$",
    re.IGNORECASE,
)

_OPTIONAL_EFFECT_MECHANIC = "fixed-optional-effect-choice"
_OPTIONAL_EFFECT_OPERATION = "offer_optional_effect"


@dataclass(frozen=True, slots=True)
class FixedCreaturePowerDamageTemplate(EffectTemplate[Mapping[str, Any] | None]):
    template_id: str
    effects: tuple[Mapping[str, Any], ...]
    target_schema: Mapping[str, Any] | None
    mechanics: tuple[str, ...]


def source_tap_optional_power_damage_template(binding, body):
    from ..rules.untap_tap_damage_grant import CHILD_CONDITION, CHILD_TARGET, CHILD_TEMPLATE, source_tap_power_damage_effect

    if ((binding.event.value, binding.active_zone, binding.variant) !=
            ("permanent.tap", "battlefield", "source_public_tap_state_transition")
            or binding.event_condition != CHILD_CONDITION or body != binding.body
            or not re.fullmatch(r"It deals damage equal to its power to up to one target creature[.]", body, re.I)):
        return None
    return FixedCreaturePowerDamageTemplate(
        CHILD_TEMPLATE, (source_tap_power_damage_effect(),), CHILD_TARGET,
        (CREATURE_POWER_DAMAGE_MECHANIC, "cr-115-targets", "cr-120-damage"),
    ).compiled()


def is_optional_opposing_source_fight(text: str) -> bool:
    normalized = " ".join(text.casefold().replace("’", "'").split()).removesuffix(".")
    return normalized == "it fights up to one target creature you don't control"


def source_damage_optional_opposing_fight_result(binding, body: str, *, card_name: str):
    """Lower the optional opposing fight from the original source damage event."""
    if binding.variant != "source_dealt_damage" or not is_optional_opposing_source_fight(body):
        return None
    fight = fixed_creature_power_damage_effect_template(
        body.replace("’", "'"), card_name=card_name, allow_source_pronoun=True,
    )
    if fight is None:
        return None
    return fight.compiled(), True


def _quality_fields(text: str, *, allow_subtype_exclusion: bool = False) -> dict[str, Any] | None:
    normalized = " ".join(text.casefold().split())
    if not normalized.endswith("creature"):
        return None
    prefix = normalized.removesuffix("creature").strip()
    fields: dict[str, Any] = {"types_any": ["creature"]}
    if prefix == "green":
        fields["colors_any"] = ["G"]
    elif prefix:
        excluded = prefix.startswith("non-")
        if excluded and not allow_subtype_exclusion:
            return None
        subtype = canonical_creature_subtype(prefix[4:] if excluded else prefix)
        if subtype is None:
            return None
        fields["subtypes_none" if excluded else "subtypes_any"] = [subtype]
    return fields


def _creature_group(
    *,
    group_id: str,
    quality: str,
    relation: str,
    optional: bool = False,
    state_counter: bool = False,
    source_exclusion: bool = False,
    allow_subtype_only: bool = False,
    allow_subtype_exclusion: bool = False,
) -> dict[str, Any] | None:
    fields = _quality_fields(quality, allow_subtype_exclusion=allow_subtype_exclusion)
    if fields is None and allow_subtype_only:
        subtype = canonical_creature_subtype(quality)
        if subtype is not None:
            fields = {"subtypes_any": [subtype]}
    if fields is None:
        return None
    result: dict[str, Any] = {
        "id": group_id,
        "zones": ["battlefield"],
        "categories": ["permanent"],
        "controller_relation": relation,
        **fields,
        **({"min": 0, "max": 1} if optional else {"count": 1}),
    }
    if state_counter:
        result["state_predicate"] = {
            "kind": "counter_minimum",
            "counter_name": "+1/+1",
            "minimum": 1,
        }
    if source_exclusion:
        result["source_exclusion"] = True
    return result


def _source_reference(
    value: str,
    *,
    card_name: str,
    allow_source_pronoun: bool,
    source_attachment_relation: AttachmentReferenceKind | None,
) -> Any | None:
    normalized = " ".join(value.casefold().split())
    if normalized == "this creature" or (
        normalized == "it" and allow_source_pronoun
    ):
        return "$source"
    if normalized == "enchanted creature":
        if source_attachment_relation is not AttachmentReferenceKind.ENCHANTED:
            return None
        return AttachmentReferenceSpec(
            relation=AttachmentReferenceKind.ENCHANTED,
            required_card_type="creature",
        ).to_dict()
    if SourceReferenceSpec(card_name).matches(value):
        return "$source"
    return None


def _relation(value: str | None) -> str:
    return "opponent" if value else "any"


def _damageable_group(*, different_from: str | None) -> dict[str, Any]:
    result: dict[str, Any] = {
        "id": "recipient",
        "zones": ["player", "battlefield"],
        "categories": ["player", "permanent"],
        "predicate": "damageable",
        "count": 1,
    }
    if different_from is not None:
        result["different_from_groups"] = [different_from]
    return result


def _optional(
    template: FixedCreaturePowerDamageTemplate,
) -> FixedCreaturePowerDamageTemplate:
    return FixedCreaturePowerDamageTemplate(
        template_id=f"fixed-optional-{template.template_id}",
        effects=(
            {
                "op": _OPTIONAL_EFFECT_OPERATION,
                "player": "$controller",
                "effects": list(template.effects),
            },
        ),
        target_schema=template.target_schema,
        mechanics=tuple(
            dict.fromkeys((_OPTIONAL_EFFECT_MECHANIC, *template.mechanics))
        ),
    )


def _direct_fight(
    match: re.Match[str],
) -> FixedCreaturePowerDamageTemplate | None:
    first_text = match.group("first")
    controlled = " you control" in first_text.casefold()
    first_quality = re.sub(r"^target ", "", first_text, flags=re.IGNORECASE)
    first_quality = re.sub(
        r" you control(?: with a \+1/\+1 counter on it)?$",
        "",
        first_quality,
        flags=re.IGNORECASE,
    ).strip()
    first = _creature_group(
        group_id="fighter",
        quality="creature" if match["attacking"] else first_quality,
        relation="you" if controlled else "any",
        state_counter="+1/+1 counter" in first_text.casefold(),
    )
    second = _creature_group(
        group_id="opponent",
        quality=match.group("second"),
        relation=_relation(match.group("relation")),
        optional=match.group("article").casefold().startswith("up to one"),
    )
    if first is None or second is None:
        return None
    if match["attacking"]:
        first["combat_state"] = "attacking"
    return _paired_fight(first, second)


def _paired_fight(first, second):
    return FixedCreaturePowerDamageTemplate(
        template_id="fixed-target-creature-fight-v1",
        effects=(
            {
                "op": CREATURE_POWER_DAMAGE_OPERATION,
                "kind": "fight",
                "source": "$target.0",
                "target": "$target.1",
                "target_must_be_creature": True,
                "source_lki": None,
            },
        ),
        target_schema={"groups": [first, second], "globally_distinct": True},
        mechanics=(
            CREATURE_POWER_DAMAGE_MECHANIC,
            "fight",
            "cr-115-targets",
            "cr-120-damage",
        ),
    )


_ENTRY_FIGHT_DRAW = re.compile(
    r"(?:Kal-if-fee — )?When (?P<source>.+?) enters, choose another target creature you control "
    r"and target creature an opponent controls\. You may have the chosen creatures fight each other\. "
    r"Whenever a creature that fought this way dies this turn, you draw a card\.", re.I,
)


def entry_fight_draw_template():
    """Both targets are required at placement. Only the fight is optional."""
    from ..targets import OPPOSING_CONTROLLER_RELATION

    return _optional(_paired_fight(
        _creature_group(group_id="fighter", quality="creature", relation="you", source_exclusion=True),
        _creature_group(group_id="opponent", quality="creature", relation=OPPOSING_CONTROLLER_RELATION),
    ))


def entry_fight_draw_node(*, node_id, line, material_line, span, card_name,
                          capability_registry, capability_profile, residuals):
    match = _ENTRY_FIGHT_DRAW.fullmatch(" ".join(material_line.split()))
    if match is None or not (match["source"].casefold() == "this creature"
                             or SourceReferenceSpec(card_name).matches(match["source"])):
        return None
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..rules.creature_power_damage_capability_shapes import (
        ENTRY_FIGHT_DRAW, entry_fight_draw_node_capabilities,
    )
    from .gated_node import build_gated_triggered_node

    body = entry_fight_draw_template()
    dependencies = entry_fight_draw_node_capabilities(body.effects, body.target_schema, (ENTRY_FIGHT_DRAW,))
    if not dependencies:
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, residuals=residuals,
        capability_registry=capability_registry, capability_profile=capability_profile,
        event="permanent.enter.self", template_id=ENTRY_FIGHT_DRAW, dependencies=dependencies,
        effects=body.effects, target_schema=body.target_schema,
        mechanics=(*body.mechanics, "cr-603-handling-triggered-abilities", "cr-603-7-delayed-trigger"),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, ENTRY_FIGHT_DRAW),
        reason="A completed optional fight must retain each fighter for its same-turn death draw",
    )


def _direct_combat_fight(
    match: re.Match[str],
) -> FixedCreaturePowerDamageTemplate:
    combat = match.group("combat").casefold()
    groups = []
    for group_id in ("fighter", "opponent"):
        group = _creature_group(
            group_id=group_id,
            quality="creature",
            relation="any",
        )
        assert group is not None
        group["combat_state"] = combat
        groups.append(group)
    return FixedCreaturePowerDamageTemplate(
        template_id=f"fixed-target-{combat}-creature-fight-v1",
        effects=(
            {
                "op": CREATURE_POWER_DAMAGE_OPERATION,
                "kind": "fight",
                "source": "$target.0",
                "target": "$target.1",
                "target_must_be_creature": True,
                "source_lki": None,
            },
        ),
        target_schema={"groups": groups, "globally_distinct": True},
        mechanics=(
            CREATURE_POWER_DAMAGE_MECHANIC,
            "fight",
            "cr-115-targets",
            "cr-120-damage",
        ),
    )


def _source_fight(
    match: re.Match[str],
    *,
    card_name: str,
    allow_source_pronoun: bool,
    source_attachment_relation: AttachmentReferenceKind | None,
) -> FixedCreaturePowerDamageTemplate | None:
    source = _source_reference(
        match.group("source"),
        card_name=card_name,
        allow_source_pronoun=allow_source_pronoun,
        source_attachment_relation=source_attachment_relation,
    )
    target = _creature_group(
        group_id="opponent",
        quality=match.group("second"),
        relation=_relation(match.group("relation")),
        optional=match.group("article").casefold().startswith("up to one"),
        source_exclusion=match.group("article").casefold().startswith("another"),
        allow_subtype_exclusion=(source == "$source" and match.group("optional") is not None
                                 and (match.group("relation") or "").casefold() == " you don't control"),
    )
    if source is None or target is None:
        return None
    source_lki = (
        "$context." + CREATURE_POWER_DAMAGE_LKI_CONTEXT
        if source == "$source"
        else None
    )
    template = FixedCreaturePowerDamageTemplate(
        template_id="fixed-source-creature-fight-v1",
        effects=(
            {
                "op": CREATURE_POWER_DAMAGE_OPERATION,
                "kind": "fight",
                "source": source,
                "target": "$target.0",
                "target_must_be_creature": True,
                "source_lki": source_lki,
            },
        ),
        target_schema={"groups": [target]},
        mechanics=(
            CREATURE_POWER_DAMAGE_MECHANIC,
            "fight",
            "cr-115-targets",
            "cr-120-damage",
        ),
    )
    return _optional(template) if match.group("optional") else template


def _recipient_group(
    text: str,
    *,
    relation: str | None,
    different_from: str | None,
    source_exclusion: bool = False,
) -> tuple[dict[str, Any], bool] | None:
    normalized = " ".join(text.casefold().split())
    if normalized in {"any target", "any other target"}:
        group = _damageable_group(different_from=different_from)
        if source_exclusion:
            group["source_exclusion"] = True
        return group, False
    if normalized == 'target player' and relation is None:
        return {'id':'recipient','zones':['player'],'categories':['player'],'count':1}, False
    optional = normalized.startswith('up to one ')
    quality = re.sub(
        r"^(?:up to one(?: other)? target|another target|target) ",
        "",
        text,
        flags=re.IGNORECASE,
    )
    if quality.casefold() in {"creature or planeswalker", 'creature, planeswalker, or battle'}:
        group = {
                "id": "recipient",
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature", "planeswalker"] + (['battle'] if 'battle' in quality.casefold() else []),
                "controller_relation": _relation(relation),
                "count": 1,
            }
        if different_from is not None:group['different_from_groups'] = [different_from]
        if source_exclusion:group['source_exclusion'] = True
        return group, False
    group = _creature_group(
        group_id="recipient",
        quality=quality,
        relation=_relation(relation),
        source_exclusion=source_exclusion,
        optional=optional,
    )
    if group is not None and different_from is not None:
        group["different_from_groups"] = [different_from]
    return (group, True) if group is not None else None


def _direct_bite(
    match: re.Match[str],
) -> FixedCreaturePowerDamageTemplate | None:
    first_quality = re.sub(
        r"^target | you control$",
        "",
        match.group("first"),
        flags=re.IGNORECASE,
    ).strip()
    fighter = _creature_group(
        group_id="fighter",
        quality=first_quality,
        relation="you",
        allow_subtype_only=True,
    )
    other = "another target" in match.group("second").casefold() or (
        "other target" in match.group("second").casefold()
    )
    recipient = _recipient_group(
        match.group("second"),
        relation=match.group("relation"),
        different_from="fighter" if other else None,
    )
    if fighter is None or recipient is None:
        return None
    target, must_be_creature = recipient
    return FixedCreaturePowerDamageTemplate(
        template_id="fixed-target-creature-power-damage-v1",
        effects=(
            {
                "op": CREATURE_POWER_DAMAGE_OPERATION,
                "kind": "bite",
                "source": "$target.0",
                "target": "$target.1",
                "target_must_be_creature": must_be_creature,
                "source_lki": None,
                **({'schema_version': 2, 'power_multiplier': 2} if match.group('multiple') else {}),
            },
        ),
        target_schema={"groups": [fighter, target]},
        mechanics=(
            CREATURE_POWER_DAMAGE_MECHANIC,
            "cr-115-targets",
            "cr-120-damage",
        ),
    )


def _targeted_self_bite() -> FixedCreaturePowerDamageTemplate:
    creature = _creature_group(group_id="fighter", quality="creature", relation="any")
    return FixedCreaturePowerDamageTemplate(
        template_id="fixed-targeted-creature-self-power-damage-v1",
        effects=({
            "op": CREATURE_POWER_DAMAGE_OPERATION,
            "kind": "bite",
            "source": "$target.0",
            "target": "$target.0",
            "target_must_be_creature": True,
            "source_lki": None,
        },),
        target_schema={"groups": [creature]},
        mechanics=(CREATURE_POWER_DAMAGE_MECHANIC, "cr-115-targets", "cr-120-damage"),
    )


def _source_bite(
    match: re.Match[str],
    *,
    card_name: str,
    allow_source_pronoun: bool,
    source_attachment_relation: AttachmentReferenceKind | None,
) -> FixedCreaturePowerDamageTemplate | None:
    source = _source_reference(
        match.group("source"),
        card_name=card_name,
        allow_source_pronoun=allow_source_pronoun,
        source_attachment_relation=source_attachment_relation,
    )
    recipient = _recipient_group(
        match.group("second"),
        relation=match.group("relation"),
        different_from=None,
        source_exclusion=(
            "another target" in match.group("second").casefold()
            or match.group("second").casefold() == "any other target"
        ),
    )
    if source is None or recipient is None:
        return None
    target, must_be_creature = recipient
    source_lki = (
        "$context." + CREATURE_POWER_DAMAGE_LKI_CONTEXT
        if source == "$source"
        else None
    )
    template = FixedCreaturePowerDamageTemplate(
        template_id="fixed-source-creature-power-damage-v1",
        effects=(
            {
                "op": CREATURE_POWER_DAMAGE_OPERATION,
                "kind": "bite",
                "source": source,
                "target": "$target.0",
                "target_must_be_creature": must_be_creature,
                "source_lki": source_lki,
            },
        ),
        target_schema={"groups": [target]},
        mechanics=(
            CREATURE_POWER_DAMAGE_MECHANIC,
            "cr-115-targets",
            "cr-120-damage",
        ),
    )
    return _optional(template) if match.group("optional") else template


def _prepared_fight(
    match: re.Match[str],
    *,
    prep_effect: Mapping[str, Any],
    prep_mechanics: tuple[str, ...],
    template_id: str,
) -> FixedCreaturePowerDamageTemplate | None:
    fighter = _creature_group(
        group_id="fighter",
        quality=match.group("first"),
        relation="you",
    )
    opponent = _creature_group(
        group_id="opponent",
        quality=match.group("second"),
        relation=_relation(match.group("relation")),
        optional=match.group("article").casefold().startswith("up to one"),
    )
    if fighter is None or opponent is None:
        return None
    fight = {
        "op": CREATURE_POWER_DAMAGE_OPERATION,
        "kind": "fight",
        "source": "$target.0",
        "target": "$target.1",
        "target_must_be_creature": True,
        "source_lki": None,
    }
    return FixedCreaturePowerDamageTemplate(
        template_id=template_id,
        effects=(dict(prep_effect), fight),
        target_schema={
            "groups": [fighter, opponent],
            "globally_distinct": True,
        },
        mechanics=(
            CREATURE_POWER_DAMAGE_MECHANIC,
            "fight",
            "cr-115-targets",
            "cr-120-damage",
            *prep_mechanics,
        ),
    )


def _stat_prepared_fight(
    match: re.Match[str],
) -> FixedCreaturePowerDamageTemplate | None:
    power = int(match.group("power"))
    toughness = int(match.group("toughness"))
    if power == 0 and toughness == 0:
        return None
    return _prepared_fight(
        match,
        prep_effect={
            "op": "modify_stats_until_end_of_turn",
            "card": "$target.0",
            "power": power,
            "toughness": toughness,
        },
        prep_mechanics=("cr-611-continuous-effects",),
        template_id="fixed-target-stat-prep-fight-v1",
    )


def _counter_prepared_fight(
    match: re.Match[str],
) -> FixedCreaturePowerDamageTemplate | None:
    words = {"a": 1, "one": 1, "two": 2, "three": 3}
    raw_count = match.group("count").casefold()
    count = words.get(raw_count, int(raw_count) if raw_count.isdigit() else 0)
    if count <= 0:
        return None
    return _prepared_fight(
        match,
        prep_effect={
            "op": "place_counters",
            "card": "$target.0",
            "counter": "+1/+1",
            "amount": count,
            "source": "$source",
        },
        prep_mechanics=("cr-122-counters",),
        template_id="fixed-target-counter-prep-fight-v1",
    )


def _creature_self_damage_set_template(text: str) -> FixedCreaturePowerDamageTemplate | None:
    if " ".join(text.casefold().split()) != "each creature deals damage to itself equal to its power.":
        return None
    return FixedCreaturePowerDamageTemplate(
        "simultaneous-creature-self-damage-v1", (creature_self_damage_set_effect(),), None,
        (CREATURE_POWER_DAMAGE_MECHANIC, "cr-120-damage"),
    )


def flying_bite_template():
    from .direct_target import DirectPermanentTargetSpec

    fighter = _creature_group(group_id="fighter", quality="creature", relation="you")
    recipient = DirectPermanentTargetSpec(types_all=("creature",), keywords_all=("flying",))
    return FixedCreaturePowerDamageTemplate(
        "fixed-target-flying-creature-power-damage-v1",
        ({"op": CREATURE_POWER_DAMAGE_OPERATION, "kind": "bite", "source": "$target.0",
          "target": "$target.1", "target_must_be_creature": True, "source_lki": None},),
        {"groups": [fighter, {"id": "recipient", **recipient.to_target_schema()}]},
        (CREATURE_POWER_DAMAGE_MECHANIC, "cr-115-targets", "cr-120-damage"),
    )


def fixed_creature_power_damage_effect_template(
    text: str,
    *,
    card_name: str,
    allow_source_pronoun: bool = False,
    source_attachment_relation: AttachmentReferenceKind | None = None,
) -> FixedCreaturePowerDamageTemplate | None:
    """Lower one closed Fight or creature-power damage instruction."""

    if " ".join(text.casefold().split()) == "each creature deals 1 damage to its controller.":
        return FixedCreaturePowerDamageTemplate(
            "simultaneous-creature-controller-damage-v1", (creature_controller_damage_set_effect(),), None,
            (CREATURE_POWER_DAMAGE_MECHANIC, "cr-120-damage"),
        )
    if self_damage := _creature_self_damage_set_template(text):
        return self_damage
    from .reciprocal_power_damage import reciprocal_power_damage_template
    reciprocal = reciprocal_power_damage_template(text, card_name=card_name, allow_source_pronoun=allow_source_pronoun)
    if reciprocal is not None:
        return reciprocal
    normalized = " ".join(_REMINDER.sub("", text).split())
    from ..native_rules import native
    native_bite_excess_elf_warrior_text = native.native_bite_excess_elf_warrior_text

    if normalized.casefold().endswith("to target creature with flying."):
        from ..native_rules import native
        native_flying_bite_text = native.native_flying_bite_text

        if native_flying_bite_text(normalized):
            return flying_bite_template()

    if native_bite_excess_elf_warrior_text(normalized):
        from ..excess_damage import BITE_EXCESS_ELF_FIELD, BITE_EXCESS_ELF_TEMPLATE

        first, _, _ = normalized.partition(". ")
        match = _DIRECT_BITE.fullmatch(first.replace("’", "'"))
        if match is None or (bite := _direct_bite(match)) is None:
            return None
        return FixedCreaturePowerDamageTemplate(
            BITE_EXCESS_ELF_TEMPLATE, ({**bite.effects[0], BITE_EXCESS_ELF_FIELD: 1},),
            bite.target_schema, (*bite.mechanics, "cr-111-tokens"),
        )
    if normalized.casefold().replace("’", "'") == (
        "target creature you control deals damage equal to its power to target creature you don't control. "
        "if the creature you control has trample, excess damage is dealt to that creature's controller instead."
    ):
        from ..creature_power_damage_model import trample_bite_effect
        from ..rules.creature_power_damage_capability_shapes import trample_bite_target_schema

        return FixedCreaturePowerDamageTemplate(
            "target-creature-trample-excess-damage-v1", (trample_bite_effect(),), trample_bite_target_schema(),
            (CREATURE_POWER_DAMAGE_MECHANIC, "cr-115-targets", "cr-120-damage"),
        )
    if normalized.casefold().replace("’", "'") == (
        "another target wolf or werewolf you control fights target creature you don't control."
    ):
        from ..targets import OPPOSING_CONTROLLER_RELATION

        first = _creature_group(
            group_id="fighter", quality="creature", relation="you", source_exclusion=True,
        )
        del first["types_any"]
        first["subtypes_any"] = ["wolf", "werewolf"]
        second = _creature_group(
            group_id="opponent", quality="creature", relation=OPPOSING_CONTROLLER_RELATION,
        )
        return _paired_fight(first, second)
    stat_prep = _STAT_PREP_FIGHT.fullmatch(normalized)
    if stat_prep is not None:
        return _stat_prepared_fight(stat_prep)
    multiplier_prep = _MULTIPLIER_PREP_FIGHT.fullmatch(normalized)
    if multiplier_prep is not None:
        from .fixed_stat_multipliers import fixed_stat_multiplier_effect_template

        prep = fixed_stat_multiplier_effect_template(multiplier_prep["prep"], source_name=card_name,
            source_is_permanent=None, source_card_types=())
        if prep is not None:
            return _prepared_fight(multiplier_prep, prep_effect=prep[1][0],
                prep_mechanics=tuple(mechanic for mechanic in prep[3] if mechanic != "cr-115-targets"),
                template_id="fixed-target-multiplier-prep-fight-v1")
    counter_prep = _COUNTER_PREP_FIGHT.fullmatch(normalized)
    if counter_prep is not None:
        return _counter_prepared_fight(counter_prep)
    combat_fight = _DIRECT_COMBAT_FIGHT.fullmatch(normalized)
    if combat_fight is not None:
        return _direct_combat_fight(combat_fight)
    direct_fight = _DIRECT_FIGHT.fullmatch(normalized)
    if direct_fight is not None:
        return _direct_fight(direct_fight)
    source_fight = _SOURCE_FIGHT.fullmatch(normalized)
    if source_fight is not None:
        return _source_fight(
            source_fight,
            card_name=card_name,
            allow_source_pronoun=allow_source_pronoun,
            source_attachment_relation=source_attachment_relation,
        )
    if normalized.casefold() == (
        "target creature you control deals damage equal to its power to each other creature and each opponent."
    ):
        return FixedCreaturePowerDamageTemplate(
            "target-power-creatures-and-opponents-v1", (target_power_damage_cohort_effect(),),
            target_power_damage_cohort_schema(),
            (CREATURE_POWER_DAMAGE_MECHANIC, "cr-115-targets", "cr-120-damage"),
        )
    if _TARGETED_SELF_BITE.fullmatch(normalized):
        return _targeted_self_bite()
    direct_bite = _DIRECT_BITE.fullmatch(normalized)
    if direct_bite is not None:
        return _direct_bite(direct_bite)
    source_bite = _SOURCE_BITE.fullmatch(normalized)
    if source_bite is not None:
        return _source_bite(
            source_bite,
            card_name=card_name,
            allow_source_pronoun=allow_source_pronoun,
            source_attachment_relation=source_attachment_relation,
        )
    return None


__all__ = [
    "fixed_creature_power_damage_effect_template",
    "FixedCreaturePowerDamageTemplate",
]
