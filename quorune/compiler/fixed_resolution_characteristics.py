from __future__ import annotations

"""Fixed animation and base-setting through the existing characteristic owner."""

from dataclasses import replace
from . import regex_working_set as re
from typing import Any, Mapping

from ..attachment_references import AttachmentReferenceKind, AttachmentReferenceSpec
from ..continuous_effect_model import ContinuousEffectDuration
from ..creature_subtypes import canonical_creature_subtype
from ..object_predicate import ObjectQuerySpec
from ..next_turn_effect import NEXT_TURN_EFFECT_FIELD
from ..resolution_characteristic_model import (
    CountedTargetLandAnimationSpec,
    ChosenCreatureTypeModifier, ChosenCreatureTypeResult,
    AVATAR_GRANTED_KEYWORDS, AVATAR_KEYWORD_GRANT_VERSION,
    CHARACTERISTIC_OPERATION, CHOSEN_SUBTYPE_CHOICE_VERSION, PERMANENT_CHARACTERISTIC_MECHANIC,
    DERIVED_CHARACTERISTIC_INSTRUCTION_VERSION, RECIPIENT_MANA_VALUE,
    SUBTYPE_GRANT_INSTRUCTION_VERSION, DerivedResolutionCharacteristicsSpec,
    FixedResolutionCharacteristicsSpec, FixedResolutionSubtypeGrantSpec, IndefiniteSourceAnimationSpec,
    controlled_creature_base_query, controlled_subtype_creature_query,
    INDEFINITE_SOURCE_ANIMATION_VERSION, INDEFINITE_SOURCE_ANIMATION_MECHANIC,
    INDEFINITE_ENCHANTMENT_FORM_VERSION, INDEFINITE_ENCHANTMENT_FORM_MECHANIC,
    FixedResolutionCardTypeAdditionSpec, TARGET_CARD_TYPE_ADDITION_VERSION, TARGET_CARD_TYPE_ADDITION_MECHANIC,
    TARGET_CARD_TYPE_COLOR_ADDITION_VERSION,
    TargetPlayerCreatureOverwriteSpec, TARGET_PLAYER_CREATURE_OVERWRITE_VERSION,
    target_player_creature_overwrite_query, target_player_creature_overwrite_schema,
    TargetCreatureAbilityLossSpec, TARGET_CREATURE_ABILITY_LOSS_VERSION, target_creature_ability_loss_schema,
    all_creature_ability_loss_effect,
    NEXT_TURN_TARGET_LAND_ANIMATION_MECHANICS, next_turn_target_land_animation_effects,
    next_turn_target_land_animation_schema,
)
from ..rules.source_references import SourceReferenceSpec
from .direct_target import direct_permanent_target_spec
from .descriptor_template_common import player_target_schema
from .fixed_resolution_characteristic_queries import fixed_resolution_characteristic_query_is_closed
from .fixed_target_effect_sequences import (
    FixedSourceCharacteristicsTemplate, _animation_description, _COLOR_NAMES, _keyword_list,
)
from .public_state_queries import fixed_characteristic_battlefield_query_subject


_BASE = re.compile(r"(?P<subject>.+?) (?:has|have) base power and toughness (?P<p>\d+)/(?P<t>\d+)(?P<tail>.*)",re.I)
_ANIMATE = re.compile(r"(?P<subject>.+?) becomes? (?:an? )?(?:(?P<p>\d+)/(?P<t>\d+) (?P<description>.+)|(?P<base_description>.+?) with base power and toughness (?P<bp>\d+)/(?P<bt>\d+))(?P<tail>.*)",re.I)
_MANA_VALUE_ANIMATION = re.compile(
    r"target noncreature artifact becomes an artifact creature with power and toughness each equal to its mana value",
    re.I,
)
_X_BASE_ANIMATION = re.compile(
    r"target creature becomes an? (?P<definition>.+?) with base power and toughness each equal to X(?: plus (?P<offset>1))?",
    re.I,
)
_PLAYER_SET_SCHEMA = player_target_schema()
_CHOSEN_SUBTYPE = re.compile(
    r"(?P<subject>.+?) becomes (?:the|a) creature type of your choice until end of turn\.", re.I,
)
_CHOSEN_SUBTYPE_PREFIX = re.compile(
    r"Choose a creature type(?: other than (?P<excluded>[^.]+))?\. "
    r"(?P<subject>.+?) becomes that type until end of turn\.", re.I,
)


