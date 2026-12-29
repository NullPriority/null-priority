from __future__ import annotations

"""Complete source-spanned production for commander-cast-scaled spell copies."""

from . import regex_working_set as re
from ..ability_fragments import SpellCastKeywordTriggerKind, SpellCastKeywordTriggerSpec, ability_fragment_to_dict
from ..commander_cast_count_model import COMMANDER_CAST_COUNT_CAPABILITY
from ..semantic_runtime.commander_cast_copies import COMMANDER_CAST_COPY_CAPABILITY, COMMANDER_CAST_COPY_HANDLER
from .static_runtime_nodes import runtime_handler_node
from .descriptor_template_common import descriptor_envelope


def commander_cast_copy_node(*, node_id, line, material_line, span,
                            capability_registry, capability_profile, residuals):
    match = re.fullmatch(r"When you cast this spell, copy it for each time you['’]ve cast "
        r"your commander from the command zone this game\."
        r"(?P<retarget> You may choose new targets for the copies\.)?", material_line.strip(), re.I)
    if match is None:
        return None
    kind = (SpellCastKeywordTriggerKind.COMMANDER_CAST_COPY_NEW_TARGETS if match['retarget']
        else SpellCastKeywordTriggerKind.COMMANDER_CAST_COPY)
    descriptor = descriptor_envelope(COMMANDER_CAST_COPY_HANDLER, 'spell.cast', fragment=ability_fragment_to_dict(SpellCastKeywordTriggerSpec(kind)))
    return runtime_handler_node(node_id=node_id, line=line, span=span,
        compiled=('commander-cast-scaled-spell-copy-v1', descriptor,
            (COMMANDER_CAST_COPY_CAPABILITY, COMMANDER_CAST_COUNT_CAPABILITY)),
        kind='triggered_ability', event='spell.cast', active_zone='stack',
        runtime_coverage=('typed_commander_cast_copy_resolution',),
        dependency_reason='Commander-cast spell copies need a resolution-time public count and immutable copy template',
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals)

def counter_kinds_cast_copy_node(*, node_id, line, material_line, span,
                                 capability_registry, capability_profile, residuals,
                                 printed_card_types=()):
    if not re.fullmatch(
        r"When you cast this spell, copy it for each kind of counter among permanents you control\."
        r" You may choose new targets for the copies\.",
        " ".join(material_line.split()), re.I,
    ):
        return None
    types = {value.casefold() for value in printed_card_types}
    if types == {"land"}:
        return None
    from ..rules.all_kind_counter_shapes import (
        COUNTER_KINDS_CAST_COPY_DEPENDENCIES,
        COUNTER_KINDS_CAST_COPY_MECHANIC,
        COUNTER_KINDS_CAST_COPY_TEMPLATE_ID,
        counter_kinds_cast_copy_condition,
        counter_kinds_cast_copy_instruction,
    )
    from .gated_node import build_gated_triggered_node

    return build_gated_triggered_node(
        node_id=node_id,
        line=line,
        span=span,
        dependencies=COUNTER_KINDS_CAST_COPY_DEPENDENCIES,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
        event="spell.cast",
        reason="Counter-kind cast copies require distinct positive counter kinds at resolution and canonical cast-spell copies",
        template_id=COUNTER_KINDS_CAST_COPY_TEMPLATE_ID,
        effects=(counter_kinds_cast_copy_instruction(),),
        active_zone="stack",
        event_condition=counter_kinds_cast_copy_condition(),
        mechanics=(
            COUNTER_KINDS_CAST_COPY_MECHANIC,
            "cr-707-copying-objects",
            "cr-115-targets",
            "trigger-event-normalized-spell-cast",
            "cr-603-handling-triggered-abilities",
        ),
    )


def cast_source_copy_node(*, printed_card_types, source_name, **scope):
    """Lower the exact cast-origin copy production proved by the source line."""
    for compiler in (_attacking_source_cast_copy_node, _fixed_source_target_copy_node, _creature_set_spell_copy_node):
        node = compiler(source_name=source_name, **scope)
        if node is not None:
            return node
    for compiler in (_paid_cast_spell_copy_node, _direct_cast_token_node, _cast_target_token_node, _single_controlled_creature_spell_copy_node, counter_kinds_cast_copy_node):
        node = compiler(printed_card_types=printed_card_types, **scope)
        if node is not None:
            return node
    return _permanent_subtype_cast_copy_node(**scope) or commander_cast_copy_node(**scope)


