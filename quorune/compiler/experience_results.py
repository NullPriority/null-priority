"""Source-spanned optional discard experience and ordinary experience modifiers."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.experience_results import (
    EXPERIENCE_ATTACK_TEMPLATE, EXPERIENCE_MECHANIC, EXPERIENCE_PUMP_TEMPLATE,
    experience_attack_condition, experience_attack_dependencies, experience_attack_effects, experience_pump_effect,
    EXPERIENCE_DRAW_DAMAGE_MECHANIC, EXPERIENCE_DRAW_DAMAGE_TEMPLATE, experience_draw_damage_effects,
)
from ..rules.source_references import SourceReferenceSpec
from . import regex_working_set as re
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


def experience_attack_node(*, node_id, line, material_line, span, source_name,
                           capability_registry, capability_profile, residuals):
    names = SourceReferenceSpec(source_name).regex_pattern
    if not re.fullmatch(
        rf"Whenever (?:{names}|this creature) attacks, you may discard a card\. Then you get "
        r"an experience counter for each player who discarded a card this turn\.",
        " ".join(material_line.split()), re.I,
    ):
        return None
    gate = explicit_capabilities_gate(
        experience_attack_dependencies(), capability_registry=capability_registry, capability_profile=capability_profile,
    )
    blocked = (append_residual(residuals, kind="dependency_contract", text=line, span=span,
                               reason="Attack experience requires its completed discard choice and current history authority",
                               blockers=gate.blockers),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, event="creature.attacks",
        active_zone="battlefield", event_condition=experience_attack_condition(), effects=experience_attack_effects(),
        lowerable=True, exact=not blocked, template_id=EXPERIENCE_ATTACK_TEMPLATE, residual_ids=blocked,
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,), mechanics=(EXPERIENCE_MECHANIC, "cr-122-counters"),
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None, capability_fingerprint=closure.fingerprint if closure else None,
    )


def experience_draw_damage_template(body, source_name):
    names = SourceReferenceSpec(source_name).regex_pattern
    match = re.fullmatch(
        rf"Draw a card for each experience counter you have, then discard a card\. "
        rf"(?:{names}|this creature|this permanent) deals (?P<damage>[1-9][0-9]*) damage to each opponent\.",
        " ".join(body.split()), re.I,
    )
    if match is None:
        return None
    return (EXPERIENCE_DRAW_DAMAGE_TEMPLATE, experience_draw_damage_effects(int(match["damage"])),
            None, (EXPERIENCE_DRAW_DAMAGE_MECHANIC,))


def experience_pump_template(body, source_name):
    names = SourceReferenceSpec(source_name).regex_pattern
    if not re.fullmatch(
        rf"Until end of turn, (?:{names}|this creature) gets \+1/\+1 for each experience counter you have and gains menace\.",
        " ".join(body.split()), re.I,
    ):
        return None
    return EXPERIENCE_PUMP_TEMPLATE, (experience_pump_effect(),), None, (EXPERIENCE_MECHANIC,)



def experience_graveyard_return_template(binding, body):
    from ..rules.additional_end_step import controller_end_step_condition
    from ..rules.experience_results import (
        EXPERIENCE_GRAVEYARD_TEMPLATE, experience_graveyard_effect, experience_graveyard_target_schema,
    )
    from .reanimation_templates import FIXED_TARGET_REANIMATION_MECHANIC

    if (
        (binding.event.value, binding.active_zone, binding.variant) != ("step.begin", "battlefield", "your end step")
        or binding.event_condition != controller_end_step_condition() or body != binding.body
        or " ".join(body.casefold().replace("’", "'").split()) != (
            "choose target creature card in your graveyard. if that card's mana value is less than or equal to "
            "the number of experience counters you have, return it to the battlefield. otherwise, put it into your hand."
        )
    ):
        return None
    return (EXPERIENCE_GRAVEYARD_TEMPLATE, (experience_graveyard_effect(),), experience_graveyard_target_schema(),
            (FIXED_TARGET_REANIMATION_MECHANIC, "cr-115-targets"))


def experience_scheduled_trigger_template(binding, body):
    from ..replacement.immutable import FrozenMap
    from ..rules.experience_scheduled_results import (
        COUNTER_MECHANIC, COUNTER_TEMPLATE, TOKEN_MECHANIC, TOKEN_TEMPLATE,
        experience_step_condition, experience_target_counter_effect, experience_target_counter_schema,
        experience_token_effect,
    )
    from .token_templates import fixed_token_creation_effect_template

    if (binding.event.value, binding.active_zone) != ("step.begin", "battlefield") or body != binding.body:
        return None
    normalized = " ".join(body.split())
    if (binding.variant == "your upkeep"
            and FrozenMap(binding.event_condition or {}) == FrozenMap(experience_step_condition("upkeep"))):
        match = re.fullmatch(
            r"Create (?P<token>an? [^.]+ creature token) for each experience counter you have\.",
            normalized, re.I,
        )
        token = fixed_token_creation_effect_template(f"Create {match['token']}.") if match else None
        if token is not None and token.target_schema is None and token.effect.get("quantity") == 1:
            return (TOKEN_TEMPLATE, (experience_token_effect(token.effect),), None, (*token.mechanics, TOKEN_MECHANIC))
    if (binding.variant == "your end step"
            and FrozenMap(binding.event_condition or {}) == FrozenMap(experience_step_condition("end_step"))
            and normalized.casefold() == ("put a number of +1/+1 counters on target creature equal to the number "
                                          "of experience counters you have.")):
        return (COUNTER_TEMPLATE, (experience_target_counter_effect(),), experience_target_counter_schema(),
                ("cr-122-counters", "cr-115-targets", COUNTER_MECHANIC))
    return None


def subtype_attack_death_experience_binding(line):
    from ..creature_subtypes import canonical_creature_subtype, canonical_creature_subtype_surface
    from ..rules.experience_attack_death import (
        ATTACK_EVENT, DEPENDENCIES, TEMPLATE, VARIANT, subtype_attack_death_experience_condition,
    )
    from .fixed_public_event_trigger_bindings import _spec

    match = re.fullmatch(
        r"Whenever you attack with one or more (?P<attack>.+?) and whenever an? (?P<death>.+?) dies, "
        r"(?P<body>you get an experience counter\.)", line, re.I,
    )
    if match is None:
        return None
    subtype = canonical_creature_subtype(match["death"])
    if subtype is None or canonical_creature_subtype_surface(match["attack"]) != subtype:
        return None
    return _spec(
        ATTACK_EVENT, VARIANT, match["body"], TEMPLATE, "trigger-event-normalized-public-action",
        condition=subtype_attack_death_experience_condition(subtype), capabilities=DEPENDENCIES,
    )