def _chosen_creature_type_result_template(text: str):
    from ..native_rules import native
    native_chosen_creature_type_result = native.native_chosen_creature_type_result

    normalized = " ".join(text.casefold().replace("’", "'").split())
    signed = re.fullmatch(
        r"creatures of the creature type of your choice get (?P<power>[+-]\d+)/(?P<toughness>[+-]\d+) until end of turn\.?",
        normalized,
    )
    if signed is not None:
        power, toughness = int(signed["power"]), int(signed["toughness"])
        if (power or toughness) and -99 <= power <= 99 and -99 <= toughness <= 99 and (power != toughness or power < 0):
            result = ChosenCreatureTypeModifier(power, False, toughness=toughness)
            return "chosen-type-temporary-modifier-v2", (result.choice_effect(),), None, ("cr-611-continuous-effects",)
    parsed = native_chosen_creature_type_result(normalized)
    if parsed is None:
        return None
    scope, amount, trample = parsed
    if scope == "boost":
        result = ChosenCreatureTypeModifier(amount, trample)
        mechanics = ("cr-611-continuous-effects", *(("trample",) if trample else ()))
        return "chosen-type-temporary-modifier-v1", (result.choice_effect(),), None, mechanics
    result = ChosenCreatureTypeResult(scope)
    mechanics = {
        ChosenCreatureTypeResult.CONTROLLED_PERMANENT_DRAW: ("cr-121-drawing-a-card",),
        ChosenCreatureTypeResult.CONTROLLED_CREATURE_TREASURE: ("cr-111-tokens",),
        ChosenCreatureTypeResult.TARGET_PLAYER_CREATURE_DRAW_AND_LOSS: (
            "cr-115-targets", "cr-121-drawing-a-card", "cr-119-life",
        ),
        ChosenCreatureTypeResult.NONMATCHING_CREATURE_STATS: ("cr-611-continuous-effects",),
        ChosenCreatureTypeResult.NONMATCHING_CREATURE_RETURN: ("fixed-public-zone-move",),
        ChosenCreatureTypeResult.CONTROLLED_CREATURE_POWER_INDESTRUCTIBLE: (
            "cr-611-continuous-effects", "indestructible",
        ),
        ChosenCreatureTypeResult.OTHER_CONTROLLED_PERMANENT_PROTECTION: (
            "cr-611-continuous-effects", "hexproof", "indestructible",
        ),
    }.get(result, ())
    version = result.schema_version
    return f"chosen-creature-type-{result.value}-v{version}", (result.choice_effect(),), result.target_schema, mechanics


def _chosen_subtype_template(text, *, source_is_permanent, source_attachment_relation):
    normalized = text.strip().removeprefix("• ")
    prefix = _CHOSEN_SUBTYPE_PREFIX.fullmatch(normalized)
    match = prefix or _CHOSEN_SUBTYPE.fullmatch(normalized)
    if match is None:
        return None
    excluded = canonical_creature_subtype(prefix["excluded"]) if prefix and prefix["excluded"] else None
    if prefix and prefix["excluded"] and excluded is None:
        return None
    subject = match["subject"].casefold()
    schema = None
    mechanics = ("cr-611-continuous-effects",)
    if subject in {"this creature", "this permanent"} and source_is_permanent is True:
        selection = {"card": "$source.zone_object"}
    elif subject == "enchanted creature" and source_attachment_relation is AttachmentReferenceKind.ENCHANTED:
        reference = AttachmentReferenceSpec(AttachmentReferenceKind.ENCHANTED, "permanent", schema_version=2)
        selection = {"card": reference.to_dict()}
    elif subject in {"target creature", "another target creature"}:
        spec = direct_permanent_target_spec(subject)
        if spec is None:
            return None
        schema = spec.to_target_schema()
        selection = {"card": "$target.0"}
        mechanics = (*mechanics, "cr-115-targets")
    elif prefix and subject in {"each creature", "each creature you control"}:
        selection = {"predicate": ObjectQuerySpec(zones=("battlefield",), types_all=("creature",),
            controller="$controller" if subject.endswith("you control") else None).to_dict()}
    else:
        return None
    effect = {"op": "choose_creature_type", "schema_version": CHOSEN_SUBTYPE_CHOICE_VERSION,
              "excluded": excluded, **selection}
    return "chosen-creature-type-setting-v1", (effect,), schema, mechanics


def fixed_attached_stat_effect_template(text: str, *, source_attachment_relation: AttachmentReferenceKind | None):
    subject = {
        AttachmentReferenceKind.ENCHANTED: "enchanted creature",
        AttachmentReferenceKind.EQUIPPED: "equipped creature",
    }.get(source_attachment_relation)
    if subject is None:
        return None
    match = re.fullmatch(
        rf"{subject} gets ([+-]\d+)/([+-]\d+) until end of turn\.", text.strip(), re.I,
    )
    if match is None:
        return None
    power, toughness = map(int, match.groups())
    if not (power or toughness):
        return None
    # A last-known attachment can identify a permanent that has since changed type.
    reference = AttachmentReferenceSpec(source_attachment_relation, "permanent", schema_version=2)
    effect = {"op": "modify_stats_until_end_of_turn", "card": reference.to_dict(), "power": power, "toughness": toughness}
    return "fixed-attached-stats-until-end-of-turn-v1", (effect,), None, ("cr-611-continuous-effects",)


def fixed_attached_keyword_effect_template(text: str, *, source_attachment_relation: AttachmentReferenceKind | None):
    material = text.strip()
    if source_attachment_relation is AttachmentReferenceKind.EQUIPPED:
        if material.casefold() != "equipped creature gains hexproof until end of turn.":
            return None
        source_kind, keywords = "artifact", ("Hexproof",)
    elif source_attachment_relation is AttachmentReferenceKind.ENCHANTED:
        match = re.fullmatch(r"Enchanted creature gains (.+?) until end of turn\.", material, re.I)
        if match is None or (keywords := _keyword_list(match[1])) is None:
            return None
        source_kind = "enchantment"
    else:
        return None
    template = FixedSourceCharacteristicsTemplate(source_kind=source_kind, keywords=keywords)
    reference = AttachmentReferenceSpec(source_attachment_relation, "permanent", schema_version=2)
    effect = {**template.effects[0], "card": reference.to_dict()}
    mechanics = ("cr-611-continuous-effects", *(keyword.casefold() for keyword in keywords))
    return "fixed-attached-keywords-until-end-of-turn-v1", (effect,), None, mechanics