def _permanent_subtype_cast_copy_node(*, node_id, line, material_line, span,
                                     capability_registry, capability_profile, residuals):
    from ..native_rules import native
    from ..event_spell_copy_model import EVENT_SPELL_COPY_MECHANIC, event_spell_copy_effect
    from ..rules.event_spell_copy import (
        PERMANENT_SUBTYPE_CAST_COPY_COVERAGE, permanent_subtype_cast_copy_condition,
        permanent_subtype_cast_copy_dependencies,
    )

    if not native.OutcomeTemplates.faerie_or_wizard_permanent_cast_copy_text(" ".join(material_line.split())):
        return None
    return _cast_copy_trigger_node(
        node_id=node_id, line=line, span=span, condition=permanent_subtype_cast_copy_condition(),
        effect=event_spell_copy_effect(retain_targets_only=True), active_zone="battlefield",
        template_id="controller-faerie-or-wizard-permanent-spell-copy-v1",
        dependencies=permanent_subtype_cast_copy_dependencies,
        dependency_reason="Permanent spell copies require the original cast and qualifying card type and subtype",
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        coverage=(PERMANENT_SUBTYPE_CAST_COPY_COVERAGE,),
        mechanics=(EVENT_SPELL_COPY_MECHANIC, "cr-707-copying-objects",
                   "trigger-event-normalized-spell-cast", "cr-603-handling-triggered-abilities"),
    )


def _attacking_source_cast_copy_node(*, source_name, node_id, line, material_line, span,
                                    capability_registry, capability_profile, residuals):
    from ..event_spell_copy_model import EVENT_SPELL_COPY_MECHANIC, event_spell_copy_effect
    from ..rules.event_spell_copy import (
        ATTACK_CAST_COPY_COVERAGE, attacking_cast_copy_condition, attacking_cast_copy_dependencies,
    )
    from ..rules.source_references import SourceReferenceSpec

    name = SourceReferenceSpec(source_name).regex_pattern
    if not re.fullmatch(
        rf"Whenever you cast a spell while (?:{name}|this creature) is attacking, "
        r"copy that spell\. You may choose new targets for the copy\.",
        material_line.strip(), re.I,
    ):
        return None
    return _cast_copy_trigger_node(
        node_id=node_id, line=line, span=span, condition=attacking_cast_copy_condition(),
        effect=event_spell_copy_effect(), active_zone="battlefield",
        template_id="attacking-source-controller-cast-copy-v1", dependencies=attacking_cast_copy_dependencies,
        dependency_reason="The controller's cast needs its original attacking source and observed spell",
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        coverage=(ATTACK_CAST_COPY_COVERAGE,),
        mechanics=(EVENT_SPELL_COPY_MECHANIC, "cr-707-copying-objects", "cr-115-targets",
                   "trigger-event-normalized-spell-cast", "cr-603-handling-triggered-abilities"),
    )


def _direct_cast_token_node(*, printed_card_types, node_id, line, material_line, span,
                           capability_registry, capability_profile, residuals):
    if not re.fullmatch(
        r"When you cast this spell, create a token that['’]s a copy of it, except "
        r"(?:it isn['’]t|it is not|the token isn['’]t) legendary\.",
        material_line.strip(), re.I,
    ):
        return None
    types = {value.casefold() for value in printed_card_types}
    if (not types.intersection({"artifact","battle","creature","enchantment","planeswalker"})
            or types.intersection({"instant","sorcery","land"})):
        return None
    from ..event_spell_copy_model import cast_spell_token_condition
    from ..rules.event_spell_copy import event_spell_copy_runtime_dependencies
    from ..token_copy_recipes import TokenCopyExceptionSpec, TokenCopyRecipeSpec

    recipe = TokenCopyRecipeSpec("event_spell",TokenCopyExceptionSpec(remove_legendary=True),schema_version=4)
    effect = {"op":"create_token","controller":"$controller","quantity":1,"copy_spec":recipe.to_dict()}
    return _cast_copy_trigger_node(node_id=node_id, line=line, span=span, condition=cast_spell_token_condition(),
        effect=effect, active_zone="stack", template_id="self-cast-permanent-token-copy-v1",
        dependencies=event_spell_copy_runtime_dependencies,
        dependency_reason="Direct cast token copies require the exact permanent spell and canonical token creation",
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals)


