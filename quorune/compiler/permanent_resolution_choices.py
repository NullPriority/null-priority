"""Lower closed resolution-time choices without announcing targets."""

from ..counter_placement_targets import (
    controlled_creature_menace_counter_choice_effect,
    controlled_creature_shield_counter_choice_effect,
    controlled_creature_vigilance_counter_choice_effect,
)
from ..rules.permanent_resolution_choices import (
    COUNTER_KEYWORDS_MECHANICS, TYPE_DESTRUCTION_MECHANICS,
    CONTROLLED_CREATURE_PROTECTION_MECHANICS, controlled_creature_protection_choice,
    controlled_counter_keywords_choice, permanent_type_destruction_choice,
    SPARE_PERMANENT_MECHANICS, spare_permanent_destruction_choice, token_then_vigilance_counter_dependencies,
)
from . import regex_working_set as re
from ..native_rules import native
native_spare_destruction_text = native.native_spare_destruction_text
from .fixed_effect_clause_sequences import FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC
from .token_templates import fixed_token_creation_effect_template


_TOKEN_THEN_VIGILANCE = re.compile(
    r"(?P<creation>Create .+? creature token), then put a vigilance counter on a creature you control\.",
    re.IGNORECASE,
)


def permanent_resolution_choice_template(text):
    if match := _TOKEN_THEN_VIGILANCE.fullmatch(text.strip()):
        token = fixed_token_creation_effect_template(match["creation"] + ".")
        if token is None or token.target_schema is not None:
            return None
        effects = (token.effect, controlled_creature_vigilance_counter_choice_effect())
        mechanics = (*token.mechanics, "cr-122-counters", "vigilance", FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC)
        if token_then_vigilance_counter_dependencies(effects, None, mechanics, None):
            return "fixed-token-then-vigilance-counter-choice-v1", effects, None, mechanics
        return None
    normalized = " ".join(text.casefold().split())
    if normalized.startswith("you may put two +1/+1 counters"):
        from ..native_rules import native
        native_optional_counter_then_stats = native.native_optional_counter_then_stats
        from ..rules.permanent_resolution_choices import optional_counter_then_stats

        if native_optional_counter_then_stats(normalized):
            return ("optional-controlled-counter-then-fixed-stats-v1", optional_counter_then_stats(),
                    None, ("cr-122-counters", "cr-611-continuous-effects", FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC))
    if normalized == "destroy target creature. put a menace counter on a creature you control.":
        from .destruction_templates import targeted_destruction_effect_template

        destroy = targeted_destruction_effect_template("Destroy target creature.")
        if destroy is None:
            return None
        effects = (*destroy.effects, controlled_creature_menace_counter_choice_effect())
        mechanics = (*destroy.mechanics, "cr-122-counters", "menace", FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC)
        return "fixed-destroy-then-menace-counter-choice-v1", effects, destroy.target_schema, mechanics
    if normalized.startswith("put a shield counter "):
        from ..native_rules import native
        native_controlled_creature_shield_counter_text = native.native_controlled_creature_shield_counter_text

        if native_controlled_creature_shield_counter_text(normalized):
            return ("fixed-controlled-creature-shield-counter-choice-v6",
                    (controlled_creature_shield_counter_choice_effect(),), None, ("cr-122-counters",))
    if normalized == "choose a creature you control. it gains indestructible until end of turn.":
        return ("fixed-controlled-creature-indestructible-choice-v1",
                (controlled_creature_protection_choice(),), None, CONTROLLED_CREATURE_PROTECTION_MECHANICS)
    if normalized == (
        "put a +1/+1 counter on a creature you control. "
        "it gains vigilance and trample until end of turn."
    ):
        return "fixed-controlled-counter-keywords-v1", (controlled_counter_keywords_choice(),), None, COUNTER_KEYWORDS_MECHANICS
    if normalized == "choose artifact or enchantment. destroy all permanents of the chosen type.":
        return "fixed-chosen-permanent-type-destruction-v1", (permanent_type_destruction_choice(),), None, TYPE_DESTRUCTION_MECHANICS
    if version := native_spare_destruction_text(normalized):
        template = "fixed-spare-permanent-then-destroy-v1" if version == 1 else "fixed-spare-optional-creature-destroy-rest-v2"
        return template, (spare_permanent_destruction_choice(version),), None, SPARE_PERMANENT_MECHANICS
    return None