def _subject(text: str, *, source_name: str, source_is_permanent: bool | None,
             source_card_types: tuple[str, ...]) -> tuple[dict[str, Any], Mapping[str, Any] | None] | None:
    normalized = " ".join(text.strip().split())
    if normalized.casefold().startswith(("target ","another target ")):
        spec = direct_permanent_target_spec(normalized)
        return ({"card":"$target.0"},spec.to_target_schema()) if spec is not None else None
    source = re.fullmatch(r"this (?P<kind>artifact|creature|enchantment|land|permanent|planeswalker)",normalized,re.I)
    if source is not None or SourceReferenceSpec(source_name).matches(normalized):
        if source_is_permanent is not True:return None
        if source is not None and source['kind'].casefold() != 'permanent' and source['kind'].casefold() not in source_card_types:return None
        return {"card":"$source.zone_object"},None
    if normalized.casefold() == "all lands you control":
        normalized = normalized[len("all "):]
    if normalized.casefold() == "each noncreature artifact you control":
        query = ObjectQuerySpec(
            zones=("battlefield",), controller="$controller", types_all=("artifact",), excluded_types=("creature",),
        )
        return {"predicate": query.to_dict()}, None
    if normalized.casefold() == "creatures target player controls":
        return {"predicate":ObjectQuerySpec(zones=("battlefield",),controller="$target.0",types_all=("creature",)).to_dict()},dict(_PLAYER_SET_SCHEMA)
    parsed = fixed_characteristic_battlefield_query_subject(normalized)
    if parsed is None:return None
    relation,query,excluded = parsed
    if relation == 'source_controller':query=replace(query,controller="$controller")
    elif relation == 'source_opponents':query=replace(query,excluded_controllers=("$controller",))
    elif relation != 'any':return None
    if excluded:query=replace(query,exclude_ref="$source")
    if query.keywords_none or not fixed_resolution_characteristic_query_is_closed(query,target_schema=None):return None
    return {"predicate":query.to_dict()},None


def _derived_target_animation(body: str, *, cast_x_available: bool):
    mana_value = _MANA_VALUE_ANIMATION.fullmatch(body)
    x_base = _X_BASE_ANIMATION.fullmatch(body) if cast_x_available else None
    if mana_value is not None:
        target = direct_permanent_target_spec("target noncreature artifact")
        settings = FixedResolutionCharacteristicsSpec(
            card_types=("Artifact", "Creature"), retain_types=True, retain_creature_subtypes=True,
        )
        spec = DerivedResolutionCharacteristicsSpec(settings, RECIPIENT_MANA_VALUE)
    elif x_base is not None:
        from ..query_effect_amount_model import CastXAmountSpec

        parsed = _animation_description(x_base["definition"])
        if parsed is None:
            return None
        colors, subtypes = parsed
        if not colors or not subtypes:
            return None
        target = direct_permanent_target_spec("target creature")
        settings = FixedResolutionCharacteristicsSpec(
            card_types=("Creature",), creature_subtypes=subtypes, colors=colors, retain_types=True,
        )
        spec = DerivedResolutionCharacteristicsSpec(settings, CastXAmountSpec(), int(x_base["offset"] or 0))
    else:
        return None
    assert target is not None
    effect = {"op": CHARACTERISTIC_OPERATION, "schema_version": DERIVED_CHARACTERISTIC_INSTRUCTION_VERSION,
              "characteristics": spec.to_dict(), "card": "$target.0"}
    return ("fixed-resolution-characteristics-derived-base-v1", (effect,), target.to_target_schema(),
            ("cr-611-continuous-effects", PERMANENT_CHARACTERISTIC_MECHANIC, "cr-115-targets"))


_INDEFINITE_SOURCE_ANIMATION = re.compile(
    r"(?P<subject>.+?) becomes a (?P<p>[0-9]{1,2})/(?P<t>[0-9]{1,2}) "
    r"(?P<description>[^.]+?) creature(?: with (?P<abilities>[^.]+?))?"
    r"(?P<retain> in addition to its other types)?", re.I,
)
_RETAINING_ARTIFACT_LAND = re.compile(
    r"(?P<subject>this land) becomes a (?P<p>[0-9]{1,2})/(?P<t>[0-9]{1,2}) "
    r"(?P<description>[a-z]+) artifact creature that['’]s still a land"
    r"(?:\. \(This effect lasts indefinitely\.\))?", re.I,
)
_ADDITIVE_CARD_TYPE = re.compile(
    r"(?P<subject>(?:another )?target .+?) "
    r"(?:gets (?P<power>[+-]\d+)/(?P<toughness>[+-]\d+) and )?"
    r"becomes an? (?P<card_type>[A-Za-z]+) in addition to its other types",
    re.IGNORECASE,
)
_FIXED_PROTECTION_SUFFIX = re.compile(
    r"(?:^|,? and )protection from (?P<color>white|blue|black|red|green)$", re.I,
)


