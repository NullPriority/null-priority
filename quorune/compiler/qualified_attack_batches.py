"""Fixed matching-attack counts with explicit declaration or recipient grouping."""

from . import regex_working_set as re
from dataclasses import replace

from ..attack_batch_model import (QualifiedAttackBatchSpec,QUALIFIED_ATTACK_BATCH_CAPABILITY,
    QUALIFIED_ATTACK_BATCH_VARIANT,ATTACK_BATCH_CONDITION,
    ANY_PLAYER_ATTACK_BATCH_VARIANT, OPTIONAL_ATTACK_BATCH_STRIKE_CAPABILITY)
from ..object_predicate import PermanentStatePredicateSpec
from ..target_numeric import TargetNumericCharacteristicSpec,TargetNumericCharacteristic,TargetNumericComparison
from .fixed_numbers import fixed_number,FIXED_COUNT_PATTERN
from .public_state_queries import fixed_characteristic_battlefield_query_subject
from ..creature_subtypes import canonical_creature_subtype_surface


def _batch_query(subject):
    counters=re.fullmatch(r'(?P<body>.+?) with (?:a |one or more )?counters? on (?:it|them)',subject,re.I)
    if counters is not None:
        parsed=_batch_query(counters['body'])
        if parsed is None or parsed[0].state_predicate is not None:return None
        return replace(parsed[0],state_predicate=PermanentStatePredicateSpec(minimum_total_counter_count=1)),parsed[1]
    token=re.fullmatch(r'(?P<token>nontoken|token) (?P<body>.+)',subject,re.I)
    if token is not None:
        parsed=_batch_query(token['body'])
        return None if parsed is None else (replace(parsed[0],token=token['token'].casefold()=='token'),parsed[1])
    numeric=re.fullmatch(r'(?P<body>.+?) with (?P<stat>power|toughness) (?P<n>[0-9]+) or (?P<bound>greater|less)',subject,re.I)
    if numeric is not None:
        query=_batch_query(numeric['body'])
        return None if query is None else (replace(query[0],numeric_characteristic=TargetNumericCharacteristicSpec(
            TargetNumericCharacteristic(numeric['stat'].casefold()),TargetNumericComparison.AT_LEAST if numeric['bound'].casefold()=='greater' else TargetNumericComparison.AT_MOST,int(numeric['n']))),query[1])
    parsed=fixed_characteristic_battlefield_query_subject(subject+' you control')
    if parsed is None:
        terms=tuple(part.strip() for part in re.split(r',?\s+(?:and/)?or\s+|,\s*',subject,flags=re.I))
        if terms and all(canonical_creature_subtype_surface(term) is not None for term in terms):
            parsed=fixed_characteristic_battlefield_query_subject(' or '.join(canonical_creature_subtype_surface(term) for term in terms)+' creatures you control')
    if parsed is None:
        # Counter-qualified public sets print their controller before the qualifier.
        controlled=re.sub(r'^(creatures)( with .+)$',r'\1 you control\2',subject,flags=re.I)
        parsed=fixed_characteristic_battlefield_query_subject(controlled)
    if parsed is None or parsed[0]!='source_controller' or parsed[1].any_of:return None
    return replace(parsed[1],types_all=tuple(sorted(set(parsed[1].types_all)|{'creature'}))),parsed[2]