def _single_controlled_creature_spell_copy_node(*, printed_card_types, node_id, line, material_line, span,
                                                capability_registry, capability_profile, residuals):
    if not re.fullmatch(
        r"Whenever you cast an instant or sorcery spell that targets only a single creature you control, "
        r"copy that spell\. You may choose new targets for the copy\.",
        material_line.strip(), re.I,
    ):
        return None
    from ..event_spell_copy_model import EVENT_SPELL_COPY_MECHANIC
    from ..rules.leyline_opening_hand_enter import (
        SINGLE_CREATURE_SPELL_COPY_DEPENDENCIES,
        SINGLE_CREATURE_SPELL_COPY_TEMPLATE,
        single_controlled_creature_spell_copy_condition,
        single_controlled_creature_spell_copy_effect,
    )
    return _cast_copy_trigger_node(
        node_id=node_id, line=line, span=span,
        condition=single_controlled_creature_spell_copy_condition(("instant", "sorcery")),
        effect=single_controlled_creature_spell_copy_effect(retarget=True),
        active_zone="battlefield",
        template_id=SINGLE_CREATURE_SPELL_COPY_TEMPLATE,
        dependencies=lambda _prog: SINGLE_CREATURE_SPELL_COPY_DEPENDENCIES,
        dependency_reason="Single-controlled-creature spell copies require the exact cast target predicate",
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        mechanics=(EVENT_SPELL_COPY_MECHANIC, "cr-707-copying-objects", "cr-115-targets",
                   "trigger-event-normalized-spell-cast", "cr-603-handling-triggered-abilities"),
    )


def _cast_target_token_node(*, printed_card_types, node_id, line, material_line, span,
                            capability_registry, capability_profile, residuals):
    if not re.fullmatch(
        r"Whenever you cast a spell that targets only a single artifact or creature you control, "
        r"create a token that['’]s a copy of that artifact or creature, except it['’]s not legendary\.",
        material_line.strip(), re.I,
    ):
        return None
    if not {t.casefold() for t in printed_card_types}.intersection(
        {"artifact", "battle", "creature", "enchantment", "land", "planeswalker"}
    ):
        return None
    from ..rules.cast_target_copy import (
        cast_target_copy_condition, cast_target_copy_effect, cast_target_copy_runtime_dependencies,
    )
    return _cast_copy_trigger_node(node_id=node_id, line=line, span=span, condition=cast_target_copy_condition(),
        effect=cast_target_copy_effect(), active_zone="battlefield", template_id="sole-cast-target-token-copy-v1",
        dependencies=cast_target_copy_runtime_dependencies,
        dependency_reason="Cast-target token copies require the original sole qualifying battlefield target",
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals)


def _fixed_source_target_copy_node(*, source_name, node_id, line, material_line, span,
                                   capability_registry, capability_profile, residuals):
    from ..event_spell_copy_model import EVENT_SPELL_COPY_MECHANIC
    from ..rules.cast_source_spell_copy import (
        source_cast_copy_condition, source_cast_copy_effect, source_cast_copy_program_dependencies,
    )

    text = material_line.strip()
    head = text[:79]
    if ("\u017f" not in head and "\u212a" not in head
            and head.lower() != "whenever a player casts a spell that targets only a single creature other than "):
        return None
    names = tuple(dict.fromkeys((source_name, source_name.split(",", 1)[0], "this creature", "this permanent")))
    for reference in names:
        target = re.escape(reference)
        if re.fullmatch(
            rf"Whenever a player casts a spell that targets only a single creature other than {target}, "
            rf"you may copy that spell\. The copy targets {target}\.",
            text, re.I,
        ):
            return _cast_copy_trigger_node(
                node_id=node_id, line=line, span=span, condition=source_cast_copy_condition(),
                effect=source_cast_copy_effect(), active_zone="battlefield",
                template_id="cast-spell-copy-fixed-source-target-v1", dependencies=source_cast_copy_program_dependencies,
                dependency_reason="Fixed spell copy requires the original cast and each legal source-target slot",
                capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
                mechanics=(EVENT_SPELL_COPY_MECHANIC, "cr-707-copying-objects", "cr-115-targets",
                           "trigger-event-normalized-spell-cast", "cr-603-handling-triggered-abilities"),
            )
    return None