def _indefinite_source_animation(text, *, source_name, source_is_permanent, source_card_types):
    body = text.removesuffix(".")
    artifact_land = _RETAINING_ARTIFACT_LAND.fullmatch(body)
    match = artifact_land or _INDEFINITE_SOURCE_ANIMATION.fullmatch(body)
    if match is None:
        return None
    selected = _subject(match["subject"], source_name=source_name,
        source_is_permanent=source_is_permanent, source_card_types=source_card_types)
    if selected != ({"card": "$source.zone_object"}, None):
        return None
    parsed = _animation_description(match["description"])
    if parsed is None or parsed[0] is not None or not parsed[1]:
        return None
    abilities = "" if artifact_land else (match["abilities"] or "")
    protection = _FIXED_PROTECTION_SUFFIX.search(abilities)
    color = _COLOR_NAMES[protection["color"].casefold()] if protection is not None else None
    if protection is not None:
        abilities = abilities[:protection.start()]
    keywords = _keyword_list(abilities, extended=True) if abilities else ()
    if keywords is None:
        return None
    retain = artifact_land is not None or match["retain"] is not None
    settings = FixedResolutionCharacteristicsSpec(
        card_types=("Artifact", "Creature") if artifact_land else ("Creature",), creature_subtypes=parsed[1],
        retain_types=retain, retain_creature_subtypes=retain,
        keywords=keywords, base_power=int(match["p"]), base_toughness=int(match["t"]))
    spec = IndefiniteSourceAnimationSpec(settings, color)
    effect = {"op": CHARACTERISTIC_OPERATION, "schema_version": INDEFINITE_SOURCE_ANIMATION_VERSION,
        "characteristics": spec.to_dict(), "card": "$source.zone_object"}
    return ("indefinite-source-animation-v1", (effect,), None,
        ("cr-611-continuous-effects", INDEFINITE_SOURCE_ANIMATION_MECHANIC))


def _indefinite_enchantment_form(text, *, source_name, source_is_permanent, source_card_types):
    match = re.fullmatch(r"(?P<subject>.+?) becomes an enchantment\.", text, re.I)
    if match is None:
        return None
    selected = _subject(match["subject"], source_name=source_name,
        source_is_permanent=source_is_permanent, source_card_types=source_card_types)
    if selected != ({"card": "$source.zone_object"}, None):
        return None
    effect = {"op": CHARACTERISTIC_OPERATION, "schema_version": INDEFINITE_ENCHANTMENT_FORM_VERSION,
        "characteristics": {"card_type": "Enchantment"}, "card": "$source.zone_object"}
    return ("indefinite-enchantment-form-v1", (effect,), None,
        ("cr-611-continuous-effects", INDEFINITE_ENCHANTMENT_FORM_MECHANIC))


_TARGET_PLAYER_CREATURE_FORMS = {
    "until end of turn, each creature target player controls loses all abilities and becomes a blue frog "
    "with base power and toughness 1/1.": "blue_frog",
    "until end of turn, creatures target player controls lose all abilities and have base power and toughness 0/2.": "zero_two",
}


def _target_player_creature_overwrite_template(text):
    form = _TARGET_PLAYER_CREATURE_FORMS.get(" ".join(text.casefold().split()))
    if form is None:
        return None
    effect = {
        "op": CHARACTERISTIC_OPERATION,
        "schema_version": TARGET_PLAYER_CREATURE_OVERWRITE_VERSION,
        "predicate": target_player_creature_overwrite_query().to_dict(),
        "characteristics": TargetPlayerCreatureOverwriteSpec(form).to_dict(),
    }
    return ("fixed-target-player-creature-overwrite-v1", (effect,), target_player_creature_overwrite_schema(),
            ("cr-611-continuous-effects", PERMANENT_CHARACTERISTIC_MECHANIC, "cr-115-targets"))


def _targeted_tap_then_ability_loss_template(text):
    normalized = " ".join(text.casefold().split())
    if normalized != "tap target creature an opponent controls. it loses all abilities until end of turn.":
        return None
    effects = (
        {"op": "tap", "card": "$target.0"},
        {"op": CHARACTERISTIC_OPERATION, "schema_version": TARGET_CREATURE_ABILITY_LOSS_VERSION,
         "card": "$target.0", "characteristics": TargetCreatureAbilityLossSpec().to_dict()},
    )
    return ("targeted-tap-then-ability-loss-v1", effects, target_creature_ability_loss_schema(),
            ("tap-and-untap", "cr-611-continuous-effects", PERMANENT_CHARACTERISTIC_MECHANIC, "cr-115-targets"))


def _all_creature_ability_loss_template(text):
    if re.fullmatch(r"All creatures lose all abilities until end of turn[.]", text.strip(), re.I):
        mechanics = ("cr-611-continuous-effects", PERMANENT_CHARACTERISTIC_MECHANIC)
        return "fixed-creature-set-ability-loss-v1", (all_creature_ability_loss_effect(),), None, mechanics
    return None


def _optional_artifact_animation_template(text):
    match = re.fullmatch(r"Until your next turn, up to one (?P<body>target .+)\.",
                         " ".join(text.split()), re.I)
    if match is None or not _MANA_VALUE_ANIMATION.fullmatch(match["body"]):
        return None
    from ..rules.resolution_characteristic_shapes import next_turn_artifact_animation_schema

    _, (effect,), _, mechanics = _derived_target_animation(match["body"], cast_x_available=False)
    return ("optional-artifact-mana-value-animation-next-turn-v1",
            ({**effect, NEXT_TURN_EFFECT_FIELD: True},), next_turn_artifact_animation_schema(), mechanics)


def _untap_then_animate_land_template(text):
    normalized = " ".join(text.casefold().replace("’", "'").split())
    if normalized != (
        "untap target land you control. until your next turn, "
        "it becomes a 5/5 elemental creature with haste. it's still a land."
    ):
        return None
    return (
        "untap-retaining-land-animation-next-turn-v1", next_turn_target_land_animation_effects(),
        next_turn_target_land_animation_schema(),
        NEXT_TURN_TARGET_LAND_ANIMATION_MECHANICS,
    )