def qualified_attack_batch_binding_spec(text):
    from .fixed_public_event_trigger_bindings import _spec,_all_conditions
    from ..attack_batch_model import AttackedPermanentSpec, ATTACKED_PERMANENT_CAPABILITY
    from ..attack_recipient_model import AttackRecipientKind
    from ..qualified_attack_model import QUALIFIED_ATTACK_VARIANT

    pair = re.fullmatch(
        r"Whenever you attack with exactly two creatures, "
        r"(?P<body>those creatures gain first strike until end of turn, then draw a card\. "
        r"Whenever either of those creatures deals combat damage to a player this combat, "
        r"put a \+1/\+1 counter on it\.)", text, re.I,
    )
    if pair:
        from ..rules.attack_batches import attack_pair_condition
        from ..rules.delayed_counter_shapes import PAIR_DEPENDENCIES, PAIR_TEMPLATE

        return _spec("creature.attacks", QUALIFIED_ATTACK_BATCH_VARIANT, pair["body"],
                     PAIR_TEMPLATE, "trigger-event-normalized-public-action",
                     condition=attack_pair_condition(), capabilities=PAIR_DEPENDENCIES)

    # The attacked permanent is the source, irrespective of who controls
    # the attackers or protects the battle. Keep other outcomes residual.
    attacked = re.fullmatch(
        r"Whenever (?:a creature attacks this (?P<each>planeswalker|battle)|"
        r"this (?P<group>planeswalker|battle) is attacked), (?P<body>draw a card\.)",
        text, re.I,
    )
    if attacked is not None:
        kind = AttackRecipientKind((attacked["each"] or attacked["group"]).casefold())
        spec = AttackedPermanentSpec(kind, attacked["group"] is not None)
        return _spec(
            "creature.attacks", QUALIFIED_ATTACK_BATCH_VARIANT if spec.grouped else QUALIFIED_ATTACK_VARIANT,
            attacked["body"], "fixed-counter-public-attack-trigger-v1", "trigger-event-normalized-public-action",
            condition=spec.condition(), capabilities=(ATTACKED_PERMANENT_CAPABILITY,),
        )

    opponent = re.fullmatch(
        r"Whenever one or more creatures attack one of your opponents or a planeswalker they control, "
        r"(those creatures gain menace until end of turn\.)", text, re.I,
    )
    if opponent:
        from ..rules.declared_attack_stats import menace_condition
        return _spec("creature.attacks", QUALIFIED_ATTACK_BATCH_VARIANT, opponent[1],
                     "fixed-counter-public-attack-trigger-v1", "trigger-event-normalized-public-action",
                     condition=menace_condition(), capabilities=(QUALIFIED_ATTACK_BATCH_CAPABILITY,))
    any_attack = re.fullmatch(
        r"Whenever one or more creatures attack, "
        r"(?P<body>you may have target attacking creature gain double strike until end of turn\.)",
        text, re.I,
    )
    if any_attack is not None:
        return _spec(
            "creature.attacks", ANY_PLAYER_ATTACK_BATCH_VARIANT, any_attack["body"],
            "fixed-any-player-attack-batch-trigger-v1", "trigger-event-normalized-public-action",
            capabilities=(OPTIONAL_ATTACK_BATCH_STRIKE_CAPABILITY,),
        )
    count=rf'(?P<count>{FIXED_COUNT_PATTERN})'
    match = re.fullmatch(
        rf"Whenever you attack(?P<recipient> a player(?: or planeswalker)?)? with {count} or more "
        rf"(?P<subject>.+?), (?P<body>.+)", text, re.I,
    )
    if match is not None:
        grouping = {" a player": "player", " a player or planeswalker": "player_or_planeswalker"}.get(
            (match["recipient"] or "").casefold(), "declaration",
        )
    else:
        match=re.fullmatch(rf'Whenever {count} or more (?P<subject>.+?) you control attack(?P<recipient> a player)?, (?P<body>.+)',text,re.I)
        if match is None:return None
        grouping='player' if match['recipient'] else 'declaration'
    try:minimum=fixed_number(match['count'])
    except (KeyError,ValueError):return None
    parsed=_batch_query(match['subject'])
    if parsed is None:return None
    if re.match(r'(?:it|that creature|that permanent)\b',match['body'],re.I):return None
    try:spec=QualifiedAttackBatchSpec(parsed[0],minimum,grouping,parsed[1])
    except (ValueError,TypeError):return None
    condition={'field':ATTACK_BATCH_CONDITION,'op':'gte','value':minimum,'attack_batch':spec.to_dict()}
    return _spec('creature.attacks',QUALIFIED_ATTACK_BATCH_VARIANT,match['body'],
        'fixed-counter-public-attack-trigger-v1','trigger-event-normalized-public-action',
        condition=_all_conditions({'field':'controller','op':'eq','value':'$source.controller'},condition),
        capabilities=(QUALIFIED_ATTACK_BATCH_CAPABILITY,))


def higher_life_player_attack_node(*, node_id, line, material_line, span, card_name,
                                  capability_registry, capability_profile, residuals):
    if capability_profile != "commander_review":
        return None
    match = re.fullmatch(
        r"Whenever (?P<subject>.+?) attacks a player who has more life than you, "
        r"other creatures you control attacking that player get \+2/\+0 until end of turn\.",
        " ".join(material_line.split()), re.I,
    )
    if match is None:
        return None
    from .public_event_binding_spec import public_event_source_subject
    if not public_event_source_subject(match["subject"], card_name=card_name):
        return None
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..rules.declared_attack_stats import (
        OTHER_ATTACKERS_TEMPLATE, other_attackers_condition, other_attackers_instruction, node_capabilities,
    )
    from .gated_node import build_gated_triggered_node

    effects = (other_attackers_instruction(),)
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=node_capabilities(effects, None),
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event="creature.attacks", active_zone="battlefield", effects=effects,
        event_condition=other_attackers_condition(), template_id=OTHER_ATTACKERS_TEMPLATE,
        reason="The higher-life player attack needs a live set of other attackers at resolution",
        mechanics=("cr-603-handling-triggered-abilities", "cr-611-continuous-effects"),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, "fixed_typed_event_effect_trigger"),
    )