def _paid_cast_spell_copy_node(*, printed_card_types, node_id, line, material_line, span,
                               capability_registry, capability_profile, residuals):
    """Qualify the cast once, then offer one ordinary retargetable copy."""
    match = re.fullmatch(
        r"Whenever you cast (?:(?P<multicolor>a multicolored instant or sorcery spell)"
        r"|an instant or sorcery spell that targets only this creature), (?P<payment>you may pay .+)",
        material_line.strip(), re.I,
    )
    if match is None:
        return None
    types = {value.casefold() for value in printed_card_types}
    if types.intersection({"instant", "sorcery"}):
        return None
    from .fixed_counter_trigger_nodes import FixedCounterTriggerBinding, FixedCounterTriggerEvent

    if match["multicolor"]:
        if not types.intersection({"artifact", "battle", "creature", "enchantment", "land", "planeswalker"}):
            return None
        from .spell_cast_predicates import (
            FixedSpellCastCharacteristicKind, FixedSpellCastCharacteristicQuery, FixedSpellCastCharacteristicTerm,
            FixedSpellCastController, FixedSpellCastQuality, FixedSpellCastSubject,
        )

        subject = FixedSpellCastSubject(
            controller=FixedSpellCastController.SOURCE, quality=FixedSpellCastQuality.INSTANT_OR_SORCERY,
            characteristic_query=FixedSpellCastCharacteristicQuery((
                FixedSpellCastCharacteristicTerm(FixedSpellCastCharacteristicKind.MULTICOLORED),
            )),
        )
        binding = FixedCounterTriggerBinding(
            event=FixedCounterTriggerEvent.CONTROLLER_SPELL_CAST, variant=subject.variant,
            body=match["payment"], spell_subject=subject,
        )
    else:
        if "creature" not in types:
            return None
        from ..rules.cast_creature_set_spell_copy import ABILITY_CONTROLLER, cast_creature_set_copy_condition

        binding = FixedCounterTriggerBinding(
            event=FixedCounterTriggerEvent.CONTROLLER_SPELL_CAST, variant="sole_source_target_instant_or_sorcery",
            body=match["payment"], public_condition=cast_creature_set_copy_condition(ABILITY_CONTROLLER),
            public_mechanic="trigger-event-normalized-spell-cast",
            public_template_id="sole-source-target-instant-or-sorcery-trigger-v1",
        )

    from ..event_spell_copy_model import EVENT_SPELL_COPY_CAPABILITY
    from ..rules.fixed_effect_clause_shapes import fixed_optional_mana_payment_node_capabilities
    from .fixed_stack_spell_copy import cast_event_spell_copy_template
    from .gated_node import build_gated_triggered_node
    from .optional_payment_templates import FIXED_OPTIONAL_MANA_PAYMENT_CAPABILITY, fixed_optional_mana_payment_template

    def compile_copy(body):
        if body.casefold() == "copy that spell. you may choose new targets for the copy.":
            result = cast_event_spell_copy_template(binding, body)
            if result is not None:
                return result[0]
        return None, (), None, ()

    payment = fixed_optional_mana_payment_template(binding.body, compile_effect=compile_copy)
    if payment is None:
        return None
    effects = payment.effects
    dependencies = fixed_optional_mana_payment_node_capabilities(
        effects=effects, target_schema=payment.target_schema, mechanic_ids=payment.mechanics,
    )
    if not {FIXED_OPTIONAL_MANA_PAYMENT_CAPABILITY, EVENT_SPELL_COPY_CAPABILITY}.issubset(dependencies):
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, event=binding.event.value, event_condition=binding.event_condition,
        template_id=payment.template_id, effects=effects, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals,
        dependencies=(*dependencies, "trigger.event.normalized_spell_cast", "trigger.effect.fixed_event",
                      "trigger.placement.apnap", "target.revalidate_resolution"),
        mechanics=(*payment.mechanics, "cr-707-copying-objects", "cr-115-targets",
                   *binding.event_mechanics, "cr-603-handling-triggered-abilities"),
        reason="A paid spell copy requires the qualifying cast, optional payment and legal target changes",
    )