def _controlled_creature_cast_x_base_template(text, *, source_is_permanent, cast_x_available):
    from ..native_rules import native

    if (source_is_permanent is not False or not cast_x_available
            or not native.TemporaryInteractionCompiler.controlled_creature_cast_x_base_text(text)):
        return None
    from ..query_effect_amount_model import CastXAmountSpec

    spec = DerivedResolutionCharacteristicsSpec(FixedResolutionCharacteristicsSpec(), CastXAmountSpec())
    effect = {
        "op": CHARACTERISTIC_OPERATION, "schema_version": DERIVED_CHARACTERISTIC_INSTRUCTION_VERSION,
        "characteristics": spec.to_dict(), "predicate": controlled_creature_base_query().to_dict(),
    }
    return ("controlled-creature-cast-x-base-v1", (effect,), None,
            ("cr-611-continuous-effects", PERMANENT_CHARACTERISTIC_MECHANIC))


def other_creature_stats(text, *, entry):
    from ..native_rules import native

    parts = native.TemporaryInteractionCompiler.other_creature_stats(text, entry)
    if parts is None:
        return None
    subtype, power, toughness = parts
    query = ObjectQuerySpec(
        zones=("battlefield",), types_all=("creature",), exclude_ref="$source.zone_object",
        subtypes_all=(subtype,) if subtype else (),
    )
    effect = {"op": "modify_all_matching_permanents_until_end_of_turn",
              "predicate": query.to_dict(), "power": power, "toughness": toughness}
    return ("source-excluded-public-fixed-stats-eot-v1", (effect,), None, ("cr-611-continuous-effects",))


def entry_group_characteristics(binding, body):
    from ..native_rules import native
    from .continuous_templates import controlled_characteristic_until_end_of_turn_effect
    from .optional_effect_templates import FIXED_OPTIONAL_EFFECT_MECHANIC, FixedOptionalEffectTemplate

    if binding.active_zone != "battlefield" or binding.event.value not in {
        "creature.enter", "permanent.enter", "permanent.enter.self",
    }:
        return None
    child = native.TemporaryInteractionCompiler.optional_entry_group(body)
    if not child or not (compiled := controlled_characteristic_until_end_of_turn_effect(child)):
        return None
    template, effects, mechanics = compiled
    optional = FixedOptionalEffectTemplate(template, effects, None, (FIXED_OPTIONAL_EFFECT_MECHANIC, *mechanics))
    return optional.compiled(), False


def _retaining_colored_land_template(form):
    from ..resolution_characteristic_model import (
        ColoredLandAnimationSpec, INDEFINITE_TARGET_LAND_ANIMATION_MECHANIC, INDEFINITE_TARGET_LAND_ANIMATION_VERSION,
    )

    spec = ColoredLandAnimationSpec(form)
    effect = {"op": CHARACTERISTIC_OPERATION, "schema_version": INDEFINITE_TARGET_LAND_ANIMATION_VERSION,
              "card": "$target.0", "characteristics": spec.to_dict()}
    return ("fixed-retaining-colored-land-v1", (effect,), spec.target_schema(), (
        "cr-611-continuous-effects", INDEFINITE_TARGET_LAND_ANIMATION_MECHANIC, "cr-115-targets",
        *(keyword.casefold() for keyword in spec.settings.keywords),
    ))


def fixed_resolution_characteristics_effect_template(
    text: str, *, source_name: str, source_is_permanent: bool | None,
    source_card_types: tuple[str, ...],
    source_attachment_relation: AttachmentReferenceKind | None = None,
    cast_x_available: bool = False,
) -> tuple[str, tuple[Mapping[str, Any], ...], Mapping[str, Any] | None, tuple[str, ...]] | None:
    """Consume one complete fixed end-of-turn instruction, never an open tail."""
    from ..native_rules import native
    from ..rules.attacking_target_ability_loss import MECHANICS, TEMPLATE, instruction, target_schema

    if (source_is_permanent is True and "land" in source_card_types
            and " ".join(text.split()).replace("’", "'").casefold() == (
                "until end of turn, this land becomes an x/x green plant creature with reach, "
                "where x is the greatest mana value among your commanders. it's still a land."
            )):
        from ..resolution_characteristic_model import commander_plant_settings
        spec = DerivedResolutionCharacteristicsSpec(commander_plant_settings(), "greatest_owned_commander_mana_value")
        effect = {"op": CHARACTERISTIC_OPERATION, "schema_version": DERIVED_CHARACTERISTIC_INSTRUCTION_VERSION,
                  "characteristics": spec.to_dict(), "card": "$source.zone_object"}
        return ("fixed-resolution-characteristics-derived-base-v1", (effect,), None,
                ("cr-611-continuous-effects", PERMANENT_CHARACTERISTIC_MECHANIC, "reach"))
    if form := native.retaining_colored_land_form(text):
        return _retaining_colored_land_template(form)
    if native.EntryCharacteristicPlans.attack_suppression_text(text):
        return TEMPLATE, (instruction(),), target_schema(), MECHANICS

    if template := _controlled_creature_cast_x_base_template(
        text, source_is_permanent=source_is_permanent, cast_x_available=cast_x_available,
    ):
        return template

    from ..rules.creature_stat_counter_set import MECHANIC, other_creature_stat_counter_effect

    if native.TemporaryInteractionCompiler.countered_creature_double_strike_text(text):
        from ..object_predicate import PermanentStatePredicateSpec

        query = ObjectQuerySpec(
            zones=("battlefield",), controller="$controller", types_all=("creature",),
            state_predicate=PermanentStatePredicateSpec(minimum_total_counter_count=1),
        )
        effect = {"op": "modify_all_matching_permanents_until_end_of_turn",
                  "predicate": query.to_dict(), "power": 0, "toughness": 0, "keywords": ["Double Strike"]}
        return "controlled-countered-creature-double-strike-v1", (effect,), None, (
            "cr-611-continuous-effects", "double strike",
        )

    if source_is_permanent is True and " ".join(text.split()).casefold() == (
        "until end of turn, creatures you control have base power and toughness x/x, "
        "where x is the number of cards in your hand."
    ):
        from ..rules.controller_hand_base_stats import instruction

        return ("fixed-controller-hand-base-stats-v1", (instruction(),), None, ("cr-611-continuous-effects",))

    if source_is_permanent is True and " ".join(text.split()).casefold() == (
        "other creatures you control get +2/+2 until end of turn. put an indestructible counter on each of them."
    ):
        return MECHANIC + "-v1", (other_creature_stat_counter_effect(),), None, (MECHANIC,)
    form = native.counted_land_animation_form(text) if source_is_permanent is True else None
    if form is not None:
        target = direct_permanent_target_spec("target land you control")
        spec = CountedTargetLandAnimationSpec(gates=form == "gates")
        return ("counted-controlled-land-animation-v1", (spec.effect(),), target.to_target_schema(),
                ("cr-611-continuous-effects", PERMANENT_CHARACTERISTIC_MECHANIC, "cr-115-targets",
                 *(keyword.casefold() for keyword in spec.keywords)))
    return _fixed_characteristic_modifiers(
        text,
        source_name=source_name,
        source_is_permanent=source_is_permanent,
        source_card_types=source_card_types,
        source_attachment_relation=source_attachment_relation,
        cast_x_available=cast_x_available,
    )


