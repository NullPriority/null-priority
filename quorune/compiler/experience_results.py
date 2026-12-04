"""Source-spanned optional discard experience and ordinary experience modifiers."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.experience_results import (
    EXPERIENCE_ATTACK_TEMPLATE, EXPERIENCE_MECHANIC, EXPERIENCE_PUMP_TEMPLATE,
    experience_attack_condition, experience_attack_dependencies, experience_attack_effects, experience_pump_effect,
)
from ..rules.source_references import SourceReferenceSpec
from . import regex_working_set as re
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


def experience_static_modifier(text, *, source_name):
    from ..semantic_runtime.experience_characteristics import (
        ExperienceCharacteristicsHandler, SELF, TEAM, experience_static_descriptor,
    )

    subject = SourceReferenceSpec(source_name).regex_pattern
    normalized = " ".join(text.split())
    if re.fullmatch(
        rf"(?:{subject}|this creature) gets \+1/\+1 for each experience counter you have\.", normalized, re.I,
    ):
        scope = SELF
    elif re.fullmatch(r"Creatures you control get \+1/\+0 for each experience counter you have\.", normalized, re.I):
        scope = TEAM
    else:
        return None
    return "controller-experience-static-modifier-v1", experience_static_descriptor(scope), (
        ExperienceCharacteristicsHandler().capability_dependencies
    )


def experience_defined_token_activation(ability, text, *, public_timing):
    from ..creature_subtypes import canonical_creature_subtype
    from ..fixed_token_production import FIXED_TOKEN_PRODUCTION_MECHANIC_ID, TYPED_TOKEN_ABILITY_MECHANIC_ID
    from ..rules.experience_results import experience_defined_token

    if (public_timing is not None or ability.cost_text != "{1}{W}{B}" or ability.zones != ("battlefield",)
            or ability.mana_ability or ability.sorcery_speed or ability.activation_conditions):
        return None
    parsed = re.fullmatch(
        r"Create a white and black (?P<subtype>[A-Za-z'-]+) enchantment creature token\. "
        r"It has \"This creature['’]s power and toughness are each equal to the number of experience counters you have\.\"",
        " ".join(text.split()), re.I,
    )
    if parsed is None or (subtype := canonical_creature_subtype(parsed["subtype"])) is None:
        return None
    return ("create-experience-defined-enchantment-creature-token-v1", (experience_defined_token(subtype.title()),),
            None, ("cr-111-tokens", FIXED_TOKEN_PRODUCTION_MECHANIC_ID, TYPED_TOKEN_ABILITY_MECHANIC_ID))


def experience_watched_death_activation(ability, text, *, source_name, public_timing):
    from ..rules.experience_target_death import DAMAGE, INSTRUCTION, MECHANIC, TARGET

    source = SourceReferenceSpec(source_name).regex_pattern
    body = " ".join(text.replace("’", "'").split())
    if (public_timing is not None or ability.cost_text != "{T}" or ability.mana_ability
            or ability.zones != ("battlefield",) or ability.sorcery_speed or ability.activation_conditions
            or re.fullmatch(
                rf"(?:{source}|this creature) deals 1 damage to target creature you don't control\. "
                r"When that creature dies this turn, you get an experience counter\.", body, re.I,
            ) is None):
        return None
    from ..replacement.immutable import thaw_value

    return ("damage-creature-then-watch-death-for-player-experience-v1",
            (thaw_value(DAMAGE), thaw_value(INSTRUCTION)), thaw_value(TARGET),
            (MECHANIC, "cr-115-targets", "cr-120-damage", "cr-122-counters"))


def experience_watched_death_gate(**scope):
    from ..rules.experience_target_death import CAPABILITY, node_dependencies, uses_experience_death_schedule
    from .dependency_gate import DependencyGate

    if not any(uses_experience_death_schedule(effect) for effect in scope["effects"]):
        return None
    needs = node_dependencies(**{
        field: scope[field] for field in ("effects", "target_schema", "cost_schema", "active_zone")
    })
    if not needs:
        return DependencyGate(blockers=(f"capability:{CAPABILITY}",))
    return explicit_capabilities_gate(
        needs, capability_registry=scope["capability_registry"], capability_profile=scope["capability_profile"],
    )


def experience_cast_trigger_node(*, node_id, line, material_line, span,
                                 capability_registry, capability_profile, residuals):
    from ..replacement.immutable import thaw_value
    from ..rules.experience_casts import CONDITION, DEPENDENCIES, RESULT, TEMPLATE

    if re.fullmatch(
        r"Whenever you cast an instant or sorcery spell with mana value greater than "
        r"the number of experience counters you have, you get an experience counter\.",
        " ".join(material_line.split()), re.I,
    ) is None:
        return None
    gate = explicit_capabilities_gate(
        DEPENDENCIES, capability_registry=capability_registry, capability_profile=capability_profile,
    )
    blocked = (append_residual(residuals, kind="dependency_contract", text=line, span=span,
                               reason="The cast threshold requires its original experience and cast facts",
                               blockers=gate.blockers),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span,
        event="spell.cast", active_zone="battlefield", event_condition=thaw_value(CONDITION),
        effects=(thaw_value(RESULT),), lowerable=True, exact=not blocked,
        template_id=TEMPLATE, residual_ids=blocked, runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        mechanics=("cr-122-counters", "cr-603-handling-triggered-abilities"),
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None, capability_fingerprint=closure.fingerprint if closure else None,
    )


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