def _creature_set_spell_copy_node(*, source_name, node_id, line, material_line, span,
                                  capability_registry, capability_profile, residuals):
    from ..event_spell_copy_model import EVENT_SPELL_COPY_MECHANIC
    from ..rules.cast_creature_set_spell_copy import (
        ABILITY_CONTROLLER, OBSERVED_CASTER, cast_creature_set_copy_condition,
        cast_creature_set_copy_effect, cast_creature_set_copy_program_dependencies,
    )

    text = material_line.strip()
    head = text[:72]
    if "\u017f" not in head and "\u212a" not in head:
        low = head.lower()
        if (not low.startswith("whenever you cast an instant or sorcery spell that targets only ")
                and not low.startswith("whenever a player casts an instant or sorcery spell that targets only ")):
            return None
    names = "|".join(re.escape(name) for name in dict.fromkeys((
        source_name, source_name.split(",", 1)[0], "this creature", "this permanent",
    )))
    copy_result = r"that spell for each other creature"
    if re.fullmatch(
        rf"Whenever you cast an instant or sorcery spell that targets only (?:{names}), "
        rf"copy {copy_result} you control that the spell could target\. "
        r"Each copy targets a different one of those creatures\.",
        text, re.I,
    ):
        scope = ABILITY_CONTROLLER
    elif re.fullmatch(
        rf"Whenever a player casts an instant or sorcery spell that targets only (?:{names}), "
        rf"that player copies {copy_result} they control that the spell could target\. "
        r"Each copy targets a different one of those creatures\.",
        text, re.I,
    ):
        scope = OBSERVED_CASTER
    else:
        return None
    return _cast_copy_trigger_node(
        node_id=node_id, line=line, span=span, condition=cast_creature_set_copy_condition(scope),
        effect=cast_creature_set_copy_effect(scope), active_zone="battlefield",
        template_id="cast-spell-copy-for-eligible-creatures-v1",
        dependencies=cast_creature_set_copy_program_dependencies,
        dependency_reason="Creature-set spell copies require the actual cast, all legal target slots and ordered placement",
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        mechanics=(EVENT_SPELL_COPY_MECHANIC, "cr-707-copying-objects", "cr-115-targets",
                   "trigger-event-normalized-spell-cast", "cr-603-handling-triggered-abilities"),
    )


def _cast_copy_trigger_node(*, node_id, line, span, condition, effect, active_zone, template_id,
                     dependencies, dependency_reason, capability_registry, capability_profile, residuals, mechanics=None,
                     coverage=()):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..fixed_token_production import FIXED_TOKEN_PRODUCTION_MECHANIC_ID
    from ..semantics import SemanticProgram

    program = SemanticProgram(
        key=node_id, label=line, effects=[effect], active_zone=active_zone,
        event="spell.cast", event_condition=condition, coverage=coverage,
    )
    from .gated_node import build_gated_triggered_node
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=dependencies(program),
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event='spell.cast', reason=dependency_reason, template_id=template_id, effects=(effect,),
        active_zone=active_zone, event_condition=condition,
        mechanics=mechanics if mechanics is not None else (FIXED_TOKEN_PRODUCTION_MECHANIC_ID, 'fixed-token-copy', 'cr-707-copying-objects', 'cr-111-tokens', 'trigger-event-normalized-spell-cast', 'cr-603-handling-triggered-abilities'),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, *coverage),
    )