def _fixed_characteristic_modifiers(
    text: str, *, source_name: str, source_is_permanent: bool | None,
    source_card_types: tuple[str, ...],
    source_attachment_relation: AttachmentReferenceKind | None = None,
    cast_x_available: bool = False,
) -> tuple[str, tuple[Mapping[str, Any], ...], Mapping[str, Any] | None, tuple[str, ...]] | None:
    from ..native_rules import native
    from ..rules.loyalty_land_animation import loyalty_land_animation_template

    if native.TemporaryInteractionCompiler.controlled_blue_artifact_addition_text(text):
        target = direct_permanent_target_spec("target creature you control")
        spec = FixedResolutionCardTypeAdditionSpec(
            "Artifact", ContinuousEffectDuration.UNTIL_END_OF_TURN, added_color="U",
        )
        effect = {
            "op": CHARACTERISTIC_OPERATION, "schema_version": TARGET_CARD_TYPE_COLOR_ADDITION_VERSION,
            "card": "$target.0", "characteristics": spec.to_dict(),
        }
        return "fixed-target-blue-artifact-addition-v1", (effect,), target.to_target_schema(), (
            "cr-611-continuous-effects", "cr-115-targets", TARGET_CARD_TYPE_ADDITION_MECHANIC,
        )

    if fixed_form := (_all_creature_ability_loss_template(text)
                      or _target_player_creature_overwrite_template(text) or _targeted_tap_then_ability_loss_template(text)
                      or loyalty_land_animation_template(text)
                      or _untap_then_animate_land_template(text) or _optional_artifact_animation_template(text)):
        return fixed_form
    if source_is_permanent is True and (other := other_creature_stats(text, entry=False) or other_creature_stats(text, entry=True)):
        return other
    from ..native_rules import native

    if native.TemporaryInteractionCompiler.avatar_four_keyword_result_text(text):
        target = direct_permanent_target_spec("target creature you control")
        spec = FixedResolutionSubtypeGrantSpec(
            "Avatar", AVATAR_GRANTED_KEYWORDS, schema_version=AVATAR_KEYWORD_GRANT_VERSION,
        )
        result = {"op": CHARACTERISTIC_OPERATION, "schema_version": SUBTYPE_GRANT_INSTRUCTION_VERSION,
                  "card": "$target.0", "characteristics": spec.to_dict()}
        mechanics = ("cr-611-continuous-effects", "cr-115-targets", PERMANENT_CHARACTERISTIC_MECHANIC,
                     *(keyword.casefold() for keyword in AVATAR_GRANTED_KEYWORDS))
        return "fixed-controlled-avatar-keyword-grant-v1", (result,), target.to_target_schema(), mechanics
    if result := _chosen_creature_type_result_template(text):
        return result
    chosen = _chosen_subtype_template(text, source_is_permanent=source_is_permanent,
                                     source_attachment_relation=source_attachment_relation)
    if chosen is not None:
        return chosen
    from .fixed_stat_multipliers import fixed_stat_multiplier_effect_template
    multiplier = fixed_stat_multiplier_effect_template(text, source_name=source_name,
        source_is_permanent=source_is_permanent, source_card_types=source_card_types,
        source_attachment_relation=source_attachment_relation)
    if multiplier is not None:
        return multiplier
    from .power_toughness_switch import power_toughness_switch_effect_template
    switch = power_toughness_switch_effect_template(text, source_name=source_name,
        source_is_permanent=source_is_permanent, source_card_types=source_card_types)
    if switch is not None:
        return switch
    normalized = text.strip()
    type_addition = _additive_card_type_template(normalized)
    if type_addition is not None:
        return type_addition
    if any(value in normalized.casefold() for value in ('"','where',' if ',' when ','copy')):
        return None
    if "all creature types" in normalized.casefold() and not re.fullmatch(
        r"This land becomes a \d+/\d+ creature with (?:.+? and )?all creature types "
        r"until end of turn\. It's still a land\.",
        normalized, re.I,
    ):
        return None
    prefix = re.fullmatch(r"Until end of turn, (?P<body>.+)",normalized,re.I)
    if prefix is not None:body=prefix['body']
    else:
        suffix=re.fullmatch(r"(?P<body>.+?) until end of turn(?P<rider>\. (?:It's|They're) still (?:a land|lands|a planeswalker|planeswalkers)\.)?\.?",normalized,re.I)
        if suffix is None:
            return _indefinite_enchantment_form(normalized, source_name=source_name,
                source_is_permanent=source_is_permanent, source_card_types=source_card_types) or _indefinite_source_animation(
                    normalized, source_name=source_name, source_is_permanent=source_is_permanent,
                    source_card_types=source_card_types)
        body=suffix['body']+(suffix['rider'] or '')
    body=body.rstrip('.')
    if subject := native.single_base_power_subject(body):
        from ..resolution_characteristic_model import ZeroBasePowerSpec

        target = direct_permanent_target_spec(subject)
        if target is None:
            return None
        effect = {"op": CHARACTERISTIC_OPERATION, "schema_version": 2, "card": "$target.0",
                  "characteristics": ZeroBasePowerSpec().to_dict()}
        return ("fixed-resolution-characteristics-v2", (effect,), target.to_target_schema(),
                ("cr-611-continuous-effects", PERMANENT_CHARACTERISTIC_MECHANIC, "cr-115-targets"))
    derived = _derived_target_animation(body, cast_x_available=cast_x_available)
    if derived is not None:
        return derived
    subtype = _additive_subtype_result(body)
    if subtype is not None:
        return subtype
    retains=False
    if re.search(r"(?:\. (?:It's|They're) still (?:a land|lands|a planeswalker|planeswalkers)| that's still a (?:land|planeswalker))$",body,re.I):
        retains=True
        body=re.sub(r"(?:\. (?:It's|They're) still (?:a land|lands|a planeswalker|planeswalkers)| that's still a (?:land|planeswalker))$",'',body,flags=re.I)
    if re.search(r" in addition to (?:its|their) other types$",body,re.I):
        retains=True
        body=re.sub(r" in addition to (?:its|their) other types$",'',body,flags=re.I)
    removes=False
    remove_prefix=re.fullmatch(r"(?P<subject>.+?) loses all abilities and (?P<body>.+)",body,re.I)
    if remove_prefix is not None:
        removes=True;body=remove_prefix['subject']+' '+remove_prefix['body']
    removal_tail=re.search(r", loses all abilities, and gains (?P<keywords>.+)$",body,re.I)
    if removal_tail is not None:
        removes=True;body=body[:removal_tail.start()]+' and gains '+removal_tail['keywords']
    base=_BASE.fullmatch(body)
    animation=_ANIMATE.fullmatch(body) if base is None else None
    if base is None and animation is None:return None
    return _compile_base_stats_and_animation(animation, base, removes, retains, source_card_types, source_is_permanent, source_name)