def source_commander_attack_node(*, node_id, line, material_line, span, card_name,
                                 capability_registry, capability_profile, residuals):
    from ..native_rules import native
    from ..rules.source_references import SourceReferenceSpec

    normalized = " ".join(material_line.split())
    if normalized.casefold().startswith("whenever you attack with exactly "):
        from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
        from ..rules.delayed_counter_shapes import PAIR_MECHANICS, PAIR_TEMPLATE, attack_pair_effects
        from .gated_node import build_gated_triggered_node

        binding = qualified_attack_batch_binding_spec(normalized)
        if binding and binding.template_id == PAIR_TEMPLATE:
            return build_gated_triggered_node(
                node_id=node_id, line=line, span=span, dependencies=binding.capabilities,
                capability_registry=capability_registry, capability_profile=capability_profile,
                residuals=residuals, event=binding.event, template_id=binding.template_id,
                reason="The declared pair needs an ordered strike grant, draw and combat damage watch",
                effects=attack_pair_effects(), event_condition=binding.condition, mechanics=PAIR_MECHANICS,
                runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, "one_or_more_event_batch",
                                  "fixed_typed_event_effect_trigger"),
            )
    ordinary = native.native_coattacker_draw_subject(normalized)
    equipped = ordinary is not None and ordinary.casefold() == "equipped creature"
    subject = ordinary or native.legendary_coattacker_draw_subject(normalized)
    if equipped or subject and (subject.casefold() == "this creature" or SourceReferenceSpec(card_name).matches(subject)):
        from ..rules import source_attack_legendary_coattacker
        from .gated_node import build_gated_triggered_node

        result = source_attack_legendary_coattacker
        if equipped:
            dependencies, condition, template = result.EQUIPPED_DEPENDENCIES, result.equipped_condition(), result.EQUIPPED_TEMPLATE
        elif ordinary:
            dependencies, condition, template = result.SOURCE_DEPENDENCIES, result.condition(result.SOURCE_FIELD), result.SOURCE_TEMPLATE
        else:
            dependencies, condition, template = result.DEPENDENCIES, result.condition(), result.TEMPLATE
        return build_gated_triggered_node(
            node_id=node_id, line=line, span=span, dependencies=dependencies,
            capability_registry=capability_registry, capability_profile=capability_profile,
            residuals=residuals, event=result.EVENT,
            reason="The draw requires its exact declaring attacker and a qualifying coattacker",
            template_id=template, effects=(result.effect(),), event_condition=condition,
            mechanics=("cr-603-handling-triggered-abilities", "cr-121-drawing-a-card"),
        )
    match = re.fullmatch(
        r"Whenever you attack with (?P<source>.+?) and/or your commander, (?P<body>.+)",
        material_line, re.I,
    )
    if match is None:
        return None

    if match["source"].casefold() != "this creature" and not SourceReferenceSpec(card_name).matches(match["source"]):
        return None

    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..rules.source_commander_attack import (
        EVENT, TEMPLATE, source_commander_attack_condition, source_commander_attack_dependencies,
    )
    from .gated_node import build_gated_triggered_node
    from .token_templates import fixed_token_creation_effect_template

    token = fixed_token_creation_effect_template(match["body"])
    if token is None:
        return None
    effects = (token.effect,)
    required = source_commander_attack_dependencies(effects, token.target_schema)
    if not required:
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=required,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event=EVENT,
        reason="A source-or-commander declaration needs its sealed attack and opponent token authority",
        template_id=TEMPLATE, effects=effects, event_condition=source_commander_attack_condition(),
        mechanics=("cr-603-handling-triggered-abilities", *token.mechanics),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, "one_or_more_event_batch", "fixed_typed_event_effect_trigger"),
    )


def controlled_commander_solo_attack_spec(material_line):
    from ..rules.source_commander_attack import (
        SOLO_CAPABILITY, controlled_commander_solo_condition, controlled_commander_solo_reanimation_capabilities,
    )
    from .reanimation_templates import fixed_target_reanimation_effect_template
    from .public_event_binding_spec import public_event_binding as _spec

    match = re.fullmatch(
        r"Whenever this creature or a commander you control attacks alone, (?P<body>.+)",
        material_line, re.IGNORECASE,
    )
    if match is None:
        return None
    result = fixed_target_reanimation_effect_template(match["body"])
    if result is None:
        return None
    _, effects, targets, mechanics = result.compiled()
    if not controlled_commander_solo_reanimation_capabilities(
        effects=effects, target_schema=targets, mechanic_ids=mechanics,
    ):
        return None
    return _spec("creature.attacks", "source_or_controlled_commander_attacks_alone", match["body"],
                 "controlled-commander-solo-reanimation-trigger-v1", "trigger-event-normalized-public-action",
                 condition=controlled_commander_solo_condition(),
                 capabilities=(SOLO_CAPABILITY, "state_query.commander.designation"))