def _compile_base_stats_and_animation(animation, base, removes, retains, source_card_types, source_is_permanent, source_name):
    match=base or animation
    assert match is not None
    from ..native_rules import native

    subject = match["subject"]
    if base is not None and native.source_excluded_base_subject(subject):
        if source_is_permanent is not True or "creature" not in source_card_types:
            return None
        subject = "another target creature"
    selected=_subject(subject,source_name=source_name,source_is_permanent=source_is_permanent,source_card_types=source_card_types)
    if selected is None:return None
    selection,schema=selected
    keywords=()
    if base is not None:
        creature_subject = (
            selection.get("card") == "$source.zone_object"
            and "creature" in source_card_types
        ) or (
            schema is not None and schema.get("types_any") == ["creature"]
        ) or (
            "predicate" in selection
            and "creature" in selection["predicate"]["types_all"]
        )
        if not creature_subject:
            return None
        tail=base['tail'].strip()
        if tail:
            keyword_match=re.fullmatch(r"and gains? (?P<keywords>.+)",tail,re.I)
            if keyword_match is None:return None
            keywords=_keyword_list(keyword_match['keywords'],extended=True)
            if keywords is None:return None
        if retains:return None
        spec=FixedResolutionCharacteristicsSpec(remove_all_abilities=removes,keywords=keywords,base_power=int(base['p']),base_toughness=int(base['t']))
    else:
        assert animation is not None
        description=(animation['description'] or animation['base_description']).strip()
        tail=animation['tail'].strip()
        description=(description+' '+tail).strip()
        all_types_match = (
            re.fullmatch(r"creature with (?:(?P<kw>.+?) and )?all creature types", description, re.I)
            if retains else None
        )
        all_types = all_types_match is not None
        if all_types_match is not None:
            description = f"creature with {all_types_match['kw']}" if all_types_match["kw"] else "creature"
        keyword_tail=re.search(r" (?:with|and gains?) (?P<keywords>.+)$",description,re.I)
        if keyword_tail is not None:
            keywords=_keyword_list(keyword_tail['keywords'],extended=True)
            if keywords is None:return None
            description=description[:keyword_tail.start()]
        is_creature=bool(re.search(r"(?:^| )creatures?$",description,re.I))
        artifact = bool(re.search(r"(?:^| )artifact creatures?$", description, re.I))
        description = re.sub(r"(?:^| )artifact creatures?$", "", description, flags=re.I)
        description=re.sub(r"(?:^| )creatures?$",'',description,flags=re.I)
        parsed=_animation_description(description)
        if parsed is None:return None
        colors,subtypes=parsed
        if all_types:
            from ..creature_subtypes import CREATURE_SUBTYPES

            subtypes = tuple(value.title() for value in sorted(CREATURE_SUBTYPES))
        if not is_creature and not subtypes:
            return None
        spec=FixedResolutionCharacteristicsSpec(card_types=(('Artifact','Creature') if artifact else ('Creature',)),creature_subtypes=subtypes or None,
            colors=colors,retain_types=retains or artifact,retain_creature_subtypes=retains,
            remove_all_abilities=removes,keywords=keywords,base_power=int(animation['p'] or animation['bp']),base_toughness=int(animation['t'] or animation['bt']))
    mechanics=('cr-611-continuous-effects',PERMANENT_CHARACTERISTIC_MECHANIC,*(keyword.casefold() for keyword in keywords),*(('cr-115-targets',) if schema is not None else ()))
    return ('fixed-resolution-characteristics-v2',({'op':CHARACTERISTIC_OPERATION,'schema_version':2,'characteristics':spec.to_dict(),**selection},),schema,mechanics)


def _additive_card_type_template(text):
    if not text.endswith("."):
        return None
    text = text.removesuffix(".")
    start = "Until end of turn, "
    end = " until end of turn"
    if text.casefold().startswith(start.casefold()):
        body = text[len(start):]
        duration = ContinuousEffectDuration.UNTIL_END_OF_TURN
    elif text.casefold().endswith(end):
        body = text[:-len(end)]
        duration = ContinuousEffectDuration.UNTIL_END_OF_TURN
    else:
        body = text
        duration = ContinuousEffectDuration.ZONE_OBJECT
    match = _ADDITIVE_CARD_TYPE.fullmatch(body)
    if match is None:
        return None
    target = direct_permanent_target_spec(match["subject"])
    if target is None:
        return None
    try:
        spec = FixedResolutionCardTypeAdditionSpec(
            match["card_type"].title(), duration, int(match["power"] or 0), int(match["toughness"] or 0),
        )
    except ValueError:
        return None
    if match["power"] is not None and not (spec.power or spec.toughness):
        return None
    effect = {"op": CHARACTERISTIC_OPERATION, "schema_version": TARGET_CARD_TYPE_ADDITION_VERSION,
              "card": "$target.0", "characteristics": spec.to_dict()}
    return ("fixed-target-card-type-addition-v1", (effect,), target.to_target_schema(),
            ("cr-611-continuous-effects", "cr-115-targets", TARGET_CARD_TYPE_ADDITION_MECHANIC))


_ADDITIVE_SUBTYPE = re.compile(
    r"(?P<subject>(?:another )?target .+?) (?:gains? (?P<before>.+?) and )?"
    r"becomes an? (?P<subtype>.+?) in addition to its other types"
    r"(?: and gains? (?P<after>.+))?",
    re.IGNORECASE,
)


_BASE_AND_ADDITIVE_SUBTYPE = re.compile(
    r"each (?P<required>.+?) creature you control has base power and toughness (?P<p>[0-9]+)/(?P<t>[0-9]+)"
    r" and becomes an? (?P<added>.+?) in addition to its other creature types",
    re.IGNORECASE,
)


def _base_and_additive_subtype_result(match):
    required = canonical_creature_subtype(match["required"])
    added = canonical_creature_subtype(match["added"])
    if required is None or added is None:
        return None
    spec = FixedResolutionSubtypeGrantSpec(
        added.title(), base_power_toughness=(int(match["p"]), int(match["t"])),
    )
    effect = {"op": CHARACTERISTIC_OPERATION, "schema_version": SUBTYPE_GRANT_INSTRUCTION_VERSION,
              "predicate": controlled_subtype_creature_query(required).to_dict(), "characteristics": spec.to_dict()}
    return ("fixed-base-and-additive-subtype-v1", (effect,), None,
            (PERMANENT_CHARACTERISTIC_MECHANIC, "cr-611-continuous-effects"))


def _additive_subtype_result(body: str):
    if match := _BASE_AND_ADDITIVE_SUBTYPE.fullmatch(body):
        return _base_and_additive_subtype_result(match)
    match = _ADDITIVE_SUBTYPE.fullmatch(body)
    if match is None or (match["before"] is not None and match["after"] is not None):
        return None
    target = direct_permanent_target_spec(match["subject"])
    subtype = canonical_creature_subtype(match["subtype"])
    if target is None or subtype is None:
        return None
    schema = target.to_target_schema()
    if schema.get("types_any") != ["creature"] and "creature" not in schema.get("types_all", ()):
        return None
    raw_keywords = match["before"] or match["after"]
    keywords = _keyword_list(raw_keywords, extended=True) if raw_keywords is not None else ()
    if keywords is None:
        return None
    try:
        spec = FixedResolutionSubtypeGrantSpec(subtype.title(), keywords)
    except ValueError:
        return None
    effect = {"op": CHARACTERISTIC_OPERATION, "schema_version": SUBTYPE_GRANT_INSTRUCTION_VERSION, "card": "$target.0",
              "characteristics": spec.to_dict()}
    return (
        "fixed-resolution-subtype-grant-v12", (effect,), schema,
        (PERMANENT_CHARACTERISTIC_MECHANIC, "cr-611-continuous-effects", "cr-115-targets",
         *(keyword.casefold() for keyword in keywords)),
    )
